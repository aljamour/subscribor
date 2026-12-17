"""Subscribor: find dine faste betalinger i bankens CSV-eksport.

Start med:  streamlit run app.py
"""

from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

from subscribor.detector import find_subscriptions, transactions_for, upcoming_renewals
from subscribor.parser import CSVFormatError, load_many

SAMPLE_FILE = Path(__file__).parent / "sample_data" / "eksempel_kontoudtog.csv"
logger = logging.getLogger(__name__)


def kr(value: float, decimals: int = 2) -> str:
    """Formatér et beløb på dansk: 1234.5 -> '1.234,50 kr.'"""
    formatted = f"{value:,.{decimals}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{formatted} kr."


# Resultatet caches, så analysen ikke køres igen ved hvert klik. ttl og max_entries sørger
# for, at kontoudtog ikke bliver liggende i serverens hukommelse: højst 1 time og 10 filer.
@st.cache_data(show_spinner=False, ttl="1h", max_entries=10)
def analyse(files: tuple[tuple[str, bytes], ...]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Læs filerne og find abonnementer."""
    transactions = load_many(list(files))
    return transactions, find_subscriptions(transactions)


def get_input_files() -> tuple[tuple[tuple[str, bytes], ...], bool] | None:
    """Vis upload i sidebaren. Returnér filerne som (navn, bytes) og om det er eksempeldata."""
    with st.sidebar:
        st.header("1. Hent dit kontoudtog")
        st.markdown(
            "Eksportér dine posteringer som **CSV** fra din netbank "
            "(gerne 12+ måneder). Du kan uploade flere konti på én gang."
        )
        uploaded = st.file_uploader(
            "Upload CSV-fil(er)", type=["csv", "txt"], accept_multiple_files=True
        )
        use_sample = st.toggle("Brug eksempeldata i stedet", value=not uploaded)
        st.caption("🔒 Filerne gemmes ikke på disk og slettes fra hukommelsen efter højst en time.")

    if uploaded:
        return tuple((f.name, f.getvalue()) for f in uploaded), False
    if use_sample:
        return ((SAMPLE_FILE.name, SAMPLE_FILE.read_bytes()),), True
    return None


def show_overview(active: pd.DataFrame, subscriptions: pd.DataFrame) -> None:
    """Nøgletal øverst på siden."""
    increases = subscriptions[
        (subscriptions["Status"] == "Aktiv") & (subscriptions["Prisændring %"] > 0)
    ]
    cols = st.columns(4)
    cols[0].metric("Aktive", len(active))
    cols[1].metric("Pr. måned", kr(active["Pr. måned"].sum(), decimals=0))
    cols[2].metric("Pr. år", kr(active["Pr. år"].sum(), decimals=0))
    cols[3].metric("Steget i pris", len(increases))

    for _, row in increases.iterrows():
        st.warning(
            f"**{row['Navn']}** er steget {row['Prisændring %']:.0f} % "
            f"siden {row['Første betaling']:%d.%m.%Y} og koster nu {kr(row['Beløb'])}"
        )


def show_renewals(subscriptions: pd.DataFrame, today: pd.Timestamp) -> None:
    """Advar om kvartalsvise/halvårlige/årlige abonnementer, der fornyes inden for 30 dage."""
    for _, row in upcoming_renewals(subscriptions, today).iterrows():
        days = int(row["Dage til fornyelse"])
        when = "i dag" if days == 0 else f"om ca. {days} dage"
        st.info(
            f"📅 **{row['Navn']}** ({row['Frekvens'].lower()}, {kr(row['Beløb'])}) fornyes "
            f"{when}, omkring {row['Næste forventede']:%d.%m.%Y}. "
            "Opsig inden da, hvis du ikke bruger det."
        )


def show_table_and_savings(active: pd.DataFrame) -> None:
    """Tabel hvor brugeren kan markere, hvad der skal opsiges, og se besparelsen."""
    st.subheader("Dine aktive faste betalinger")
    st.caption("Sæt flueben ved det, du vil opsige, for at se hvad du kan spare.")

    table = active.copy()
    table.insert(0, "Opsig?", False)
    edited = st.data_editor(
        table,
        hide_index=True,
        width="stretch",
        disabled=[c for c in table.columns if c != "Opsig?"],
        column_config={
            "Opsig?": st.column_config.CheckboxColumn(width="small"),
            "Beløb": st.column_config.NumberColumn(format="%.2f kr."),
            "Pr. måned": st.column_config.NumberColumn(format="%.2f kr."),
            "Pr. år": st.column_config.NumberColumn(format="%.2f kr."),
            "Brugt i alt": st.column_config.NumberColumn(format="%.2f kr."),
            "Prisændring %": st.column_config.NumberColumn(format="%.1f %%"),
            "Første betaling": st.column_config.DateColumn(format="DD.MM.YYYY"),
            "Seneste betaling": st.column_config.DateColumn(format="DD.MM.YYYY"),
            "Næste forventede": st.column_config.DateColumn(format="DD.MM.YYYY"),
        },
        key="subscription_editor",
    )

    chosen = edited[edited["Opsig?"]]
    if not chosen.empty:
        st.success(
            f"Ved at opsige {len(chosen)} abonnement(er) sparer du "
            f"**{kr(chosen['Pr. måned'].sum())} om måneden** og "
            f"**{kr(chosen['Pr. år'].sum())} om året**."
        )

    csv = edited.to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig")
    st.download_button(
        "⬇️ Download oversigten (CSV til Excel)",
        csv,
        file_name="mine_abonnementer.csv",
        mime="text/csv",
    )


def show_chart(active: pd.DataFrame) -> None:
    """Søjlediagram over, hvad hvert abonnement koster om året."""
    st.subheader("Hvad koster de om året?")
    chart_data = active.sort_values("Pr. år")
    fig = px.bar(
        chart_data,
        x="Pr. år",
        y="Navn",
        orientation="h",
        text="Pr. år",
        labels={"Pr. år": "Kr. pr. år", "Navn": ""},
    )
    fig.update_traces(texttemplate="%{text:,.0f} kr.", textposition="outside", cliponaxis=False)
    fig.update_layout(
        height=max(250, 40 * len(chart_data)), margin=dict(l=0, r=40, t=10, b=0), separators=",."
    )  # dansk talformat: 1.234,5
    st.plotly_chart(fig, width="stretch")


def show_details(transactions: pd.DataFrame, subscriptions: pd.DataFrame) -> None:
    """Lad brugeren se de konkrete posteringer bag et abonnement."""
    st.subheader("Se posteringerne bag et abonnement")
    name = st.selectbox("Vælg abonnement", subscriptions["Navn"])
    rows = transactions_for(transactions, name)
    st.dataframe(
        rows.assign(amount=rows["amount"].abs()).rename(
            columns={"date": "Dato", "description": "Tekst", "amount": "Beløb"}
        ),
        hide_index=True,
        width="stretch",
        column_config={
            "Dato": st.column_config.DateColumn(format="DD.MM.YYYY"),
            "Beløb": st.column_config.NumberColumn(format="%.2f kr."),
        },
    )


def main() -> None:
    st.set_page_config(page_title="Subscribor", page_icon="🔎", layout="wide")
    st.title("🔎 Subscribor")
    st.markdown(
        "Find alle dine abonnementer og faste betalinger, se hvad de koster "
        "om året, og opdag prisstigninger og betalinger du har glemt."
    )

    selection = get_input_files()
    if selection is None:
        st.info("⬅️ Upload et kontoudtog eller slå eksempeldata til for at komme i gang.")
        return
    files, is_sample = selection

    try:
        with st.spinner("Analyserer posteringer ..."):
            transactions, subscriptions = analyse(files)
    except CSVFormatError as exc:
        st.error(f"Filen kunne ikke læses: {exc}")
        st.stop()
    except Exception:
        # Sidste sikkerhedsnet: brugeren skal aldrig se en stack trace. Fejlen logges til serveren.
        logger.exception("Uventet fejl under analyse")
        st.error(
            "Der skete en uventet fejl under analysen af filen. "
            "Prøv at eksportere den igen fra netbanken, eller prøv en kortere periode."
        )
        st.stop()

    period = f"{transactions['date'].min():%d.%m.%Y} – {transactions['date'].max():%d.%m.%Y}"
    st.caption(f"Analyseret {len(transactions)} posteringer fra perioden {period}.")

    if subscriptions.empty:
        st.info(
            "Der blev ikke fundet nogen faste betalinger. Prøv at uploade en længere "
            "periode (mindst 3 måneder for månedlige abonnementer)."
        )
        return

    active = subscriptions[subscriptions["Status"] == "Aktiv"].drop(columns="Status")
    stopped = subscriptions[subscriptions["Status"] == "Stoppet"]

    show_overview(active, subscriptions)
    # Fornyelser regnes fra dags dato. Eksempeldata dækker en fast periode, så der lader vi
    # som om, at "i dag" er den sidste dato i filen. Ellers ville demoen forældes.
    last_date = pd.Timestamp(transactions["date"].max())
    today = last_date if is_sample else pd.Timestamp.today().normalize()
    show_renewals(subscriptions, today)
    if not active.empty:
        show_table_and_savings(active)
        show_chart(active)

    if not stopped.empty:
        with st.expander(f"Stoppede betalinger ({len(stopped)}): tjek at de faktisk er opsagt"):
            st.dataframe(
                stopped[["Navn", "Frekvens", "Beløb", "Seneste betaling", "Brugt i alt"]],
                hide_index=True,
                width="stretch",
            )

    show_details(transactions, subscriptions)


if __name__ == "__main__":
    main()

"""Finder abonnementer og andre faste betalinger i en liste af posteringer.

Idéen:
1. Rens posteringsteksten, så "Dankort-nota NETFLIX.COM 4521" og
   "VISA/DANKORT Netflix.com 1203" bliver til samme nøgle: "netflix.com".
2. Gruppér udgifterne pr. nøgle og se på antal dage mellem betalingerne.
3. Hvis afstanden er regelmæssig (fx ca. 30 dage) og beløbet nogenlunde stabilt,
   er det et abonnement.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class Frequency:
    name: str  # vises til brugeren
    days: int  # forventet antal dage mellem betalinger
    tolerance: int  # hvor mange dage en betaling må afvige
    per_year: float  # antal betalinger pr. år
    min_payments: int  # mindst så mange betalinger før vi tror på det


FREQUENCIES = [
    Frequency("Ugentlig", 7, 2, 52, 4),
    Frequency("Hver 14. dag", 14, 3, 26, 3),
    Frequency("Månedlig", 30, 5, 12, 3),
    Frequency("Kvartalsvis", 91, 10, 4, 2),
    Frequency("Halvårlig", 182, 15, 2, 2),
    Frequency("Årlig", 365, 20, 1, 2),
]

# Andel af intervallerne, der skal passe med frekvensen. 0.75 giver plads til,
# at en enkelt betaling bliver trukket for sent, uden at abonnementet forsvinder.
REGULARITY_THRESHOLD = 0.75

# Hvor meget beløbet må svinge i forhold til medianen. Prisstigninger på
# streamingtjenester ligger typisk på 10-30 %, så 40 % fanger dem stadig.
AMOUNT_TOLERANCE = 0.40

# Ord i posteringsteksten, der handler om betalingsmåden og ikke om modtageren.
NOISE_PATTERNS = [
    r"dankort-nota",
    r"visa/dankort",
    r"mastercard",
    r"visa",
    r"dankort",
    r"betalingsservice",
    r"\bbs\b",
    r"mobilepay",
    r"nota",
    r"køb",
    r"kortkøb",
    r"overførsel",
    r"www\.",
]
NOISE_REGEX = re.compile("|".join(NOISE_PATTERNS), flags=re.IGNORECASE)

# Når en butik deles op efter beløb, skal hvert beløb optræde mindst så mange gange.
MIN_SPLIT_PAYMENTS = 3

# Navne på opdelte abonnementer ender på fx " (59,00 kr.)".
SPLIT_SUFFIX = re.compile(r" \((\d+,\d{2}) kr\.\)$")


def format_amount(value: float) -> str:
    """59.0 -> '59,00' (dansk decimalkomma, bruges i navne på opdelte abonnementer)."""
    return f"{value:.2f}".replace(".", ",")


def merchant_key(description: str) -> str:
    """Lav en ensartet nøgle ud fra en posteringstekst.

    >>> merchant_key("Dankort-nota NETFLIX.COM 4521")
    'netflix.com'
    """
    text = NOISE_REGEX.sub(" ", description.lower())
    text = re.sub(r"\d+", " ", text)  # kortnumre, datoer, referencer
    text = re.sub(r"[^a-zæøåäöü.&' ]", " ", text)  # behold bogstaver og få tegn
    words = [w.strip(".'&") for w in text.split()]
    return " ".join(w for w in words if len(w) > 1)


def display_name(key: str) -> str:
    """Gør nøglen pæn til visning: 'fitness world' -> 'Fitness World'."""
    return " ".join(word.capitalize() for word in key.split()) or "Ukendt"


def classify_intervals(intervals: list[int], payments: int) -> Frequency | None:
    """Find den frekvens, som intervallerne mellem betalinger passer bedst på."""
    if not intervals:
        return None
    median = float(pd.Series(intervals).median())
    for freq in FREQUENCIES:
        if payments < freq.min_payments:
            continue
        if abs(median - freq.days) > freq.tolerance:
            continue
        matching = sum(abs(i - freq.days) <= freq.tolerance for i in intervals)
        if matching / len(intervals) >= REGULARITY_THRESHOLD:
            return freq
    return None


def amounts_are_stable(amounts: pd.Series) -> bool:
    """Sandt hvis alle beløb ligger inden for AMOUNT_TOLERANCE af medianen."""
    median = amounts.median()
    if median == 0:
        return False
    return bool(((amounts - median).abs() / median <= AMOUNT_TOLERANCE).all())


def analyse_group(name: str, group: pd.DataFrame, reference_date: pd.Timestamp) -> dict | None:
    """Undersøg én gruppe betalinger. Returnér et abonnement eller None."""
    group = group.sort_values("date")
    # Flere betalinger samme dag tæller som én (fx en fejl, der trækkes igen).
    dates = group["date"].drop_duplicates()
    intervals = dates.diff().dt.days.dropna().astype(int).tolist()
    freq = classify_intervals(intervals, len(dates))
    if freq is None:
        return None

    amounts = group["amount"].abs()
    if not amounts_are_stable(amounts):
        return None

    first_amount = float(amounts.iloc[0])
    current_amount = float(amounts.iloc[-1])
    last_date = group["date"].iloc[-1]
    next_date = last_date + pd.Timedelta(days=freq.days)

    # Hvis vi er gået mere end halvanden periode over forventet betaling,
    # er abonnementet sandsynligvis opsagt.
    overdue_days = (reference_date - next_date).days
    active = overdue_days <= max(freq.days // 2, 7)

    change_pct = (current_amount - first_amount) / first_amount * 100 if first_amount else 0.0

    return {
        "Navn": name,
        "Frekvens": freq.name,
        "Beløb": round(current_amount, 2),
        "Pr. måned": round(current_amount * freq.per_year / 12, 2),
        "Pr. år": round(current_amount * freq.per_year, 2),
        "Antal betalinger": len(group),
        "Første betaling": group["date"].iloc[0].date(),
        "Seneste betaling": last_date.date(),
        "Næste forventede": next_date.date() if active else None,
        "Prisændring %": round(change_pct, 1),
        "Status": "Aktiv" if active else "Stoppet",
        "Brugt i alt": round(float(amounts.sum()), 2),
    }


def find_subscriptions(
    transactions: pd.DataFrame, reference_date: pd.Timestamp | None = None
) -> pd.DataFrame:
    """Find abonnementer i en tabel med kolonnerne date, description og amount.

    reference_date er "i dag" i analysen. Som standard bruges den seneste dato i
    data, så en gammel eksport ikke får alle abonnementer til at se stoppede ud.
    """
    expenses = transactions[transactions["amount"] < 0].copy()
    if expenses.empty:
        return pd.DataFrame()
    # Ny variabel med en fast type, så pyright ved, at den aldrig er None nedenfor.
    today = pd.Timestamp(transactions["date"].max()) if reference_date is None else reference_date

    expenses["key"] = expenses["description"].astype(str).map(merchant_key)
    expenses = expenses[expenses["key"] != ""]

    results = []
    for key, group in expenses.groupby("key"):
        name = display_name(str(key))
        found = analyse_group(name, group, today)
        if found:
            results.append(found)
            continue
        # Samme butik kan have flere abonnementer (fx to forskellige Apple-tjenester).
        # Prøv derfor at dele gruppen op efter præcist beløb, hvis den samlede ikke var
        # regelmæssig. Abonnementer trækker det samme beløb på øren, almindelige indkøb
        # gør ikke. Vi kræver mindst MIN_SPLIT_PAYMENTS betalinger, så to tilfældige
        # indkøb til samme pris ikke ligner et abonnement.
        for amount, sub_group in group.groupby(group["amount"].round(2)):
            if len(sub_group) < MIN_SPLIT_PAYMENTS:
                continue
            found = analyse_group(
                f"{name} ({format_amount(abs(float(amount)))} kr.)", sub_group, today
            )
            if found:
                results.append(found)

    if not results:
        return pd.DataFrame()
    df = pd.DataFrame(results)
    # Aktive først, dyreste øverst.
    df["_active"] = df["Status"] == "Aktiv"
    df = df.sort_values(["_active", "Pr. år"], ascending=[False, False]).drop(columns="_active")
    return df.reset_index(drop=True)


def transactions_for(transactions: pd.DataFrame, name: str) -> pd.DataFrame:
    """Hent de posteringer, der hører til et fundet abonnement (til detaljevisning)."""
    base_name = SPLIT_SUFFIX.sub("", name)
    keys = transactions["description"].astype(str).map(merchant_key).map(display_name)
    matches = transactions[(keys == base_name) & (transactions["amount"] < 0)]
    amount_match = SPLIT_SUFFIX.search(name)
    if amount_match:
        amount = float(amount_match.group(1).replace(",", "."))
        matches = matches[matches["amount"].abs().round(2) == amount]
    return matches.sort_values("date", ascending=False)


# Fornyelser: kun abonnementer, der trækkes sjældent (kvartalsvis eller sjældnere). Månedlige
# fornyes hele tiden, så en advarsel om dem ville bare være støj. Sjældne betalinger er ofte
# store beløb, som man har glemt, at man har sagt ja til, fx et årligt Dropbox-abonnement.
MIN_INTERVAL_FOR_RENEWAL_WARNING = 91
RENEWAL_WARNING_DAYS = 30
FREQUENCY_DAYS = {freq.name: freq.days for freq in FREQUENCIES}


def upcoming_renewals(
    subscriptions: pd.DataFrame, today: pd.Timestamp, within_days: int = RENEWAL_WARNING_DAYS
) -> pd.DataFrame:
    """Find aktive, sjældne abonnementer, der forventes fornyet inden for within_days dage.

    Returnerer abonnementerne med en ekstra kolonne "Dage til fornyelse", nærmeste først.
    """
    if subscriptions.empty:
        return subscriptions
    active = subscriptions[subscriptions["Status"] == "Aktiv"]
    interval_days = active["Frekvens"].map(FREQUENCY_DAYS)
    days_until = (pd.to_datetime(active["Næste forventede"]) - today).dt.days
    soon = (
        (interval_days >= MIN_INTERVAL_FOR_RENEWAL_WARNING)
        & (days_until >= 0)
        & (days_until <= within_days)
    )
    result = active[soon].copy()
    result["Dage til fornyelse"] = days_until[soon]
    return result.sort_values("Dage til fornyelse")

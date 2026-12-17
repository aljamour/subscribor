from pathlib import Path

import pandas as pd
import pytest

from subscribor.detector import (
    classify_intervals,
    find_subscriptions,
    merchant_key,
    transactions_for,
    upcoming_renewals,
)
from subscribor.parser import load_transactions

SAMPLE = Path(__file__).resolve().parent.parent / "sample_data" / "eksempel_kontoudtog.csv"


def make(rows):
    """rows: [(dato 'YYYY-MM-DD', tekst, beløb)] -> DataFrame som parseren laver."""
    df = pd.DataFrame(rows, columns=["date", "description", "amount"])
    df["date"] = pd.to_datetime(df["date"])
    return df


@pytest.mark.parametrize(
    "text, key",
    [
        ("Dankort-nota NETFLIX.COM 4521", "netflix.com"),
        ("VISA/DANKORT Netflix.com 1203", "netflix.com"),
        ("Betalingsservice FITNESS WORLD", "fitness world"),
        ("12345678", ""),
    ],
)
def test_merchant_key(text, key):
    assert merchant_key(text) == key


def test_classify_monthly_and_yearly():
    monthly = classify_intervals([31, 30, 31, 28], 5)
    yearly = classify_intervals([365], 2)
    assert monthly is not None and monthly.name == "Månedlig"
    assert yearly is not None and yearly.name == "Årlig"
    assert classify_intervals([3, 40, 12], 4) is None
    # Kun to månedlige betalinger er for lidt til at være sikker.
    assert classify_intervals([30], 2) is None


def test_finds_monthly_subscription_and_price_increase():
    df = make(
        [
            ("2026-01-03", "Netflix", -129),
            ("2026-02-03", "Netflix", -129),
            ("2026-03-03", "Netflix", -149),
            ("2026-04-03", "Netflix", -149),
        ]
    )
    result = find_subscriptions(df)
    assert len(result) == 1
    row = result.iloc[0]
    assert row["Frekvens"] == "Månedlig"
    assert row["Beløb"] == 149
    assert row["Pr. år"] == 149 * 12
    assert row["Prisændring %"] == pytest.approx(15.5)
    assert row["Status"] == "Aktiv"


def test_stopped_subscription():
    df = make(
        [
            ("2026-01-15", "Viaplay", -149),
            ("2026-02-15", "Viaplay", -149),
            ("2026-03-15", "Viaplay", -149),
            ("2026-09-01", "Løn", 20000),  # data går til september
        ]
    )
    assert find_subscriptions(df).iloc[0]["Status"] == "Stoppet"


def test_ignores_irregular_spending_and_income():
    df = make(
        [
            ("2026-01-02", "Netto", -212.5),
            ("2026-01-05", "Netto", -88.0),
            ("2026-01-19", "Netto", -430.1),
            ("2026-02-20", "Netto", -55.0),
            ("2026-01-28", "Løn", 20000),
            ("2026-02-28", "Løn", 20000),
            ("2026-03-28", "Løn", 20000),
        ]
    )
    assert find_subscriptions(df).empty


def test_splits_two_subscriptions_at_same_merchant():
    rows = []
    for month in range(1, 6):
        rows.append((f"2026-0{month}-12", "APPLE.COM/BILL", -9.0))
        rows.append((f"2026-0{month}-12", "APPLE.COM/BILL", -59.0))
    result = find_subscriptions(make(rows))
    assert set(result["Navn"]) == {"Apple.com Bill (9,00 kr.)", "Apple.com Bill (59,00 kr.)"}
    assert len(transactions_for(make(rows), "Apple.com Bill (9,00 kr.)")) == 5


def test_sample_file_end_to_end():
    transactions = load_transactions(SAMPLE.read_bytes())
    result = find_subscriptions(transactions)
    names = set(result["Navn"])
    expected = {
        "Netflix.com",
        "Spotify",
        "Fitness World",
        "Telia Mobil",
        "Tryg Forsikring",
        "Dropbox Annual",
        "Viaplay",
        "Avisbud Lørdagsavis",
    }
    assert expected <= names
    # Almindelige indkøb må ikke blive fundet som abonnementer.
    assert not any(n.startswith(("Netto", "Rema", "Dsb", "Wolt")) for n in names)
    assert result.set_index("Navn").loc["Viaplay", "Status"] == "Stoppet"


def yearly_and_monthly():
    """Et årligt abonnement (sidst betalt 10.01.2026) og et månedligt."""
    rows = [("2025-01-10", "Dropbox", -1199), ("2026-01-10", "Dropbox", -1199)]
    rows += [(f"2026-{m:02d}-05", "Netflix", -149) for m in range(1, 13)]
    return find_subscriptions(make(rows))


def test_upcoming_renewal_within_30_days():
    renewals = upcoming_renewals(yearly_and_monthly(), pd.Timestamp("2026-12-20"))
    # Næste Dropbox-betaling forventes 10.01.2027, altså om 21 dage.
    assert list(renewals["Navn"]) == ["Dropbox"]
    assert renewals.iloc[0]["Dage til fornyelse"] == 21


def test_no_renewal_warning_outside_window_or_for_monthly():
    subs = yearly_and_monthly()
    # For tidligt: fornyelsen er mere end 30 dage væk. Netflix er månedlig og skal aldrig med.
    assert upcoming_renewals(subs, pd.Timestamp("2026-11-01")).empty
    # For sent: datoen er passeret, så den er allerede fornyet (eller opsagt).
    assert upcoming_renewals(subs, pd.Timestamp("2027-01-15")).empty


def test_sample_file_has_upcoming_renewals():
    transactions = load_transactions(SAMPLE.read_bytes())
    subs = find_subscriptions(transactions)
    renewals = upcoming_renewals(subs, pd.Timestamp(transactions["date"].max()))
    assert {"Dropbox Annual", "Alm Brand Bilforsikring"} <= set(renewals["Navn"])

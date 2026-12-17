"""Laver en realistisk, men opdigtet, CSV-eksport til demo og tests.

Kør:  python scripts/generate_sample_data.py
Formatet efterligner en dansk netbank: semikolon, dansk dato og decimalkomma.
"""

import random
from datetime import date, timedelta
from pathlib import Path

random.seed(42)  # samme fil hver gang
START = date(2025, 1, 1)
END = date(2026, 12, 15)
OUTPUT = Path(__file__).resolve().parent.parent / "sample_data" / "eksempel_kontoudtog.csv"


def monthly(day, text, amount, start=START, end=END, price_change=None):
    """Månedlig betaling. price_change=(fra_dato, nyt_beløb) giver en prisstigning."""
    rows = []
    year, month = start.year, start.month
    while True:
        d = date(year, month, min(day, 28)) + timedelta(days=random.choice([0, 0, 1, 2]))
        if d > end:
            break
        if d >= start:
            price = price_change[1] if price_change and d >= price_change[0] else amount
            rows.append((d, text, -price))
        month += 1
        if month == 13:
            year, month = year + 1, 1
    return rows


def every(days, first, text, amount, end=END):
    rows, d = [], first
    while d <= end:
        rows.append((d, text, -amount))
        d += timedelta(days=days)
    return rows


rows = []
rows += monthly(3, "Dankort-nota NETFLIX.COM", 129.00, price_change=(date(2026, 6, 1), 149.00))
rows += monthly(7, "VISA/DANKORT SPOTIFY P2A3B4C5", 119.00, price_change=(date(2026, 9, 1), 129.00))
rows += monthly(1, "Betalingsservice FITNESS WORLD", 299.00)
rows += monthly(15, "Dankort-nota Viaplay 4421", 149.00, end=date(2026, 4, 30))  # opsagt
rows += monthly(20, "BS TELIA MOBIL", 179.00)
rows += monthly(12, "VISA APPLE.COM/BILL", 9.00)
rows += monthly(12, "VISA APPLE.COM/BILL", 59.00)  # to Apple-abonnementer
rows += monthly(25, "Dankort-nota TV 2 PLAY", 99.00)
rows += every(91, date(2025, 2, 10), "Betalingsservice TRYG FORSIKRING", 1245.00)
rows += every(365, date(2025, 1, 3), "VISA DROPBOX*ANNUAL", 1199.00)
rows += every(182, date(2025, 1, 8), "Betalingsservice ALM. BRAND BILFORSIKRING", 2340.00)
rows += every(7, date(2025, 1, 4), "MobilePay Avisbud lørdagsavis", 45.00)

# Løn og almindeligt forbrug (støj, som ikke må blive til abonnementer).
d = START
while d <= END:
    if d.day == 28:
        rows.append((d, "Løn", 24500.00))
    for _ in range(random.randint(0, 2)):
        shop = random.choice(
            [
                "Dankort-nota NETTO 1234",
                "Dankort-nota REMA 1000 Valby",
                "Dankort-nota 7-ELEVEN",
                "Dankort-nota Føtex Food",
                "MobilePay Mads",
                "Dankort-nota DSB",
                "VISA Wolt",
            ]
        )
        rows.append((d, shop, -round(random.uniform(25, 650), 2)))
    d += timedelta(days=1)

rows.sort(key=lambda r: r[0])


def dk_amount(x):
    return f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


lines = ["Dato;Tekst;Beløb;Saldo"]
saldo = 15000.0
for d, text, amount in rows:
    saldo += amount
    lines.append(f"{d:%d.%m.%Y};{text};{dk_amount(amount)};{dk_amount(saldo)}")
OUTPUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
print(f"Skrev {len(rows)} posteringer til {OUTPUT}")

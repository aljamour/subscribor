"""Indlæsning af CSV-eksporter fra danske banker.

Bankerne eksporterer forskelligt: semikolon eller komma som skilletegn,
"1.234,56" eller "1234.56" som beløb, "31.12.2025" eller "2025-12-31" som dato,
og kolonnerne hedder noget forskelligt ("Dato", "Bogført", "Tekst", "Beløb" ...).
Dette modul gætter formatet og returnerer altid en ensartet DataFrame med
kolonnerne: date, description, amount.
"""

from __future__ import annotations

import csv
import io
import re
from datetime import datetime

import pandas as pd

# Mulige kolonnenavne (små bogstaver) for hver af de tre ting, vi skal bruge.
# Rækkefølgen betyder noget: det første navn, der findes i filen, vinder.
DATE_COLUMNS = [
    "dato",
    "bogført",
    "bogfoert",
    "bogføringsdato",
    "bogforingsdato",
    "transaktionsdato",
    "rentedato",
    "date",
    "booking date",
    "posted date",
]
DESCRIPTION_COLUMNS = [
    "tekst",
    "beskrivelse",
    "posteringstekst",
    "modtager",
    "navn",
    "text",
    "description",
    "merchant",
    "payee",
]
AMOUNT_COLUMNS = [
    "beløb",
    "beloeb",
    "belob",
    "beløb dkk",
    "beløb i dkk",
    "amount",
    "amount dkk",
]

DATE_FORMATS = ["%d.%m.%Y", "%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d", "%Y/%m/%d", "%d.%m.%y"]

MAX_FILE_SIZE_BYTES = 20 * 1024 * 1024  # 20 MB er rigeligt til mange års posteringer


class CSVFormatError(ValueError):
    """Fejl med en besked, der kan vises direkte til brugeren."""


def looks_binary(raw: bytes) -> bool:
    """Sandt hvis filen er en Excel-fil (et zip-arkiv, starter med "PK") eller anden binær fil.

    Tekstfiler indeholder ikke nul-bytes, medmindre de er UTF-16 (som starter med en BOM).
    """
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return False
    return raw.startswith(b"PK") or b"\x00" in raw[:1024]


def decode_bytes(raw: bytes) -> str:
    """Dekod filen. Danske banker bruger UTF-8 eller Windows-1252, enkelte UTF-16."""
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    # latin-1 kan dekode alle bytes, så den fejler aldrig.
    return raw.decode("latin-1")


def detect_delimiter(text: str) -> str:
    """Find skilletegnet ud fra de første linjer i filen."""
    sample = "\n".join(text.splitlines()[:20])
    try:
        return csv.Sniffer().sniff(sample, delimiters=";,\t").delimiter
    except csv.Error:
        # Sniffer giver op ved meget små filer: vælg det tegn, der optræder oftest.
        return max(";,\t", key=sample.count)


def find_column(columns: list[str], candidates: list[str]) -> str | None:
    """Returnér det første kolonnenavn i filen, som matcher en af kandidaterne."""
    normalized = {col.strip().lower(): col for col in columns}
    for candidate in candidates:
        if candidate in normalized:
            return normalized[candidate]
    return None


def parse_amount(value: object) -> float:
    """Omsæt et beløb som "-1.234,56", "-1234.56" eller "kr. -99,00" til float."""
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace("kr.", "").replace("DKK", "")
    text = text.replace(" ", "").replace(" ", "")  # alm. og hårde mellemrum
    if not text:
        raise ValueError("tomt beløb")

    if "," in text and "." in text:
        # Det tegn, der står sidst, er decimaltegnet. "1.234,56" -> dansk format.
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif "," in text:
        text = text.replace(",", ".")
    elif re.fullmatch(r"-?\d{1,3}(\.\d{3})+", text):
        # "1.234" uden decimaler er tusindtalsseparator på dansk.
        text = text.replace(".", "")
    return float(text)


def date_part(value: object) -> str:
    """Fjern et evt. klokkeslæt: "03.01.2026 12:00" og "2026-01-03T12:00" -> kun datoen."""
    return re.split(r"[ T]", str(value).strip(), maxsplit=1)[0]


def parses_as(value: str, fmt: str) -> bool:
    try:
        datetime.strptime(value, fmt)
        return True
    except ValueError:
        return False


def detect_date_format(values: pd.Series) -> str:
    """Find det datoformat, som alle datoer i kolonnen kan læses med."""
    sample = [date_part(v) for v in values.dropna().head(200)]
    failures = {fmt: [v for v in sample if not parses_as(v, fmt)] for fmt in DATE_FORMATS}
    for fmt in DATE_FORMATS:  # rækkefølgen i DATE_FORMATS afgør, hvem der vinder
        if not failures[fmt]:
            return fmt
    # Intet format passede på alt. Vis den dato, der fejler for det format, der passede bedst.
    best = min(DATE_FORMATS, key=lambda fmt: len(failures[fmt]))
    raise CSVFormatError(
        f"Kunne ikke forstå datoen '{failures[best][0]}'. Alle datoer skal have samme format, "
        "fx 31.12.2025, 31-12-2025 eller 2025-12-31."
    )


def load_transactions(raw: bytes) -> pd.DataFrame:
    """Læs en bank-CSV og returnér kolonnerne date, description og amount.

    Negative beløb er udgifter. Rækker uden dato eller beløb springes over.
    Kaster CSVFormatError, hvis filen ikke kan forstås.
    """
    if not raw or not raw.strip():
        raise CSVFormatError("Filen er tom.")
    if len(raw) > MAX_FILE_SIZE_BYTES:
        raise CSVFormatError("Filen er for stor (max 20 MB).")
    if looks_binary(raw):
        raise CSVFormatError(
            "Filen ligner en Excel- eller anden binær fil, ikke en CSV-fil. "
            "Eksportér posteringerne som CSV fra netbanken."
        )

    text = decode_bytes(raw)
    delimiter = detect_delimiter(text)
    try:
        df = pd.read_csv(
            io.StringIO(text), sep=delimiter, dtype=str, skip_blank_lines=True, on_bad_lines="skip"
        )
    except (pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
        raise CSVFormatError(f"Filen kunne ikke læses som CSV: {exc}") from exc

    columns = list(df.columns)
    date_col = find_column(columns, DATE_COLUMNS)
    desc_col = find_column(columns, DESCRIPTION_COLUMNS)
    amount_col = find_column(columns, AMOUNT_COLUMNS)
    missing = [
        name
        for name, col in (
            ("dato", date_col),
            ("tekst/beskrivelse", desc_col),
            ("beløb", amount_col),
        )
        if col is None
    ]
    if missing:
        raise CSVFormatError(
            "Kunne ikke finde kolonne(r) til: "
            + ", ".join(missing)
            + ". Fundne kolonner: "
            + ", ".join(columns)
        )

    df = df[[date_col, desc_col, amount_col]].dropna(subset=[date_col, amount_col])
    if df.empty:
        raise CSVFormatError("Filen indeholder ingen posteringer.")

    date_format = detect_date_format(df[date_col])

    rows = []
    for date_value, description, amount_value in df.itertuples(index=False):
        try:
            rows.append(
                {
                    "date": datetime.strptime(date_part(date_value), date_format),
                    "description": str(description).strip() if pd.notna(description) else "",
                    "amount": parse_amount(amount_value),
                }
            )
        except ValueError:
            continue  # fx en "Saldo"-linje nederst i filen

    if not rows:
        raise CSVFormatError("Ingen af rækkerne havde et gyldigt beløb.")

    result = pd.DataFrame(rows)
    result["date"] = pd.to_datetime(result["date"])
    return result.sort_values("date").reset_index(drop=True)


def load_many(files: list[tuple[str, bytes]]) -> pd.DataFrame:
    """Læs flere filer (fx én pr. konto) og saml dem til én tabel.

    Fejl i én fil får en besked med filnavnet, så brugeren ved, hvilken der fejler.
    """
    keys = ["date", "description", "amount"]
    frames = []
    for name, raw in files:
        try:
            df = load_transactions(raw)
        except CSVFormatError as exc:
            raise CSVFormatError(f"{name}: {exc}") from exc
        # Nummerér ens posteringer inden for samme fil (to kaffer á 35 kr. samme dag
        # er 0 og 1). Så fjerner vi kun dubletter, der skyldes overlappende filer.
        df["occurrence"] = df.groupby(keys).cumcount()
        frames.append(df)
    combined = pd.concat(frames, ignore_index=True)
    combined = combined.drop_duplicates(subset=keys + ["occurrence"])
    return combined.drop(columns="occurrence").sort_values("date").reset_index(drop=True)

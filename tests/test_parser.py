import pytest

from subscribor.parser import CSVFormatError, load_many, load_transactions, parse_amount


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("-1.234,56", -1234.56),
        ("-129,00", -129.0),
        ("-1234.56", -1234.56),
        ("1,234.56", 1234.56),
        ("kr. -99,00", -99.0),
        ("-1.234", -1234.0),
        ("24500", 24500.0),
    ],
)
def test_parse_amount(raw, expected):
    assert parse_amount(raw) == expected


def test_danish_format_semicolon_cp1252():
    csv = "Dato;Tekst;Beløb;Saldo\n03.11.2025;Netflix;-129,00;1.000,00\n".encode("cp1252")
    df = load_transactions(csv)
    assert list(df.columns) == ["date", "description", "amount"]
    assert df.loc[0, "amount"] == -129.0
    assert df["date"].dt.day.iloc[0] == 3
    assert df["date"].dt.month.iloc[0] == 11


def test_english_format_comma_iso_dates():
    csv = b"Date,Description,Amount\n2025-11-03,Netflix,-129.00\n2025-12-03,Netflix,-129.00\n"
    df = load_transactions(csv)
    assert len(df) == 2
    assert df["amount"].sum() == -258.0


def test_skips_invalid_rows():
    csv = "Dato;Tekst;Beløb\n03.11.2025;Netflix;-129,00\n04.11.2025;Saldo;n/a\n".encode()
    assert len(load_transactions(csv)) == 1


def test_missing_columns_gives_clear_error():
    with pytest.raises(CSVFormatError, match="beløb"):
        load_transactions(b"Dato;Tekst\n03.11.2025;Netflix\n")


def test_empty_file():
    with pytest.raises(CSVFormatError, match="tom"):
        load_transactions(b"   ")


def test_unknown_date_format():
    with pytest.raises(CSVFormatError, match="igår"):
        load_transactions("Dato;Tekst;Beløb\nigår;Netflix;-129,00\n".encode())


def test_date_with_time_is_accepted():
    csv = "Dato;Tekst;Beløb\n03.11.2025 12:30;Netflix;-129,00\n".encode()
    assert load_transactions(csv)["date"].dt.day.iloc[0] == 3
    iso = b"Date,Text,Amount\n2025-11-03T08:15:00,Netflix,-129.00\n"
    assert load_transactions(iso)["date"].dt.month.iloc[0] == 11


def test_mixed_date_formats_names_the_bad_date():
    csv = "Dato;Tekst;Beløb\n03.01.2026;A;-1,00\n04.01.2026;B;-1,00\n2026-02-03;C;-1,00\n"
    with pytest.raises(CSVFormatError, match="2026-02-03"):
        load_transactions(csv.encode())


def test_excel_file_gives_clear_error():
    with pytest.raises(CSVFormatError, match="Excel"):
        load_transactions(b"PK\x03\x04\x14\x00\x06\x00" + bytes(200))


def test_utf16_file_is_read():
    csv = "Dato;Tekst;Beløb\n03.11.2025;Netflix;-129,00\n".encode("utf-16")
    assert load_transactions(csv)["amount"].iloc[0] == -129.0


def test_load_many_removes_overlap_but_keeps_real_duplicates():
    file_a = "Dato;Tekst;Beløb\n01.11.2025;Kaffe;-35,00\n01.11.2025;Kaffe;-35,00\n".encode()
    file_b = "Dato;Tekst;Beløb\n01.11.2025;Kaffe;-35,00\n02.11.2025;Bus;-24,00\n".encode()
    df = load_many([("a.csv", file_a), ("b.csv", file_b)])
    # To kaffer i fil A er ægte. Kaffen i fil B er samme postering (overlap).
    assert len(df) == 3


def test_load_many_names_the_failing_file():
    with pytest.raises(CSVFormatError, match="fejl.csv"):
        load_many([("fejl.csv", b"helt forkert indhold")])

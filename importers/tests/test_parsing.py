from datetime import date, datetime
from decimal import Decimal

import pytest

from checkoutclock_importers.parsing import (
    infer_model,
    normalize_header,
    parse_bool_status,
    parse_date,
    parse_format,
    parse_int,
    parse_lending_terms,
    parse_money,
)
from checkoutclock_importers.records import LicenseModel, MediaFormat, add_months, months_between


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Purchase Date (UTC)", "purchase date utc"),
        ("\ufeffISBN", "isbn"),
        ("B&T Key", "b and t key"),
        ("  Checkouts_Remaining ", "checkouts remaining"),
        (None, ""),
    ],
)
def test_normalize_header(raw, expected):
    assert normalize_header(raw) == expected


@pytest.mark.parametrize(
    ("raw", "order", "expected"),
    [
        ("2026-03-04", "MDY", date(2026, 3, 4)),
        ("2026-03-04T10:00:00Z", "MDY", date(2026, 3, 4)),
        ("20260304", "MDY", date(2026, 3, 4)),
        ("03/04/2026", "MDY", date(2026, 3, 4)),
        ("03/04/2026", "DMY", date(2026, 4, 3)),
        ("13/04/2026", "MDY", date(2026, 4, 13)),  # unambiguous day-first
        ("3/4/26", "MDY", date(2026, 3, 4)),
        ("2026/03/04", "DMY", date(2026, 3, 4)),
        ("4-Mar-2026", "MDY", date(2026, 3, 4)),
        ("March 4, 2026", "MDY", date(2026, 3, 4)),
        ("4 March 2026", "MDY", date(2026, 3, 4)),
        ("12/20/2026 11:59 PM", "MDY", date(2026, 12, 20)),
        (datetime(2026, 3, 4, 9, 30), "MDY", date(2026, 3, 4)),
        (date(2026, 3, 4), "MDY", date(2026, 3, 4)),
        ("", "MDY", None),
        ("Never", "MDY", None),
        (None, "MDY", None),
    ],
)
def test_parse_date(raw, order, expected):
    assert parse_date(raw, order) == expected


@pytest.mark.parametrize("raw", ["2026-02-30", "soon", "31/31/2026"])
def test_parse_date_rejects(raw):
    with pytest.raises(ValueError):
        parse_date(raw)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("1,204", 1204), ("12.0", 12), (7, 7), (7.0, 7), ("", None), ("Unlimited", None), ("n/a", None)],
)
def test_parse_int(raw, expected):
    assert parse_int(raw) == expected


@pytest.mark.parametrize("raw", ["1.5", "abc", True, 2.5])
def test_parse_int_rejects(raw):
    with pytest.raises(ValueError):
        parse_int(raw)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("$54.99", (Decimal("54.99"), None)),
        ("CA$ 1,054.99", (Decimal("1054.99"), "CAD")),
        ("USD 12", (Decimal("12.00"), "USD")),
        ("54,99 €", (Decimal("54.99"), "EUR")),
        ("1.054,99 €", (Decimal("1054.99"), "EUR")),
        ("£8.50", (Decimal("8.50"), "GBP")),
        ("(5.00)", (Decimal("-5.00"), None)),
        (19.999, (Decimal("20.00"), None)),
        ("", (None, None)),
    ],
)
def test_parse_money(raw, expected):
    assert parse_money(raw) == expected


def test_parse_money_rejects_text():
    with pytest.raises(ValueError):
        parse_money("free")


@pytest.mark.parametrize(
    ("raw", "model", "months", "checkouts"),
    [
        ("Metered by time (24 months)", LicenseModel.METERED_TIME, 24, None),
        ("Metered by checkouts (26 checkouts)", LicenseModel.METERED_CHECKOUTS, None, 26),
        (
            "Metered by time and checkouts (24 months or 36 checkouts)",
            LicenseModel.METERED_TIME_AND_CHECKOUTS,
            24,
            36,
        ),
        ("36 circs or 2 years, whichever comes first", LicenseModel.METERED_TIME_AND_CHECKOUTS, 24, 36),
        ("26 loans", LicenseModel.METERED_CHECKOUTS, None, 26),
        ("12-month license", LicenseModel.METERED_TIME, 12, None),
        ("365 days", LicenseModel.METERED_TIME, 12, None),
        ("One Copy/One User", LicenseModel.PERPETUAL, None, None),
        ("1 copy/1 user", LicenseModel.PERPETUAL, None, None),
        ("OC/OU", LicenseModel.PERPETUAL, None, None),
        ("Perpetual", LicenseModel.PERPETUAL, None, None),
        ("Cost per circ", LicenseModel.PAY_PER_USE, None, None),
        ("Pay-per-use", LicenseModel.PAY_PER_USE, None, None),
        ("Metered by checkouts", LicenseModel.METERED_CHECKOUTS, None, None),
        ("Metered by time", LicenseModel.METERED_TIME, None, None),
        ("Metered Access", None, None, None),
        ("", None, None, None),
    ],
)
def test_parse_lending_terms(raw, model, months, checkouts):
    terms = parse_lending_terms(raw)
    assert (terms.model, terms.term_months, terms.checkouts_allowed) == (model, months, checkouts)


def test_infer_model():
    assert infer_model(term_months=24, checkouts_allowed=36, expires_on=None) is LicenseModel.METERED_TIME_AND_CHECKOUTS
    assert (
        infer_model(term_months=None, checkouts_allowed=None, expires_on=date(2027, 1, 1)) is LicenseModel.METERED_TIME
    )
    assert infer_model(term_months=None, checkouts_allowed=26, expires_on=None) is LicenseModel.METERED_CHECKOUTS
    assert infer_model(term_months=None, checkouts_allowed=None, expires_on=None) is LicenseModel.PERPETUAL


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("eAudiobook", MediaFormat.AUDIOBOOK),
        ("MP3", MediaFormat.AUDIOBOOK),
        ("EPUB", MediaFormat.EBOOK),
        ("", MediaFormat.EBOOK),
        ("Video", MediaFormat.OTHER),
    ],
)
def test_parse_format(raw, expected):
    assert parse_format(raw) is expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Expired", True),
        ("Exhausted - checkouts", True),
        ("Inactive", True),
        ("Active", False),
        ("", None),
        ("pending", None),
    ],
)
def test_parse_bool_status(raw, expected):
    assert parse_bool_status(raw) is expected


def test_add_months_clamps_to_month_end():
    assert add_months(date(2025, 1, 31), 1) == date(2025, 2, 28)
    assert add_months(date(2024, 1, 31), 1) == date(2024, 2, 29)
    assert add_months(date(2025, 11, 15), 24) == date(2027, 11, 15)


def test_months_between_rounds():
    assert months_between(date(2025, 1, 15), date(2027, 1, 15)) == 24
    assert months_between(date(2025, 1, 1), date(2025, 1, 29)) == 1
    assert months_between(date(2025, 1, 30), date(2025, 2, 2)) == 0

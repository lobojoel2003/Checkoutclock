from datetime import date
from decimal import Decimal
from io import BytesIO

import pytest

from checkoutclock_importers import (
    LicenseModel,
    MediaFormat,
    Severity,
    available_importers,
    detect_importer,
    get_importer,
)
from checkoutclock_importers.base import Importer
from checkoutclock_importers.registry import DetectionError, rank_importers
from checkoutclock_importers.vendors import (
    BoundlessImporter,
    CloudLibraryImporter,
    GenericImporter,
    OverDriveImporter,
)


def by_isbn(result):
    return {r.isbn: r for r in result.records}


def test_overdrive_sample(samples):
    result = OverDriveImporter().parse(samples / "overdrive_metered_titles.csv")
    assert result.header_row == 5
    assert result.rows_read == 7  # the totals row is skipped silently
    assert len(result.records) == 6
    assert [str(e) for e in result.errors] == [
        "error: row 12, column 'ISBN': '12345' is not a valid ISBN-10 or ISBN-13; row skipped"
    ]
    records = by_isbn(result)

    time_only = records["9798000079195"]
    assert time_only.model is LicenseModel.METERED_TIME
    assert time_only.term_months == 24
    assert time_only.expires_on == date(2027, 1, 15)
    assert time_only.checkouts_used == 18
    assert time_only.price == Decimal("54.99")
    assert time_only.holds == 3
    assert time_only.vendor_title_id == "4f1c2a9e-0001"

    by_checkouts = records["9798000158388"]
    assert by_checkouts.title == "Salt and Signal: A Lighthouse Mystery"
    assert by_checkouts.model is LicenseModel.METERED_CHECKOUTS
    assert (by_checkouts.checkouts_allowed, by_checkouts.checkouts_used) == (26, 22)
    assert by_checkouts.checkouts_remaining == 4
    assert by_checkouts.expires_on is None

    both = records["9798000237571"]
    assert both.model is LicenseModel.METERED_TIME_AND_CHECKOUTS
    assert (both.term_months, both.checkouts_allowed) == (24, 36)

    assert records["9798000316764"].model is LicenseModel.PERPETUAL
    assert records["9798000395950"].media_format is MediaFormat.AUDIOBOOK
    ppu = records["9798000475140"]
    assert ppu.model is LicenseModel.PAY_PER_USE
    assert ppu.ppu_price == Decimal("2.99")


def test_cloudlibrary_sample(samples):
    result = CloudLibraryImporter().parse(samples / "cloudlibrary_licenses.csv")
    records = by_isbn(result)
    assert len(records) == 4
    assert len(result.errors) == 1
    bright = records["9798000554333"]
    assert bright.model is LicenseModel.METERED_CHECKOUTS
    assert (bright.checkouts_allowed, bright.checkouts_used, bright.copies) == (26, 24, 2)
    assert records["9798000633526"].model is LicenseModel.METERED_TIME_AND_CHECKOUTS
    assert records["9798000712719"].model is LicenseModel.PERPETUAL
    assert records["9798000079195"].vendor == "cloudlibrary"


def test_boundless_sample_reads_tsv_and_month_names(samples):
    result = BoundlessImporter().parse(samples / "boundless_collection.tsv")
    records = by_isbn(result)
    assert len(records) == 4
    metered = records["9798000791905"]
    # "Metered Access" is not understood, so the model comes from the columns.
    assert metered.model is LicenseModel.METERED_TIME
    assert metered.term_months == 24
    assert metered.purchased_on == date(2025, 3, 4)
    assert [w.column for w in result.warnings] == ["License Type"]
    assert records["9798000871096"].checkouts_remaining == 1
    assert records["9798001029472"].model is LicenseModel.PERPETUAL
    assert records["9798000791905"].vendor_title_id == "0091827364"


def test_generic_template_keeps_row_vendor_and_status(samples):
    result = GenericImporter().parse(samples / "checkoutclock_template.csv")
    records = by_isbn(result)
    assert {r.vendor for r in result.records} == {"palace", "hoopla"}
    expired = records["9798001187851"]
    assert expired.expired is True
    assert expired.is_expired(date(2026, 1, 1)) is True
    assert expired.model is LicenseModel.METERED_TIME_AND_CHECKOUTS
    assert records["9798001267041"].ppu_price == Decimal("1.99")
    assert result.ok


@pytest.mark.parametrize(
    ("filename", "slug"),
    [
        ("overdrive_metered_titles.csv", "overdrive"),
        ("cloudlibrary_licenses.csv", "cloudlibrary"),
        ("boundless_collection.tsv", "boundless"),
        ("checkoutclock_template.csv", "generic"),
    ],
)
def test_detection(samples, filename, slug):
    assert detect_importer(samples / filename).slug == slug


def test_detection_prefers_template_on_plain_headers():
    data = b"ISBN,Title,Price\n9780306406157,A Book,10\n"
    assert detect_importer(data).slug == "generic"


def test_detection_fails_without_isbn_or_title():
    with pytest.raises(DetectionError):
        detect_importer(b"Name,Amount\nx,1\n")
    assert rank_importers(b"Name,Amount\nx,1\n") == []


def test_get_importer():
    assert get_importer("overdrive") is OverDriveImporter
    with pytest.raises(DetectionError, match="available"):
        get_importer("nope")
    assert set(available_importers()) >= {"overdrive", "cloudlibrary", "boundless", "generic"}


def test_xlsx_with_cover_sheet():
    openpyxl = pytest.importorskip("openpyxl")
    workbook = openpyxl.Workbook()
    cover = workbook.active
    cover.title = "About"
    cover["A1"] = "Synthetic export"
    sheet = workbook.create_sheet("Licenses")
    sheet.append(
        [
            "Item ID",
            "Title",
            "Author",
            "ISBN",
            "License Type",
            "Purchase Date",
            "Expiration Date",
            "Loan Limit",
            "Loans Used",
            "Price",
        ]
    )
    sheet.append(
        [
            "cl-1",
            "Bright Water",
            "Cass Moreno",
            9798000554333,
            "24 months",
            date(2025, 1, 2),
            date(2027, 1, 2),
            None,
            7,
            42.5,
        ]
    )
    buffer = BytesIO()
    workbook.save(buffer)
    data = buffer.getvalue()

    importer = detect_importer(data, "export.xlsx")
    assert importer.slug == "cloudlibrary"
    result = importer.parse(data, "export.xlsx")
    (record,) = result.records
    assert record.isbn == "9798000554333"
    assert record.expires_on == date(2027, 1, 2)
    assert record.price == Decimal("42.50")


def test_column_map_overrides_aliases():
    data = b"ISBN,Title,Valid Until,Lending model\n9780306406157,A Book,2027-05-01,Metered by time (24 months)\n"
    result = OverDriveImporter(column_map={"expires_on": "Valid Until"}).parse(data)
    assert result.records[0].expires_on == date(2027, 5, 1)
    assert result.columns["expires_on"] == "Valid Until"


def test_unknown_column_map_field_is_rejected():
    with pytest.raises(ValueError, match="unknown field"):
        OverDriveImporter(column_map={"colour": "x"})


def test_derived_fields_and_warnings():
    data = (
        b"ISBN,Title,Purchase date,Lending model,Checkouts used,Price,Owned,Expires\n"
        b"9780306406157,Derived,2025-01-31,Metered by time and checkouts (1 month or 5 checkouts),9,abc,-2,nonsense\n"
    )
    result = OverDriveImporter().parse(data)
    (record,) = result.records
    assert record.expires_on == date(2025, 2, 28)  # purchase + term, clamped to month end
    assert record.price is None
    assert record.copies == 1
    messages = [i.message for i in result.warnings]
    assert any("not a price" in m for m in messages)
    assert any("negative value" in m for m in messages)
    assert any("not a date" in m for m in messages)
    assert any("more than the 5 allowed" in m for m in messages)
    assert all(i.severity is Severity.WARNING for i in result.warnings)


def test_term_derived_from_expiry_and_dmy_dates():
    data = b"ISBN;Title;Purchase date;Expires;Price\n9780306406157;Dates;15/01/2025;15/01/2027;12,50\n"
    result = GenericImporter(date_order="DMY", currency="CAD").parse(data)
    (record,) = result.records
    assert record.model is LicenseModel.METERED_TIME
    assert record.term_months == 24
    assert record.currency == "CAD"
    assert record.price == Decimal("12.50")


def test_missing_header_is_an_error():
    result = OverDriveImporter().parse(b"just,some,text\n1,2,3\n")
    assert not result.ok
    assert "no header row" in result.errors[0].message


def test_header_only_file_warns():
    result = GenericImporter().parse(b"isbn,title\n")
    assert result.records == []
    assert "no license rows" in result.warnings[0].message


def test_duplicate_purchases_get_distinct_keys():
    data = b"ISBN,Title,Purchase date,Expires\n9780306406157,Twin,2025-01-01,2027-01-01\n9780306406157,Twin,2025-01-01,2027-01-01\n"
    keys = [r.license_id for r in GenericImporter().parse(data).records]
    assert keys == ["9780306406157:2025-01-01:1", "9780306406157:2025-01-01:2"]


def test_missing_title_rejects_row():
    result = GenericImporter().parse(b"isbn,title\n9780306406157,\n")
    assert "title is missing" in result.errors[0].message


def test_record_to_dict_is_json_friendly(samples):
    record = OverDriveImporter().parse(samples / "overdrive_metered_titles.csv").records[0]
    data = record.to_dict()
    assert data["purchased_on"] == "2025-01-15"
    assert data["price"] == "54.99"
    assert data["model"] == "metered_time"
    assert data["checkouts_remaining"] is None


def test_is_expired_rules():
    from checkoutclock_importers import LicenseRecord

    base = {"vendor": "x", "license_id": "1", "isbn": "9780306406157", "title": "t"}
    by_time = LicenseRecord(**base, model=LicenseModel.METERED_TIME, expires_on=date(2026, 1, 1))
    assert by_time.is_expired(date(2026, 1, 1))
    assert not by_time.is_expired(date(2025, 12, 31))
    by_checkouts = LicenseRecord(**base, model=LicenseModel.METERED_CHECKOUTS, checkouts_allowed=26, checkouts_used=26)
    assert by_checkouts.is_expired(date(2025, 1, 1))
    assert not LicenseRecord(**base).is_expired(date(2100, 1, 1))
    from_term = LicenseRecord(**base, model=LicenseModel.METERED_TIME, purchased_on=date(2025, 1, 1), term_months=12)
    assert from_term.time_expires_on == date(2026, 1, 1)


def test_plugin_subclass_contract():
    class Custom(Importer):
        slug = "custom"
        vendor = "custom"
        signature = frozenset({"custom key"})
        extra_columns = {"vendor_title_id": ("custom key",)}

    assert Custom.score(["Custom Key", "ISBN", "Title"]) > 0.75

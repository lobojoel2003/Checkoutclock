import datetime as dt

import pytest

from checkoutclock.catalog.models import ImportBatch, License, LicenseSnapshot, Title, Vendor
from checkoutclock.catalog.services import ImportFailed, ImportOptions, import_report

pytestmark = pytest.mark.django_db
AS_OF = dt.date(2026, 12, 1)


def load(samples, name, as_of=AS_OF, **options):
    path = samples / name
    return import_report(path.read_bytes(), path.name, ImportOptions(as_of=as_of, **options))


def test_overdrive_import_creates_titles_licenses_and_snapshots(samples, user):
    path = samples / "overdrive_metered_titles.csv"
    batch = import_report(path.read_bytes(), path.name, ImportOptions(as_of=AS_OF), user=user)
    assert batch.status == ImportBatch.Status.PARTIAL
    assert batch.vendor.slug == "overdrive"
    assert batch.imported_by == user
    assert (batch.rows_read, batch.rows_rejected, batch.licenses_created, batch.titles_created) == (7, 1, 6, 6)
    assert batch.issues[0]["severity"] in {"warning", "error"}
    assert batch.columns["vendor_title_id"] == "Reserve ID"
    assert License.objects.count() == 6
    assert LicenseSnapshot.objects.filter(batch=batch).count() == 6
    lic = License.objects.get(title__isbn="9798000158388")
    assert lic.model == "metered_checkouts"
    assert (lic.checkouts_allowed, lic.checkouts_used, lic.checkouts_remaining) == (26, 22, 4)
    assert lic.last_seen_on == AS_OF


def test_reimport_updates_in_place_and_replaces_same_day_snapshot(samples):
    load(samples, "overdrive_metered_titles.csv")
    again = load(samples, "overdrive_metered_titles.csv")
    assert (again.licenses_created, again.licenses_updated) == (0, 6)
    assert License.objects.count() == 6
    assert LicenseSnapshot.objects.count() == 6  # same as_of: replaced, not duplicated
    later = load(samples, "overdrive_metered_titles.csv", as_of=AS_OF + dt.timedelta(days=14))
    assert later.licenses_updated == 6
    assert LicenseSnapshot.objects.count() == 12


def test_titles_are_shared_across_vendors(samples):
    load(samples, "overdrive_metered_titles.csv")
    load(samples, "cloudlibrary_licenses.csv")
    title = Title.objects.get(isbn="9798000079195")
    assert sorted(title.licenses.values_list("vendor__slug", flat=True)) == ["cloudlibrary", "overdrive"]


def test_generic_template_creates_vendors_per_row(samples):
    batch = load(samples, "checkoutclock_template.csv")
    assert batch.status == ImportBatch.Status.OK
    assert set(Vendor.objects.values_list("slug", flat=True)) >= {"palace", "hoopla"}
    expired = License.objects.get(vendor_license_id="PAL-1002")
    assert expired.reported_expired is True
    assert expired.ended_on == dt.date(2026, 12, 1)  # by time: expiry 2026-12-01 <= as_of


def test_ended_on_is_kept_from_first_sighting(samples):
    load(samples, "cloudlibrary_licenses.csv", as_of=dt.date(2026, 12, 10))
    lic = License.objects.get(title__isbn="9798000633526")  # expires 2026-12-05
    assert lic.ended_on == dt.date(2026, 12, 5)
    load(samples, "cloudlibrary_licenses.csv", as_of=dt.date(2026, 12, 20))
    lic.refresh_from_db()
    assert lic.ended_on == dt.date(2026, 12, 5)


def test_explicit_importer_and_options(samples):
    batch = load(samples, "boundless_collection.tsv", importer="boundless", date_order="DMY", currency="CAD")
    assert batch.importer == "boundless"
    # "$" alone names no currency, so the option applies.
    assert set(License.objects.values_list("currency", flat=True)) == {"CAD"}
    assert batch.warnings == 1


def test_unreadable_file_raises():
    with pytest.raises(ImportFailed):
        import_report(b"Name,Amount\nx,1\n", "nonsense.csv")
    with pytest.raises(ImportFailed):
        import_report(b"isbn,title\n", "x.csv", ImportOptions(importer="does-not-exist"))
    assert not ImportBatch.objects.exists()


def test_file_with_only_bad_rows_is_recorded_as_failed():
    batch = import_report(b"ISBN,Title\n123,Bad\n", "bad.csv", ImportOptions(as_of=AS_OF))
    assert batch.status == ImportBatch.Status.FAILED
    assert batch.rows_rejected == 1
    assert not License.objects.exists()


def test_blank_author_does_not_erase_existing(samples):
    load(samples, "overdrive_metered_titles.csv")
    data = b"isbn,title,author\n9798000079195,The Lantern Orchard,\n"
    import_report(data, "t.csv", ImportOptions(as_of=AS_OF, importer="generic"))
    assert Title.objects.get(isbn="9798000079195").author == "Mara Ellison"

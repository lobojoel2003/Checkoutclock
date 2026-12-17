"""Load parsed vendor reports into the database."""

from __future__ import annotations

import datetime as dt
import hashlib
import logging
from collections.abc import Iterable
from dataclasses import dataclass

from django.contrib.auth.models import AbstractBaseUser
from django.db import transaction
from django.utils import timezone

from checkoutclock.catalog.models import ImportBatch, License, LicenseSnapshot, Title, Vendor
from checkoutclock_importers import (
    DetectionError,
    Importer,
    ImportResult,
    LicenseRecord,
    Severity,
    get_importer,
)
from checkoutclock_importers.registry import choose_importer, rank_importers
from checkoutclock_importers.tabular import UnreadableFileError, read_rows

log = logging.getLogger(__name__)

#: Issues stored per batch; a broken export can produce thousands of identical warnings.
MAX_STORED_ISSUES = 500

LICENSE_FIELDS = (
    "title_id",
    "vendor_title_id",
    "model",
    "purchased_on",
    "expires_on",
    "term_months",
    "checkouts_allowed",
    "checkouts_used",
    "copies",
    "price",
    "currency",
    "ppu_price",
    "holds",
    "reported_expired",
    "ended_on",
    "last_seen_on",
    "last_batch",
    "updated_at",
)


class ImportFailed(Exception):
    """The file could not be read at all; nothing was stored."""


@dataclass(frozen=True)
class ImportOptions:
    importer: str | None = None
    as_of: dt.date | None = None
    date_order: str = "MDY"
    currency: str | None = None


def build_importer(data: bytes, filename: str, options: ImportOptions) -> Importer:
    kwargs = {"date_order": options.date_order, "currency": options.currency}
    try:
        if options.importer:
            return get_importer(options.importer)(**kwargs)  # type: ignore[arg-type]
        return choose_importer(rank_importers(data, filename))(**kwargs)  # type: ignore[arg-type]
    except (DetectionError, UnreadableFileError) as exc:
        raise ImportFailed(str(exc)) from exc


def import_report(
    data: bytes,
    filename: str,
    options: ImportOptions | None = None,
    user: AbstractBaseUser | None = None,
) -> ImportBatch:
    """Parse a vendor report and upsert its titles, licenses and checkout snapshots.

    Raises :class:`ImportFailed` when the file is unreadable. A readable file
    with rejected rows is imported; the rejected rows are listed on the batch.
    """
    options = options or ImportOptions()
    importer = build_importer(data, filename, options)
    try:
        result = importer.parse_rows(read_rows(data, filename))
    except UnreadableFileError as exc:
        raise ImportFailed(str(exc)) from exc
    as_of = options.as_of or timezone.localdate()
    batch = _store(result, importer, data, filename, as_of, user)
    log.info(
        "imported %s with %s: %s created, %s updated, %s rejected",
        filename,
        importer.slug,
        batch.licenses_created,
        batch.licenses_updated,
        batch.rows_rejected,
    )
    return batch


def _issue_dicts(result: ImportResult) -> list[dict[str, object]]:
    return [
        {"severity": i.severity.value, "row": i.row, "column": i.column, "message": i.message}
        for i in result.issues[:MAX_STORED_ISSUES]
    ]


@transaction.atomic
def _store(
    result: ImportResult,
    importer: Importer,
    data: bytes,
    filename: str,
    as_of: dt.date,
    user: AbstractBaseUser | None,
) -> ImportBatch:
    errors = [i for i in result.issues if i.severity is Severity.ERROR]
    batch = ImportBatch.objects.create(
        vendor=Vendor.for_slug(importer.vendor),
        importer=importer.slug,
        filename=filename[:255],
        sha256=hashlib.sha256(data).hexdigest(),
        as_of=as_of,
        imported_by=user if user is not None and user.is_authenticated else None,
        rows_read=result.rows_read,
        rows_rejected=sum(1 for i in errors if i.row is not None),
        warnings=len(result.issues) - len(errors),
        issues=_issue_dicts(result),
        columns=result.columns,
    )
    if not result.records:
        batch.status = ImportBatch.Status.FAILED
        batch.save(update_fields=["status"])
        return batch

    records = _dedupe(result.records)
    vendors = {slug: Vendor.for_slug(slug) for slug in {r.vendor for r in records}}
    titles, titles_created = _upsert_titles(records)

    existing = {
        (lic.vendor_id, lic.vendor_license_id): lic
        for lic in License.objects.filter(
            vendor__in=vendors.values(), vendor_license_id__in={r.license_id for r in records}
        )
    }
    to_create: list[License] = []
    to_update: list[License] = []
    for record in records:
        vendor = vendors[record.vendor]
        lic = existing.get((vendor.id, record.license_id))
        if lic is None:
            lic = License(vendor=vendor, vendor_license_id=record.license_id, first_batch=batch)
            to_create.append(lic)
        else:
            to_update.append(lic)
        _apply(lic, record, titles[record.isbn], batch, as_of)

    License.objects.bulk_create(to_create, batch_size=500)
    License.objects.bulk_update(to_update, LICENSE_FIELDS, batch_size=500)

    licenses = to_create + to_update
    LicenseSnapshot.objects.filter(license__in=[lic.pk for lic in to_update], as_of=as_of).delete()
    LicenseSnapshot.objects.bulk_create(
        [
            LicenseSnapshot(license=lic, batch=batch, as_of=as_of, checkouts_used=lic.checkouts_used, holds=lic.holds)
            for lic in licenses
        ],
        batch_size=1000,
    )

    batch.licenses_created = len(to_create)
    batch.licenses_updated = len(to_update)
    batch.titles_created = titles_created
    batch.status = ImportBatch.Status.PARTIAL if errors else ImportBatch.Status.OK
    batch.save(update_fields=["licenses_created", "licenses_updated", "titles_created", "status"])
    return batch


def _dedupe(records: Iterable[LicenseRecord]) -> list[LicenseRecord]:
    """A license listed twice in one report keeps its last row."""
    unique: dict[tuple[str, str], LicenseRecord] = {}
    for record in records:
        unique[(record.vendor, record.license_id)] = record
    return list(unique.values())


def _upsert_titles(records: list[LicenseRecord]) -> tuple[dict[str, Title], int]:
    by_isbn: dict[str, LicenseRecord] = {}
    for record in records:
        by_isbn.setdefault(record.isbn, record)
    titles = Title.objects.in_bulk(list(by_isbn), field_name="isbn")
    new = [
        Title(
            isbn=isbn,
            title=r.title[:500],
            author=r.author[:300],
            publisher=r.publisher[:300],
            media_format=r.media_format.value,
        )
        for isbn, r in by_isbn.items()
        if isbn not in titles
    ]
    Title.objects.bulk_create(new, batch_size=500)
    changed = []
    for isbn, title in titles.items():
        record = by_isbn[isbn]
        # Fill gaps only: one vendor's blank author must not erase another's.
        updates = {
            "author": record.author[:300],
            "publisher": record.publisher[:300],
        }
        dirty = False
        for field, value in updates.items():
            if value and not getattr(title, field):
                setattr(title, field, value)
                dirty = True
        if dirty:
            title.updated_at = timezone.now()
            changed.append(title)
    if changed:
        Title.objects.bulk_update(changed, ["author", "publisher", "updated_at"])
    titles.update({t.isbn: t for t in new})
    return titles, len(new)


def _apply(lic: License, record: LicenseRecord, title: Title, batch: ImportBatch, as_of: dt.date) -> None:
    lic.title = title
    lic.vendor_title_id = record.vendor_title_id[:100]
    lic.model = record.model.value
    lic.purchased_on = record.purchased_on
    lic.expires_on = record.time_expires_on
    lic.term_months = record.term_months
    lic.checkouts_allowed = record.checkouts_allowed
    lic.checkouts_used = record.checkouts_used
    lic.copies = record.copies
    lic.price = record.price
    lic.currency = record.currency[:3]
    lic.ppu_price = record.ppu_price
    lic.holds = record.holds
    lic.reported_expired = record.expired
    lic.last_seen_on = as_of
    lic.last_batch = batch
    lic.updated_at = timezone.now()  # bulk_update does not apply auto_now
    if lic.is_ended(as_of):
        if lic.ended_on is None:
            ended = as_of
            if lic.expires_on and lic.expires_on <= as_of:
                ended = lic.expires_on
            lic.ended_on = ended
    else:
        lic.ended_on = None

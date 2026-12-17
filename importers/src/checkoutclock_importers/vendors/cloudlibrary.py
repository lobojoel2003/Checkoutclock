"""cloudLibrary (Bibliotheca) collection reports."""

from __future__ import annotations

from typing import ClassVar

from checkoutclock_importers.base import Importer


class CloudLibraryImporter(Importer):
    """Reads cloudLibrary collection/license exports.

    cloudLibrary counts *loans* rather than checkouts: ``Loan Limit``,
    ``Loans Used`` and ``Loans Remaining``.
    """

    slug = "cloudlibrary"
    vendor = "cloudlibrary"
    name = "cloudLibrary"
    description = "cloudLibrary collection/license report (CSV or XLSX)."
    extra_columns: ClassVar[dict[str, tuple[str, ...]]] = {
        "vendor_title_id": ("item id", "cloudlibrary id", "document id", "content id"),
        "checkouts_allowed": ("loan limit", "loans allowed", "max loans"),
        "checkouts_used": ("loans used", "loans", "total loans"),
        "checkouts_remaining": ("loans remaining", "remaining loans"),
        "expires_on": ("expiration date", "license expiration date", "expires"),
        "lending_model": ("license type", "license model", "loan model"),
        "copies": ("copies", "quantity", "licenses"),
    }
    signature = frozenset({"item id", "loan limit", "loans used", "loans remaining", "license type"})

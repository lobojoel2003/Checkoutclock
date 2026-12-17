"""OverDrive Marketplace title and license reports."""

from __future__ import annotations

from typing import Any, ClassVar

from checkoutclock_importers.base import Importer


class OverDriveImporter(Importer):
    """Reads OverDrive Marketplace exports such as the metered titles report.

    OverDrive identifies titles by *Reserve ID* and writes lending terms as text,
    for example ``Metered by checkouts (26 checkouts)`` or
    ``Metered by time and checkouts (24 months or 36 checkouts)``.
    """

    slug = "overdrive"
    vendor = "overdrive"
    name = "OverDrive"
    description = "OverDrive Marketplace title/license report (CSV or XLSX)."
    extra_columns: ClassVar[dict[str, tuple[str, ...]]] = {
        "vendor_title_id": ("reserve id", "reserveid", "overdrive id", "title id"),
        "lending_model": ("lending model", "lending models", "license model"),
        "checkouts_remaining": ("checkouts remaining", "checkouts left"),
        "checkouts_used": ("checkouts used", "total checkouts", "circulation"),
        "copies": ("owned", "owned copies", "copies owned"),
        "purchased_on": ("purchase date", "date purchased", "order date"),
        "expires_on": ("expires", "expiration date", "license expiration"),
        "license_id": ("license id", "order id"),
        "ppu_price": ("cpc price", "cost per circ"),
    }
    signature = frozenset({"reserve id", "lending model", "creator", "checkouts remaining", "owned"})

    def adjust(self, cells: dict[str, Any]) -> dict[str, Any]:
        # Some exports write "Expires" as "26 checkouts" for checkout-only licenses.
        expires = cells.get("expires_on")
        if isinstance(expires, str) and "checkout" in expires.lower():
            if cells.get("lending_model") in (None, ""):
                cells["lending_model"] = expires
            cells["expires_on"] = None
        return cells

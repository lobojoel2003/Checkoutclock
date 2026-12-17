"""Boundless (Baker & Taylor) collection reports."""

from __future__ import annotations

from typing import ClassVar

from checkoutclock_importers.base import Importer


class BoundlessImporter(Importer):
    """Reads Boundless collection/license exports.

    Baker & Taylor identifies titles by *BTKey* and counts *circs*:
    ``Circs Allowed``, ``Circs Used`` and ``Circs Remaining``.
    """

    slug = "boundless"
    vendor = "boundless"
    name = "Boundless"
    description = "Boundless (Baker & Taylor) collection/license report (CSV or XLSX)."
    extra_columns: ClassVar[dict[str, tuple[str, ...]]] = {
        "vendor_title_id": ("btkey", "bt key", "b and t key", "item id"),
        "checkouts_allowed": ("circs allowed", "circ limit", "circulation limit"),
        "checkouts_used": ("circs used", "circs", "total circs", "circulations"),
        "checkouts_remaining": ("circs remaining", "remaining circs"),
        "expires_on": ("license expiration", "license expiration date", "expiration date"),
        "lending_model": ("license type", "license model"),
        "copies": ("qty", "quantity", "copies"),
        "price": ("unit price", "price"),
    }
    signature = frozenset({"btkey", "bt key", "circs allowed", "circs used", "circs remaining"})

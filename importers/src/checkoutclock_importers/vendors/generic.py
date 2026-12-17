"""The Checkoutclock template: one CSV layout any vendor's data can be pasted into."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any, ClassVar

from checkoutclock_importers import parsing
from checkoutclock_importers.base import Importer

#: Columns of the template, in order. Only ``isbn`` and ``title`` are required.
TEMPLATE_COLUMNS = (
    "vendor",
    "license_id",
    "isbn",
    "title",
    "author",
    "publisher",
    "format",
    "license_model",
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
    "status",
)

TEMPLATE_EXAMPLE = (
    "other",
    "LIC-000123",
    "978-0-00-000000-2",
    "Example Title",
    "Example Author",
    "Example Press",
    "ebook",
    "24 months or 36 checkouts",
    "2025-01-15",
    "2027-01-15",
    "24",
    "36",
    "11",
    "1",
    "55.00",
    "USD",
    "2.99",
    "0",
    "active",
)


class GenericImporter(Importer):
    """Reads the Checkoutclock CSV template (see ``checkoutclock-import template``)."""

    slug = "generic"
    vendor = "other"
    name = "Checkoutclock template"
    description = "Any vendor, using the Checkoutclock CSV template columns."
    extra_columns: ClassVar[dict[str, tuple[str, ...]]] = {
        "vendor": ("vendor", "vendor name", "platform", "supplier"),
        "lending_model": ("license model", "license_model"),
        "purchased_on": ("purchased on",),
        "expires_on": ("expires on",),
        "ppu_price": ("ppu price",),
    }
    signature = frozenset({"license id", "license model", "purchased on", "expires on", "checkouts allowed"})

    def row_vendor(self, cells: Mapping[str, Any]) -> str:
        text = parsing.clean_text(cells.get("vendor")).lower()
        slug = re.sub(r"[^a-z0-9]+", "", text)
        return slug or self.vendor

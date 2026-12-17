"""The importer every vendor builds on: locate the header, map columns, build records."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal
from typing import Any, ClassVar

from checkoutclock_importers import parsing
from checkoutclock_importers.isbn import ISBNError, to_isbn13
from checkoutclock_importers.records import (
    ImportIssue,
    ImportResult,
    LicenseRecord,
    Severity,
    add_months,
    months_between,
)
from checkoutclock_importers.tabular import Row, Source, read_bytes, read_rows

#: Canonical fields and the header spellings (already normalized) that map onto them.
#: Vendor importers extend these lists; the first alias found in a file wins.
COMMON_COLUMNS: dict[str, tuple[str, ...]] = {
    "vendor": (),
    "isbn": ("isbn", "isbn 13", "isbn13", "eisbn", "e isbn", "ean", "isbn ean", "product isbn", "digital isbn"),
    "title": ("title", "title name", "book title", "product title"),
    "subtitle": ("subtitle", "sub title"),
    "author": ("author", "creator", "authors", "primary author", "author name", "contributor", "creators"),
    "publisher": ("publisher", "imprint", "publisher name"),
    "format": ("format", "media type", "product format", "content type", "medium", "media format"),
    "license_id": ("license id", "licence id", "license number", "licence number", "order line id", "transaction id"),
    "vendor_title_id": (),
    "lending_model": (
        "lending model",
        "license type",
        "licence type",
        "license model",
        "licence model",
        "license terms",
        "licence terms",
        "lending terms",
        "access model",
        "terms",
    ),
    "purchased_on": (
        "purchase date",
        "date purchased",
        "purchased on",
        "purchased",
        "order date",
        "acquisition date",
        "acquired",
        "activation date",
        "license start date",
        "start date",
    ),
    "expires_on": (
        "expiration date",
        "expiry date",
        "license expiration date",
        "license expiration",
        "licence expiry date",
        "license expires",
        "expires on",
        "expires",
        "expiration",
        "expiry",
        "end date",
        "license end date",
    ),
    "term_months": ("term months", "license term months", "license length months", "term in months", "license term"),
    "checkouts_allowed": (
        "checkouts allowed",
        "checkout limit",
        "max checkouts",
        "total checkouts allowed",
        "circulation limit",
        "circs allowed",
        "loan limit",
        "lends allowed",
    ),
    "checkouts_used": (
        "checkouts used",
        "checkouts to date",
        "lifetime checkouts",
        "total checkouts",
        "checkouts",
        "circs used",
        "circulations",
        "loans used",
        "lends used",
    ),
    "checkouts_remaining": (
        "checkouts remaining",
        "remaining checkouts",
        "circs remaining",
        "remaining circs",
        "loans remaining",
        "remaining loans",
        "lends remaining",
    ),
    "copies": ("copies", "copies owned", "owned copies", "quantity", "qty", "units", "number of copies"),
    "price": (
        "price",
        "unit price",
        "purchase price",
        "price paid",
        "license price",
        "licence price",
        "cost",
        "amount",
        "list price",
    ),
    "currency": ("currency", "currency code"),
    "ppu_price": (
        "cost per circ",
        "cpc price",
        "ppu price",
        "pay per use price",
        "price per circ",
        "price per checkout",
        "cost per checkout",
    ),
    "holds": ("holds", "current holds", "active holds", "holds count", "hold count", "patron holds", "number of holds"),
    "status": ("status", "license status", "licence status"),
}


class Importer:
    """Base class for vendor report importers.

    Subclasses set the class attributes and may override :meth:`adjust` to
    handle a vendor quirk. Everything else (header search, type parsing,
    validation, derived fields) is shared.
    """

    slug: ClassVar[str] = ""
    vendor: ClassVar[str] = ""
    name: ClassVar[str] = ""
    description: ClassVar[str] = ""
    #: Extra header aliases on top of :data:`COMMON_COLUMNS`, tried first.
    extra_columns: ClassVar[Mapping[str, Sequence[str]]] = {}
    #: Normalized headers that point at this vendor when detecting a file.
    signature: ClassVar[frozenset[str]] = frozenset()
    required: ClassVar[frozenset[str]] = frozenset({"isbn", "title"})
    default_currency: ClassVar[str] = "USD"

    def __init__(
        self,
        *,
        column_map: Mapping[str, str] | None = None,
        date_order: parsing.DateOrder = "MDY",
        currency: str | None = None,
    ) -> None:
        self.column_map = {field: parsing.normalize_header(h) for field, h in (column_map or {}).items()}
        unknown = set(self.column_map) - set(COMMON_COLUMNS)
        if unknown:
            raise ValueError(f"unknown field(s) in column map: {', '.join(sorted(unknown))}")
        self.date_order = date_order
        self.currency = currency or self.default_currency

    # ------------------------------------------------------------------ columns
    @classmethod
    def aliases(cls) -> dict[str, tuple[str, ...]]:
        merged: dict[str, tuple[str, ...]] = {}
        for field, common in COMMON_COLUMNS.items():
            extra = tuple(parsing.normalize_header(a) for a in cls.extra_columns.get(field, ()))
            merged[field] = extra + tuple(a for a in common if a not in extra)
        return merged

    def resolve_columns(self, headers: Sequence[object]) -> dict[str, int]:
        """Map canonical fields onto column indexes for one header row."""
        normalized = [parsing.normalize_header(h) for h in headers]
        positions: dict[str, int] = {}
        for index, header in enumerate(normalized):
            if header and header not in positions:
                positions[header] = index
        resolved: dict[str, int] = {}
        taken: set[int] = set()
        for field, header in self.column_map.items():
            if header in positions:
                resolved[field] = positions[header]
                taken.add(positions[header])
        for field, aliases in self.aliases().items():
            if field in resolved:
                continue
            for alias in aliases:
                found = positions.get(alias)
                if found is not None and found not in taken:
                    resolved[field] = found
                    taken.add(found)
                    break
        return resolved

    @classmethod
    def score(cls, headers: Sequence[object]) -> float:
        """How confident we are (0..1) that a header row comes from this vendor."""
        normalized = {parsing.normalize_header(h) for h in headers if h is not None}
        resolved = cls().resolve_columns(list(headers))
        if not cls.required <= resolved.keys():
            return 0.0
        signature_hits = len(cls.signature & normalized) / len(cls.signature) if cls.signature else 0.0
        coverage = len(resolved) / len(COMMON_COLUMNS)
        return round(0.75 * signature_hits + 0.25 * min(coverage * 2, 1.0), 4)

    def locate_header(self, rows: Sequence[Row], search: int = 25) -> int | None:
        """Index of the header row: vendor exports often start with a title block."""
        best_index, best_count = None, 1
        for index, row in enumerate(rows[:search]):
            resolved = self.resolve_columns(row)
            if not self.required <= resolved.keys():
                continue
            if len(resolved) > best_count:
                best_index, best_count = index, len(resolved)
        return best_index

    # ------------------------------------------------------------------ parsing
    def parse(self, source: Source, filename: str | None = None) -> ImportResult:
        data, name = read_bytes(source)
        return self.parse_rows(read_rows(data, filename or name))

    def parse_rows(self, rows: Sequence[Row]) -> ImportResult:
        result = ImportResult(importer=self.slug, vendor=self.vendor)
        header_index = self.locate_header(rows)
        if header_index is None:
            missing = ", ".join(sorted(self.required))
            result.issues.append(
                ImportIssue(Severity.ERROR, f"no header row with the required columns ({missing}) was found")
            )
            return result
        headers = rows[header_index]
        columns = self.resolve_columns(headers)
        result.header_row = header_index + 1
        result.columns = {field: str(headers[i]).strip() for field, i in sorted(columns.items(), key=lambda kv: kv[1])}

        seen_keys: Counter[str] = Counter()
        for offset, row in enumerate(rows[header_index + 1 :], start=header_index + 2):
            cells = {field: (row[i] if i < len(row) else None) for field, i in columns.items()}
            if all(parsing.is_empty(v) for v in cells.values()):
                continue
            if self._is_summary_row(cells):
                continue
            result.rows_read += 1
            record = self._build(cells, offset, headers, columns, result.issues, seen_keys)
            if record is not None:
                result.records.append(record)
        if result.rows_read == 0:
            result.issues.append(ImportIssue(Severity.WARNING, "the report has a header but no license rows"))
        return result

    @staticmethod
    def _is_summary_row(cells: Mapping[str, Any]) -> bool:
        isbn = cells.get("isbn")
        title = parsing.clean_text(cells.get("title")).lower()
        return parsing.is_empty(isbn) and (title.startswith(("total", "grand total", "subtotal")) or not title)

    def _build(
        self,
        cells: dict[str, Any],
        row_number: int,
        headers: Row,
        columns: Mapping[str, int],
        issues: list[ImportIssue],
        seen_keys: Counter[str],
    ) -> LicenseRecord | None:
        def column_name(field: str) -> str | None:
            index = columns.get(field)
            return str(headers[index]).strip() if index is not None else None

        def warn(field: str, message: str) -> None:
            issues.append(ImportIssue(Severity.WARNING, message, row_number, column_name(field)))

        def as_date(field: str) -> date | None:
            try:
                return parsing.parse_date(cells.get(field), self.date_order)
            except ValueError as exc:
                warn(field, f"{exc}; left blank")
                return None

        def as_int(field: str) -> int | None:
            try:
                value = parsing.parse_int(cells.get(field))
            except ValueError as exc:
                warn(field, f"{exc}; left blank")
                return None
            if value is not None and value < 0:
                warn(field, f"negative value {value}; left blank")
                return None
            return value

        def as_term() -> int | None:
            value = cells.get("term_months")
            try:
                return parsing.parse_int(value)
            except ValueError:
                months = parsing.parse_lending_terms(value).term_months
                if months is None:
                    warn("term_months", f"'{parsing.clean_text(value)}' is not a term in months; left blank")
                return months

        def as_money(field: str) -> tuple[Decimal | None, str | None]:
            try:
                return parsing.parse_money(cells.get(field))
            except ValueError as exc:
                warn(field, f"{exc}; left blank")
                return None, None

        cells = self.adjust(dict(cells))

        try:
            isbn = to_isbn13(cells.get("isbn"))
        except ISBNError as exc:
            issues.append(ImportIssue(Severity.ERROR, f"{exc}; row skipped", row_number, column_name("isbn")))
            return None
        title = parsing.clean_text(cells.get("title"))
        if not title:
            issues.append(
                ImportIssue(Severity.ERROR, "title is missing; row skipped", row_number, column_name("title"))
            )
            return None
        subtitle = parsing.clean_text(cells.get("subtitle"))
        if subtitle and subtitle.lower() not in title.lower():
            title = f"{title}: {subtitle}"

        terms = parsing.parse_lending_terms(cells.get("lending_model"))
        if cells.get("lending_model") not in (None, "") and terms.model is None:
            warn("lending_model", f"unrecognized lending terms '{parsing.clean_text(cells.get('lending_model'))}'")

        purchased_on = as_date("purchased_on")
        expires_on = as_date("expires_on")
        term_months = as_term() or terms.term_months
        allowed = as_int("checkouts_allowed")
        if allowed is None:
            allowed = terms.checkouts_allowed
        used = as_int("checkouts_used")
        remaining = as_int("checkouts_remaining")
        if used is None and allowed is not None and remaining is not None:
            used = max(allowed - remaining, 0)
        if (
            allowed is None
            and used is not None
            and remaining is not None
            and (terms.model is None or terms.model.ends_by_checkouts)
        ):
            allowed = used + remaining

        model = terms.model or parsing.infer_model(
            term_months=term_months, checkouts_allowed=allowed, expires_on=expires_on
        )
        if not model.ends_by_checkouts:
            allowed = None
        if not model.ends_by_time:
            term_months = None
            expires_on = None
        if model.ends_by_time:
            if expires_on is None and purchased_on and term_months:
                expires_on = add_months(purchased_on, term_months)
            if term_months is None and purchased_on and expires_on:
                term_months = months_between(purchased_on, expires_on) or None
            if expires_on is None:
                warn("expires_on", "time-metered license has no expiration date or term")
        if model.ends_by_checkouts and allowed is None:
            warn("checkouts_allowed", "checkout-metered license has no checkout limit")
        if used is not None and allowed is not None and used > allowed:
            warn("checkouts_used", f"{used} checkouts used is more than the {allowed} allowed")

        price, price_currency = as_money("price")
        ppu_price, ppu_currency = as_money("ppu_price")
        currency_cell = parsing.clean_text(cells.get("currency")).upper()
        currency = (currency_cell[:3] if currency_cell else None) or price_currency or ppu_currency or self.currency

        copies = as_int("copies")
        if copies == 0:
            warn("copies", "0 copies; counted as 1")
        holds = as_int("holds") or 0

        vendor_title_id = parsing.clean_text(cells.get("vendor_title_id"))
        license_id = parsing.clean_text(cells.get("license_id"))
        if not license_id:
            # No license id in the export: derive a stable key from what identifies a purchase.
            base = f"{vendor_title_id or isbn}:{purchased_on.isoformat() if purchased_on else 'undated'}"
            seen_keys[base] += 1
            license_id = f"{base}:{seen_keys[base]}"

        return LicenseRecord(
            vendor=self.row_vendor(cells),
            license_id=license_id,
            isbn=isbn,
            title=title,
            author=parsing.clean_text(cells.get("author")),
            publisher=parsing.clean_text(cells.get("publisher")),
            media_format=parsing.parse_format(cells.get("format")),
            model=model,
            purchased_on=purchased_on,
            expires_on=expires_on,
            term_months=term_months,
            checkouts_allowed=allowed,
            checkouts_used=used,
            copies=copies or 1,
            price=price,
            currency=currency,
            ppu_price=ppu_price,
            holds=holds,
            vendor_title_id=vendor_title_id,
            expired=parsing.parse_bool_status(cells.get("status")),
            source_row=row_number,
        )

    def row_vendor(self, cells: Mapping[str, Any]) -> str:
        """The vendor slug for a row; fixed per importer except for the generic template."""
        return self.vendor

    def adjust(self, cells: dict[str, Any]) -> dict[str, Any]:
        """Hook for vendor quirks: receives raw cells keyed by field, returns them changed."""
        return cells

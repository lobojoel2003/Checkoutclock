"""The normalized license record every importer produces."""

from __future__ import annotations

import calendar
import enum
from dataclasses import asdict, dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any


class LicenseModel(enum.StrEnum):
    """How a license ends."""

    PERPETUAL = "perpetual"
    METERED_TIME = "metered_time"
    METERED_CHECKOUTS = "metered_checkouts"
    METERED_TIME_AND_CHECKOUTS = "metered_time_checkouts"
    PAY_PER_USE = "pay_per_use"

    @property
    def label(self) -> str:
        return _MODEL_LABELS[self]

    @property
    def ends_by_time(self) -> bool:
        return self in (LicenseModel.METERED_TIME, LicenseModel.METERED_TIME_AND_CHECKOUTS)

    @property
    def ends_by_checkouts(self) -> bool:
        return self in (
            LicenseModel.METERED_CHECKOUTS,
            LicenseModel.METERED_TIME_AND_CHECKOUTS,
        )

    @property
    def is_metered(self) -> bool:
        return self.ends_by_time or self.ends_by_checkouts


_MODEL_LABELS = {
    LicenseModel.PERPETUAL: "Perpetual",
    LicenseModel.METERED_TIME: "Metered by time",
    LicenseModel.METERED_CHECKOUTS: "Metered by checkouts",
    LicenseModel.METERED_TIME_AND_CHECKOUTS: "Metered by time and checkouts",
    LicenseModel.PAY_PER_USE: "Pay per use",
}


class MediaFormat(enum.StrEnum):
    EBOOK = "ebook"
    AUDIOBOOK = "audiobook"
    OTHER = "other"

    @property
    def label(self) -> str:
        return {"ebook": "eBook", "audiobook": "Audiobook", "other": "Other"}[self.value]


class Severity(enum.StrEnum):
    ERROR = "error"
    WARNING = "warning"


@dataclass(frozen=True, slots=True)
class ImportIssue:
    """A problem found while reading one row (or the whole file when ``row`` is None).

    ``row`` is the spreadsheet row number as a person would see it in Excel,
    header row included, so staff can jump straight to it.
    """

    severity: Severity
    message: str
    row: int | None = None
    column: str | None = None

    def __str__(self) -> str:
        where = f"row {self.row}" if self.row is not None else "file"
        col = f", column '{self.column}'" if self.column else ""
        return f"{self.severity.value}: {where}{col}: {self.message}"


def add_months(start: date, months: int) -> date:
    """Add calendar months, clamping to the end of shorter months (Jan 31 + 1 = Feb 28)."""
    month_index = start.month - 1 + months
    year = start.year + month_index // 12
    month = month_index % 12 + 1
    day = min(start.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def months_between(start: date, end: date) -> int:
    """Whole calendar months from ``start`` to ``end``, rounded to the nearest month."""
    months = (end.year - start.year) * 12 + (end.month - start.month)
    if end.day - start.day >= 15:
        months += 1
    elif start.day - end.day >= 15:
        months -= 1
    return max(months, 0)


@dataclass(frozen=True, slots=True)
class LicenseRecord:
    """One license (one purchase of one or more concurrent copies) of one title."""

    vendor: str
    license_id: str
    isbn: str
    title: str
    author: str = ""
    publisher: str = ""
    media_format: MediaFormat = MediaFormat.EBOOK
    model: LicenseModel = LicenseModel.PERPETUAL
    purchased_on: date | None = None
    expires_on: date | None = None
    term_months: int | None = None
    checkouts_allowed: int | None = None
    #: None when the report carries no circulation for this license.
    checkouts_used: int | None = None
    copies: int = 1
    price: Decimal | None = None
    currency: str = "USD"
    ppu_price: Decimal | None = None
    holds: int = 0
    vendor_title_id: str = ""
    expired: bool | None = None
    source_row: int | None = field(default=None, compare=False)

    @property
    def checkouts_remaining(self) -> int | None:
        if self.checkouts_allowed is None:
            return None
        return max(self.checkouts_allowed - (self.checkouts_used or 0), 0)

    @property
    def time_expires_on(self) -> date | None:
        """The date the license ends by time, from the report or from purchase date + term."""
        if not self.model.ends_by_time:
            return None
        if self.expires_on is not None:
            return self.expires_on
        if self.purchased_on is not None and self.term_months:
            return add_months(self.purchased_on, self.term_months)
        return None

    def is_expired(self, as_of: date) -> bool:
        """Whether the license no longer lends on ``as_of``."""
        if self.expired is not None:
            return self.expired
        if self.model is LicenseModel.PAY_PER_USE or self.model is LicenseModel.PERPETUAL:
            return False
        ends = self.time_expires_on
        if ends is not None and ends <= as_of:
            return True
        remaining = self.checkouts_remaining
        return bool(self.model.ends_by_checkouts and remaining is not None and remaining <= 0)

    def to_dict(self) -> dict[str, Any]:
        """A JSON-friendly dict (dates as ISO strings, money as strings)."""
        data = asdict(self)
        for key, value in data.items():
            if isinstance(value, date):
                data[key] = value.isoformat()
            elif isinstance(value, Decimal):
                data[key] = str(value)
            elif isinstance(value, enum.Enum):
                data[key] = value.value
        data["checkouts_remaining"] = self.checkouts_remaining
        return data


@dataclass(slots=True)
class ImportResult:
    """Everything one parse produced: records, issues and how columns were matched."""

    importer: str
    vendor: str
    records: list[LicenseRecord] = field(default_factory=list)
    issues: list[ImportIssue] = field(default_factory=list)
    rows_read: int = 0
    header_row: int | None = None
    columns: dict[str, str] = field(default_factory=dict)

    @property
    def errors(self) -> list[ImportIssue]:
        return [i for i in self.issues if i.severity is Severity.ERROR]

    @property
    def warnings(self) -> list[ImportIssue]:
        return [i for i in self.issues if i.severity is Severity.WARNING]

    @property
    def ok(self) -> bool:
        """True when at least one record was read and no row was rejected."""
        return bool(self.records) and not self.errors

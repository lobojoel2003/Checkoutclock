"""Cell-level parsing shared by every importer: headers, dates, numbers, money, terms."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Literal

from checkoutclock_importers.records import LicenseModel, MediaFormat

DateOrder = Literal["MDY", "DMY", "YMD"]

_EMPTY = {"", "-", "--", "—", "n/a", "na", "none", "null", "never", "nan", "#n/a"}
_UNLIMITED = {"unlimited", "∞", "no limit", "n/l", "perpetual"}

_MONTHS = {
    name: index
    for index, names in enumerate(
        [
            ("jan", "january"),
            ("feb", "february"),
            ("mar", "march"),
            ("apr", "april"),
            ("may",),
            ("jun", "june"),
            ("jul", "july"),
            ("aug", "august"),
            ("sep", "sept", "september"),
            ("oct", "october"),
            ("nov", "november"),
            ("dec", "december"),
        ],
        start=1,
    )
    for name in names
}


def normalize_header(value: object) -> str:
    """Lower-case a header and collapse punctuation: ``"Purchase Date (UTC)"`` -> ``"purchase date utc"``."""
    text = str(value or "").replace("\ufeff", "").strip().lower()
    text = text.replace("&", " and ").replace("#", " number ")
    text = re.sub(r"[^0-9a-z]+", " ", text)
    return text.strip()


def is_empty(value: object) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip().lower() in _EMPTY
    return False


def clean_text(value: object) -> str:
    if is_empty(value):
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def parse_date(value: object, order: DateOrder = "MDY") -> date | None:
    """Parse the date spellings vendor reports use. Returns None for empty cells.

    ``order`` settles ambiguous numeric dates such as ``03/04/2026``.
    """
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if is_empty(value):
        return None
    text = str(value).strip()
    # ISO 8601, with or without a time part.
    match = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})(?:[T ].*)?$", text)
    if match:
        return _make_date(int(match[1]), int(match[2]), int(match[3]), text)
    match = re.match(r"^(\d{4})(\d{2})(\d{2})$", text)
    if match:
        return _make_date(int(match[1]), int(match[2]), int(match[3]), text)
    # Numeric with separators: 03/04/2026, 3-4-26, 2026/03/04
    match = re.match(r"^(\d{1,4})[/.\-](\d{1,2})[/.\-](\d{1,4})(?:\s.*)?$", text)
    if match:
        a, b, c = int(match[1]), int(match[2]), int(match[3])
        if len(match[1]) == 4:
            return _make_date(a, b, c, text)
        year = c + 2000 if c < 100 else c
        if order == "DMY":
            return _make_date(year, b, a, text)
        if order == "MDY" and a > 12 >= b:
            # Unambiguous day-first date in an MDY file.
            return _make_date(year, b, a, text)
        return _make_date(year, a, b, text)
    # Month names: "Mar 4, 2026", "4 March 2026", "04-Mar-2026"
    words = re.findall(r"[A-Za-z]+|\d+", text)
    month = next((_MONTHS[w.lower()] for w in words if w.lower() in _MONTHS), None)
    numbers = [int(w) for w in words if w.isdigit()]
    if month and len(numbers) == 2:
        day, year = (numbers[0], numbers[1]) if numbers[1] > 31 else (numbers[1], numbers[0])
        if year < 100:
            year += 2000
        return _make_date(year, month, day, text)
    raise ValueError(f"'{text}' is not a date")


def _make_date(year: int, month: int, day: int, text: str) -> date:
    try:
        return date(year, month, day)
    except ValueError:
        raise ValueError(f"'{text}' is not a valid date") from None


def parse_int(value: object) -> int | None:
    """Parse counts such as ``"1,204"`` or ``12.0``. ``"unlimited"`` and empty cells give None."""
    if is_empty(value):
        return None
    if isinstance(value, bool):
        raise ValueError(f"'{value}' is not a number")
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if not value.is_integer():
            raise ValueError(f"'{value}' is not a whole number")
        return int(value)
    text = str(value).strip().lower()
    if text in _UNLIMITED:
        return None
    text = text.replace(",", "").replace(" ", "")
    try:
        number = Decimal(text)
    except InvalidOperation:
        raise ValueError(f"'{value}' is not a number") from None
    if number != number.to_integral_value():
        raise ValueError(f"'{value}' is not a whole number")
    return int(number)


_CURRENCY_SYMBOLS = [
    ("CA$", "CAD"),
    ("C$", "CAD"),
    ("CAD", "CAD"),
    ("US$", "USD"),
    ("USD", "USD"),
    ("AU$", "AUD"),
    ("A$", "AUD"),
    ("AUD", "AUD"),
    ("NZ$", "NZD"),
    ("NZD", "NZD"),
    ("GBP", "GBP"),
    ("£", "GBP"),
    ("EUR", "EUR"),
    ("€", "EUR"),
]


def parse_money(value: object) -> tuple[Decimal | None, str | None]:
    """Parse a price. Returns ``(amount, currency_code_or_None)``.

    Handles ``$54.99``, ``CA$ 1,054.99``, ``54,99 €``, ``(5.00)`` and plain numbers.
    """
    if is_empty(value):
        return None, None
    if isinstance(value, bool):
        raise ValueError(f"'{value}' is not a price")
    if isinstance(value, int | float | Decimal):
        return Decimal(str(value)).quantize(Decimal("0.01")), None
    text = str(value).strip()
    currency = None
    upper = text.upper()
    for symbol, code in _CURRENCY_SYMBOLS:
        if symbol in upper:
            currency = code
            upper = upper.replace(symbol, "")
            break
    negative = upper.strip().startswith("(") and upper.strip().endswith(")")
    digits = re.sub(r"[^0-9,.\-]", "", upper)
    if not digits or not re.search(r"\d", digits):
        raise ValueError(f"'{text}' is not a price")
    if "," in digits and "." in digits:
        # Whichever separator comes last is the decimal point.
        if digits.rfind(",") > digits.rfind("."):
            digits = digits.replace(".", "").replace(",", ".")
        else:
            digits = digits.replace(",", "")
    elif "," in digits:
        head, _, tail = digits.rpartition(",")
        digits = f"{head.replace(',', '')}.{tail}" if len(tail) == 2 else digits.replace(",", "")
    try:
        amount = Decimal(digits)
    except InvalidOperation:
        raise ValueError(f"'{text}' is not a price") from None
    if negative:
        amount = -abs(amount)
    return amount.quantize(Decimal("0.01")), currency


def parse_bool_status(value: object) -> bool | None:
    """Map a license status cell to ``expired`` (True), active (False) or unknown (None)."""
    text = normalize_header(value)
    if not text:
        return None
    if any(
        word in text
        for word in ("expired", "inactive", "ended", "exhausted", "retired", "deleted", "removed", "weeded")
    ):
        return True
    if any(word in text for word in ("active", "current", "available", "live", "owned", "circulating")):
        return False
    return None


def parse_format(value: object) -> MediaFormat:
    text = normalize_header(value)
    if not text:
        return MediaFormat.EBOOK
    if any(word in text for word in ("audio", "mp3", "listen")):
        return MediaFormat.AUDIOBOOK
    if any(word in text for word in ("ebook", "e book", "epub", "kindle", "pdf", "book", "read")):
        return MediaFormat.EBOOK
    return MediaFormat.OTHER


@dataclass(frozen=True, slots=True)
class LendingTerms:
    model: LicenseModel | None
    term_months: int | None = None
    checkouts_allowed: int | None = None


_PERIOD = re.compile(
    r"(\d+(?:\.\d+)?)\s*[- ]?\s*(years?|yrs?|months?|mos?\b|mo\.|days?)",
    re.IGNORECASE,
)
_CHECKOUTS = re.compile(
    r"(\d+)\s*[- ]?\s*(checkouts?|check-outs?|circs?|circulations?|loans?|lends?|uses?|borrows?)\b",
    re.IGNORECASE,
)


def parse_lending_terms(value: object) -> LendingTerms:
    """Read lending terms written as text.

    >>> terms = parse_lending_terms("Metered by time and checkouts (24 months or 36 checkouts)")
    >>> terms.model.value, terms.term_months, terms.checkouts_allowed
    ('metered_time_checkouts', 24, 36)
    >>> parse_lending_terms("One copy/one user").model
    <LicenseModel.PERPETUAL: 'perpetual'>
    """
    text = clean_text(value).lower()
    if not text:
        return LendingTerms(None)
    if re.search(
        r"cost[ -]per[ -](circ|checkout|use|loan)|pay[ -]per[ -](use|circ|checkout|loan)|\bcpc\b|\bppu\b", text
    ):
        return LendingTerms(LicenseModel.PAY_PER_USE)

    months: int | None = None
    period = _PERIOD.search(text)
    if period:
        amount = float(period[1])
        unit = period[2].lower()
        if unit.startswith(("y",)):
            months = round(amount * 12)
        elif unit.startswith("d"):
            months = max(round(amount / 30.4375), 1)
        else:
            months = round(amount)
    checkouts_match = _CHECKOUTS.search(text)
    checkouts = int(checkouts_match[1]) if checkouts_match else None

    if months and checkouts:
        return LendingTerms(LicenseModel.METERED_TIME_AND_CHECKOUTS, months, checkouts)
    if months:
        return LendingTerms(LicenseModel.METERED_TIME, months, None)
    if checkouts:
        return LendingTerms(LicenseModel.METERED_CHECKOUTS, None, checkouts)

    has_time_word = "time" in text or "expir" in text
    has_checkout_word = any(w in text for w in ("checkout", "circ", "loan", "lend"))
    if "metered" in text or "limited" in text:
        if has_time_word and has_checkout_word:
            return LendingTerms(LicenseModel.METERED_TIME_AND_CHECKOUTS)
        if has_checkout_word:
            return LendingTerms(LicenseModel.METERED_CHECKOUTS)
        if has_time_word:
            return LendingTerms(LicenseModel.METERED_TIME)
    if re.search(
        r"(?:\bone|\b1)[ -]?copy|\boc ?/ ?ou\b|perpetual|owned|purchase|simultaneous|unlimited|permanent",
        text,
    ):
        return LendingTerms(LicenseModel.PERPETUAL)
    return LendingTerms(None)


def infer_model(
    *,
    term_months: int | None,
    checkouts_allowed: int | None,
    expires_on: date | None,
) -> LicenseModel:
    """Pick a model from the numeric columns when no lending-terms text is given."""
    ends_by_time = bool(term_months) or expires_on is not None
    ends_by_checkouts = checkouts_allowed is not None
    if ends_by_time and ends_by_checkouts:
        return LicenseModel.METERED_TIME_AND_CHECKOUTS
    if ends_by_time:
        return LicenseModel.METERED_TIME
    if ends_by_checkouts:
        return LicenseModel.METERED_CHECKOUTS
    return LicenseModel.PERPETUAL

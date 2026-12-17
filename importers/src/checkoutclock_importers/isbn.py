"""ISBN cleaning: every title is keyed by a checked ISBN-13."""

from __future__ import annotations

import re

_STRIP = re.compile(r"[\s\-‐‑‒–—.]")
_SCIENTIFIC = re.compile(r"^\d(\.\d+)?e\+?\d+$", re.IGNORECASE)


class ISBNError(ValueError):
    """The value is not a usable ISBN."""


def isbn13_check_digit(first12: str) -> str:
    total = sum(int(d) * (1 if i % 2 == 0 else 3) for i, d in enumerate(first12))
    return str((10 - total % 10) % 10)


def isbn10_check_digit(first9: str) -> str:
    total = sum(int(d) * (10 - i) for i, d in enumerate(first9))
    check = (11 - total % 11) % 11
    return "X" if check == 10 else str(check)


def is_valid_isbn13(value: str) -> bool:
    return (
        len(value) == 13
        and value.isdigit()
        and value[:3] in ("978", "979")
        and isbn13_check_digit(value[:12]) == value[12]
    )


def is_valid_isbn10(value: str) -> bool:
    return (
        len(value) == 10
        and value[:9].isdigit()
        and (value[9].isdigit() or value[9] == "X")
        and isbn10_check_digit(value[:9]) == value[9]
    )


def to_isbn13(value: object) -> str:
    """Return a checked ISBN-13 for an ISBN-10 or ISBN-13 in any common spelling.

    Accepts hyphens, spaces, an ``ISBN`` prefix, a trailing ``.0`` left by
    spreadsheets and lower-case ``x``. Raises :class:`ISBNError` otherwise.
    """
    if value is None:
        raise ISBNError("ISBN is missing")
    if isinstance(value, int):
        text = str(value)
    elif isinstance(value, float):
        if not value.is_integer():
            raise ISBNError(f"'{value}' is not an ISBN")
        text = str(int(value))
    else:
        text = str(value).strip()
    if not text:
        raise ISBNError("ISBN is missing")
    if _SCIENTIFIC.match(text):
        raise ISBNError(f"'{text}' was rounded by a spreadsheet; re-export with the ISBN column as text")
    text = re.sub(r"^isbn(?:-1[03])?:?", "", text, flags=re.IGNORECASE).strip()
    if text.endswith(".0"):
        text = text[:-2]
    text = _STRIP.sub("", text).upper()
    if len(text) == 13 and is_valid_isbn13(text):
        return text
    if len(text) == 10 and is_valid_isbn10(text):
        first12 = "978" + text[:9]
        return first12 + isbn13_check_digit(first12)
    if len(text) == 9 and text.isdigit():
        # Leading zero dropped by a spreadsheet.
        return to_isbn13("0" + text)
    raise ISBNError(f"'{value}' is not a valid ISBN-10 or ISBN-13")

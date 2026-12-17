"""Read CSV, TSV and XLSX exports into rows of cells."""

from __future__ import annotations

import csv
import io
import os
from pathlib import Path
from typing import IO, Any

Row = list[Any]
Source = str | os.PathLike[str] | bytes | IO[bytes] | IO[str]

_XLSX_MAGIC = b"PK\x03\x04"
_ENCODINGS = ("utf-8-sig", "utf-16", "cp1252", "latin-1")


class UnreadableFileError(ValueError):
    """The file is not a CSV/TSV/XLSX table this package can read."""


def read_bytes(source: Source) -> tuple[bytes, str | None]:
    """Return the raw bytes of ``source`` and its file name when known."""
    if isinstance(source, bytes):
        return source, None
    if isinstance(source, str | os.PathLike):
        path = Path(source)
        return path.read_bytes(), path.name
    name = getattr(source, "name", None)
    data = source.read()
    if isinstance(data, str):
        data = data.encode("utf-8")
    return data, os.path.basename(name) if isinstance(name, str) else None


def read_rows(data: bytes, filename: str | None = None) -> list[Row]:
    """Parse a table into a list of rows; cells keep their native types for XLSX."""
    if data.startswith(_XLSX_MAGIC) or (filename or "").lower().endswith((".xlsx", ".xlsm")):
        return _read_xlsx(data)
    return _read_delimited(_decode(data))


def _decode(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")
    for encoding in _ENCODINGS:
        if encoding == "utf-16":
            continue
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise UnreadableFileError("could not decode the file as text")  # pragma: no cover


def _sniff_delimiter(text: str) -> str:
    sample_lines = [line for line in text.splitlines()[:30] if line.strip()]
    if not sample_lines:
        return ","
    best, best_score = ",", -1.0
    for delimiter in (",", "\t", ";", "|"):
        counts = [line.count(delimiter) for line in sample_lines]
        widest = max(counts)
        if widest == 0:
            continue
        # Prefer the delimiter that splits most lines into the same, widest shape.
        score = sum(1 for c in counts if c == widest) * widest
        if score > best_score:
            best, best_score = delimiter, score
    return best


def _read_delimited(text: str) -> list[Row]:
    if "\x00" in text:
        raise UnreadableFileError("the file looks binary, not a CSV export")
    reader = csv.reader(io.StringIO(text), delimiter=_sniff_delimiter(text))
    return [list(row) for row in reader]


def _read_xlsx(data: bytes) -> list[Row]:
    try:
        from openpyxl import load_workbook  # type: ignore[import-untyped]
    except ImportError as exc:  # pragma: no cover - exercised only without the extra
        raise UnreadableFileError("reading .xlsx needs openpyxl: pip install 'checkoutclock-importers[xlsx]'") from exc
    try:
        workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:  # openpyxl raises many types for bad files
        raise UnreadableFileError(f"could not open the workbook: {exc}") from exc
    try:
        # Vendor workbooks sometimes lead with a cover sheet: use the first sheet with a table.
        first: list[Row] = []
        for index, sheet in enumerate(workbook.worksheets):
            rows = [list(row) for row in sheet.iter_rows(values_only=True)]
            if index == 0:
                first = rows
            if sum(1 for row in rows if any(cell not in (None, "") for cell in row)) >= 2:
                return rows
        return first
    finally:
        workbook.close()

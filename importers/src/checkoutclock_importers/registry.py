"""Find importers by name or by sniffing a file's header row."""

from __future__ import annotations

import logging
from importlib.metadata import entry_points

from checkoutclock_importers.base import Importer
from checkoutclock_importers.tabular import Source, read_bytes, read_rows
from checkoutclock_importers.vendors import BUILTIN_IMPORTERS

log = logging.getLogger(__name__)

ENTRY_POINT_GROUP = "checkoutclock.importers"
MIN_CONFIDENCE = 0.2


class DetectionError(LookupError):
    """No importer recognized the file."""


def available_importers() -> dict[str, type[Importer]]:
    """Built-in importers plus any registered by other packages via entry points."""
    found: dict[str, type[Importer]] = {cls.slug: cls for cls in BUILTIN_IMPORTERS}
    for entry in entry_points(group=ENTRY_POINT_GROUP):
        if entry.name in found:
            continue
        try:
            cls = entry.load()
        except Exception:  # a broken plugin must not break imports
            log.exception("could not load importer plugin %r", entry.name)
            continue
        if isinstance(cls, type) and issubclass(cls, Importer):
            found[entry.name] = cls
    return found


def get_importer(slug: str) -> type[Importer]:
    try:
        return available_importers()[slug]
    except KeyError:
        names = ", ".join(sorted(available_importers()))
        raise DetectionError(f"unknown importer '{slug}' (available: {names})") from None


def rank_importers(source: Source, filename: str | None = None) -> list[tuple[type[Importer], float]]:
    """Score every importer against the file's best header row, best first."""
    data, name = read_bytes(source)
    rows = read_rows(data, filename or name)
    ranked: list[tuple[type[Importer], float]] = []
    for cls in available_importers().values():
        importer = cls()
        header_index = importer.locate_header(rows)
        if header_index is None:
            continue
        ranked.append((cls, cls.score(rows[header_index])))
    # On a tie (no vendor signature found) the generic template is the honest guess.
    ranked.sort(key=lambda item: (item[1], item[0].slug == "generic"), reverse=True)
    return ranked


def choose_importer(ranked: list[tuple[type[Importer], float]]) -> type[Importer]:
    """Pick from :func:`rank_importers` output.

    A vendor wins when its signature columns are present. When none are, but
    ISBN and title columns were found, the generic template importer reads the
    file using the shared column aliases.
    """
    if not ranked:
        raise DetectionError(
            "no header row with ISBN and title columns was found; choose the vendor explicitly "
            "or use the Checkoutclock template (checkoutclock-import template)"
        )
    best, score = ranked[0]
    if score >= MIN_CONFIDENCE:
        return best
    for cls, _ in ranked:
        if cls.slug == "generic":
            return cls
    return best


def detect_importer(source: Source, filename: str | None = None) -> Importer:
    """Return an importer instance for the vendor whose report this looks like."""
    return choose_importer(rank_importers(source, filename))()

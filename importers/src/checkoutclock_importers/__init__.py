"""Turn e-book vendor license reports into one normalized license record.

Every vendor exports its license report differently. This package reads those
exports (CSV, TSV or XLSX), finds the header row, maps vendor columns onto one
schema and returns :class:`LicenseRecord` objects with clean ISBN-13s, dates,
prices and lending terms.

>>> from checkoutclock_importers import detect_importer
>>> importer = detect_importer("overdrive_metered_titles.csv")  # doctest: +SKIP
>>> result = importer.parse("overdrive_metered_titles.csv")     # doctest: +SKIP
"""

from checkoutclock_importers.base import Importer
from checkoutclock_importers.records import (
    ImportIssue,
    ImportResult,
    LicenseModel,
    LicenseRecord,
    MediaFormat,
    Severity,
)
from checkoutclock_importers.registry import (
    DetectionError,
    available_importers,
    detect_importer,
    get_importer,
)

__version__ = "0.1.1"

__all__ = [
    "DetectionError",
    "ImportIssue",
    "ImportResult",
    "Importer",
    "LicenseModel",
    "LicenseRecord",
    "MediaFormat",
    "Severity",
    "__version__",
    "available_importers",
    "detect_importer",
    "get_importer",
]

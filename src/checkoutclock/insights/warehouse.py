"""An in-memory DuckDB copy of the license data, rebuilt whenever the data changes.

The application database (SQLite or PostgreSQL) stays the system of record.
Reports run in DuckDB: each process keeps one in-memory database, loads the
raw tables through a temporary CSV (fast, and needs no extra dependencies),
and answers report queries from views defined in :mod:`checkoutclock.insights.sql`.
A cheap fingerprint of the source tables decides when to rebuild.
"""

from __future__ import annotations

import csv
import datetime as dt
import logging
import os
import tempfile
import threading
import time
from collections.abc import Iterable, Sequence
from contextlib import contextmanager
from decimal import Decimal
from typing import Any

import duckdb
from django.conf import settings
from django.db.models import Count, Max
from django.utils import timezone

from checkoutclock.catalog.models import ImportBatch, License, LicenseSnapshot, Title, Vendor
from checkoutclock.insights import sql
from checkoutclock.selection.models import Decision

log = logging.getLogger(__name__)


def _cell(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, dt.datetime):
        return value.date().isoformat()
    if isinstance(value, dt.date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return format(value, "f")
    return value


def _source_rows() -> dict[str, Iterable[Sequence[Any]]]:
    return {
        "vendors": Vendor.objects.values_list("id", "slug", "name", "offers_pay_per_use").iterator(),
        "titles": Title.objects.values_list("id", "isbn", "title", "author", "publisher", "media_format").iterator(),
        "licenses": License.objects.values_list(
            "id",
            "title_id",
            "vendor_id",
            "vendor_license_id",
            "vendor_title_id",
            "model",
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
            "reported_expired",
            "ended_on",
            "last_seen_on",
        ).iterator(chunk_size=5000),
        "snapshots": LicenseSnapshot.objects.values_list("license_id", "as_of", "checkouts_used").iterator(
            chunk_size=10000
        ),
        "decisions": Decision.objects.values_list(
            "title_id", "action", "vendor_id", "quantity", "unit_price", "note", "decided_at", "decided_by__username"
        ).iterator(),
    }


def fingerprint() -> str:
    """Changes whenever anything a report reads changes."""
    return (
        ImportBatch.objects.aggregate(n=Count("id"), last=Max("id")).values(),
        License.objects.aggregate(n=Count("id"), last=Max("updated_at")).values(),
        Title.objects.aggregate(n=Count("id"), last=Max("updated_at")).values(),
        Vendor.objects.aggregate(n=Count("id"), last=Max("id")).values(),
        Decision.objects.aggregate(n=Count("id"), last=Max("decided_at")).values(),
        LicenseSnapshot.objects.aggregate(n=Count("id")).values(),
    ).__repr__()  # dict_values are not hashable; their repr is


def policy() -> dict[str, Any]:
    conf = settings.CHECKOUTCLOCK
    return {
        "review_days": conf["REVIEW_WINDOW_DAYS"],
        "horizon_months": conf["FORECAST_MONTHS"],
        "rate_window_days": conf["RATE_WINDOW_DAYS"],
        "min_annual": conf["MIN_ANNUAL_CHECKOUTS"],
        "loan_days": conf["LOAN_DAYS"],
        "utilization": conf["TARGET_UTILIZATION"],
        "holds_per_copy": conf["HOLDS_PER_COPY"],
        "underused_share": conf["UNDERUSED_SHARE"],
    }


def build(as_of: dt.date) -> duckdb.DuckDBPyConnection:
    """Create a fresh in-memory database for ``as_of`` with all tables and views."""
    started = time.perf_counter()
    con = duckdb.connect(":memory:")
    con.execute(sql.SCHEMA)
    with tempfile.TemporaryDirectory(prefix="checkoutclock-") as tmp:
        for table, rows in _source_rows().items():
            path = os.path.join(tmp, f"{table}.csv")
            with open(path, "w", newline="", encoding="utf-8") as handle:
                writer = csv.writer(handle)
                for row in rows:
                    writer.writerow([_cell(v) for v in row])
            columns = sql.COLUMNS[table]
            con.execute(
                f"INSERT INTO {table} ({', '.join(columns)}) "
                f"SELECT * FROM read_csv(?, header = false, auto_detect = false, "
                f"columns = {_duck_columns(con, table)}, nullstr = '', quote = '\"', escape = '\"')",
                [path],
            )
    con.execute(sql.PARAMS, {"as_of": as_of, **policy()})
    for macro in sql.MACROS:
        con.execute(macro)
    for view in sql.VIEWS:
        con.execute(view)
    log.debug("warehouse built in %.0f ms", (time.perf_counter() - started) * 1000)
    return con


def _duck_columns(con: duckdb.DuckDBPyConnection, table: str) -> str:
    """Render the table's column types as a DuckDB struct literal for read_csv."""
    rows = con.execute(
        "SELECT column_name, data_type FROM information_schema.columns WHERE table_name = ? ORDER BY ordinal_position",
        [table],
    ).fetchall()
    return "{" + ", ".join(f"'{name}': '{kind}'" for name, kind in rows) + "}"


class Warehouse:
    """Process-wide holder of the DuckDB connection."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._con: duckdb.DuckDBPyConnection | None = None
        self._key: tuple[Any, ...] | None = None

    def cursor(self, as_of: dt.date | None = None) -> duckdb.DuckDBPyConnection:
        as_of = as_of or timezone.localdate()
        key = (as_of, fingerprint(), tuple(sorted(policy().items())))
        with self._lock:
            if self._con is None or key != self._key:
                if self._con is not None:
                    self._con.close()
                self._con = build(as_of)
                self._key = key
            return self._con.cursor()

    def reset(self) -> None:
        with self._lock:
            if self._con is not None:
                self._con.close()
            self._con, self._key = None, None


warehouse = Warehouse()


@contextmanager
def report_cursor(as_of: dt.date | None = None):  # type: ignore[no-untyped-def]
    cur = warehouse.cursor(as_of)
    try:
        yield cur
    finally:
        cur.close()


def fetch_dicts(cur: duckdb.DuckDBPyConnection, query: str, params: Any = None) -> list[dict[str, Any]]:
    result = cur.execute(query, params) if params is not None else cur.execute(query)
    names = [d[0] for d in result.description]
    return [dict(zip(names, row, strict=True)) for row in result.fetchall()]


def fetch_one(cur: duckdb.DuckDBPyConnection, query: str, params: Any = None) -> dict[str, Any]:
    rows = fetch_dicts(cur, query, params)
    return rows[0] if rows else {}

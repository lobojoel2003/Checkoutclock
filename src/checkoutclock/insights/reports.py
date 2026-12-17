"""Report queries against the DuckDB warehouse, shaped for templates and exports."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

import duckdb

from checkoutclock.insights.warehouse import fetch_dicts, fetch_one

REASONS = {
    "holds": "Holds are waiting and no other copy covers them.",
    "circulates": "Still circulating enough to justify a new license.",
    "ppu_cheaper": "Pay-per-use costs less than a new license at the current demand.",
    "low_demand_ppu": "Circulates too little for a new license; pay-per-use keeps it available.",
    "covered": "Other copies can serve the current demand.",
    "no_demand": "No checkouts in the measured period.",
    "low_demand": "Circulates too little to justify a new license.",
    "unknown": "The vendor report has no circulation for this title; review by hand.",
}

ACTION_LABELS = {
    "renew": "Renew",
    "ppu": "Switch to pay-per-use",
    "let_go": "Let go",
    "review": "Needs review",
}


def _num(value: Any) -> float:
    if value is None:
        return 0.0
    return float(value)


# --------------------------------------------------------------------- summary
def summary(cur: duckdb.DuckDBPyConnection) -> dict[str, Any]:
    stats = fetch_one(
        cur,
        """
        SELECT count(*) FILTER (is_active AND model <> 'pay_per_use') AS active_licenses,
               count(DISTINCT title_id) FILTER (is_active) AS active_titles,
               count(*) FILTER (is_active AND is_metered) AS metered_licenses,
               count(*) FILTER (is_active AND projected_end <= as_of + 30) AS ending_30,
               count(*) FILTER (is_active AND projected_end <= as_of + 90) AS ending_90,
               coalesce(sum(price * copies) FILTER (is_active AND projected_end <= as_of + 90), 0) AS ending_90_value,
               count(DISTINCT vendor_id) AS vendors,
               max(last_seen_on) AS data_as_of
        FROM license_projection
        """,
    )
    budget = fetch_one(
        cur,
        """
        SELECT coalesce(sum(amount) FILTER (kind = 'renew'), 0) AS renew,
               coalesce(sum(amount) FILTER (kind = 'ppu'), 0) AS ppu,
               coalesce(sum(amount) FILTER (kind = 'review'), 0) AS review,
               coalesce(sum(amount) FILTER (kind IN ('let_go', 'lapse_ppu')), 0) AS avoided
        FROM forecast_events
        """,
    )
    waste = fetch_one(
        cur,
        """
        SELECT count(*) FILTER (ended_unused) AS unused_count,
               coalesce(sum(spend) FILTER (ended_unused), 0) AS unused_spend,
               count(*) FILTER (ended_underused) AS underused_count,
               coalesce(sum(spend) FILTER (ended_underused), 0) AS underused_spend
        FROM license_value
        """,
    )
    queue = fetch_one(
        cur,
        """
        SELECT count(*) FILTER (in_queue) AS in_queue,
               count(*) FILTER (in_queue AND NOT is_decided) AS undecided
        FROM title_plan
        """,
    )
    return {
        **stats,
        "budget": {**budget, "total": _num(budget["renew"]) + _num(budget["ppu"]) + _num(budget["review"])},
        "waste": waste,
        "queue": queue,
    }


# -------------------------------------------------------------------- forecast
@dataclass
class ForecastMonth:
    month: dt.date
    renew: float = 0.0
    ppu: float = 0.0
    review: float = 0.0
    avoided: float = 0.0
    renew_count: int = 0
    lapse_count: int = 0

    @property
    def total(self) -> float:
        return self.renew + self.ppu + self.review


@dataclass
class Forecast:
    months: list[ForecastMonth] = field(default_factory=list)
    by_vendor: list[dict[str, Any]] = field(default_factory=list)

    @property
    def total(self) -> float:
        return sum(m.total for m in self.months)

    def sum(self, attr: str) -> float:
        return sum(getattr(m, attr) for m in self.months)


def forecast(cur: duckdb.DuckDBPyConnection) -> Forecast:
    months = fetch_dicts(
        cur,
        """
        WITH months AS (
            SELECT CAST(date_trunc('month', p.as_of) + to_months(m.range) AS DATE) AS month_start
            FROM params p, range(0, (SELECT horizon_months FROM params)) m
        )
        SELECT m.month_start,
               coalesce(sum(e.amount) FILTER (e.kind = 'renew'), 0) AS renew,
               coalesce(sum(e.amount) FILTER (e.kind = 'ppu'), 0) AS ppu,
               coalesce(sum(e.amount) FILTER (e.kind = 'review'), 0) AS review,
               coalesce(sum(e.amount) FILTER (e.kind IN ('let_go', 'lapse_ppu')), 0) AS avoided,
               count(e.title_id) FILTER (e.kind = 'renew') AS renew_count,
               count(e.title_id) FILTER (e.kind IN ('let_go', 'lapse_ppu')) AS lapse_count
        FROM months m
        LEFT JOIN forecast_events e ON e.month_start = m.month_start
        GROUP BY m.month_start
        ORDER BY m.month_start
        """,
    )
    by_vendor = fetch_dicts(
        cur,
        """
        SELECT e.vendor_name AS vendor,
               coalesce(sum(e.amount) FILTER (e.kind = 'renew'), 0) AS renew,
               coalesce(sum(e.amount) FILTER (e.kind = 'ppu'), 0) AS ppu,
               coalesce(sum(e.amount) FILTER (e.kind = 'review'), 0) AS review,
               coalesce(sum(e.amount) FILTER (e.kind IN ('let_go', 'lapse_ppu')), 0) AS avoided,
               count(*) FILTER (e.kind = 'renew') AS renewals
        FROM forecast_events e
        GROUP BY e.vendor_name
        ORDER BY renew + ppu + review DESC
        """,
    )
    return Forecast(
        months=[
            ForecastMonth(
                month=row["month_start"],
                renew=_num(row["renew"]),
                ppu=_num(row["ppu"]),
                review=_num(row["review"]),
                avoided=_num(row["avoided"]),
                renew_count=row["renew_count"],
                lapse_count=row["lapse_count"],
            )
            for row in months
        ],
        by_vendor=by_vendor,
    )


def forecast_lines(cur: duckdb.DuckDBPyConnection, month: dt.date | None = None) -> list[dict[str, Any]]:
    """Every forecast event (for one month, or all), with title details."""
    return fetch_dicts(
        cur,
        """
        SELECT e.month_start, e.due_on, e.kind, e.amount, e.cycle, e.binding, e.vendor_name,
               t.id AS title_id, t.title, coalesce(t.author, '') AS author, t.isbn, tp.holds,
               round(tp.demand, 1) AS demand
        FROM forecast_events e
        JOIN titles t ON t.id = e.title_id
        JOIN title_plan tp ON tp.title_id = e.title_id
        WHERE $month IS NULL OR e.month_start = $month
        ORDER BY e.due_on, t.title
        """,
        {"month": month},
    )


# -------------------------------------------------------------------- licenses
LICENSE_SORTS = {
    "ends": "projected_end NULLS LAST, title",
    "title": "title, projected_end",
    "vendor": "vendor_name, projected_end NULLS LAST",
    "value": "spend DESC NULLS LAST",
    "cpc": "cost_per_checkout DESC NULLS LAST",
}


@dataclass
class LicenseFilters:
    q: str = ""
    vendor: str = ""
    model: str = ""
    status: str = "active"
    within: int | None = None
    sort: str = "ends"


def licenses(
    cur: duckdb.DuckDBPyConnection, filters: LicenseFilters, limit: int, offset: int
) -> tuple[list[dict[str, Any]], int]:
    where = ["TRUE"]
    params: dict[str, Any] = {}
    if filters.q:
        where.append("(title ILIKE $q OR author ILIKE $q OR isbn LIKE $q_isbn OR vendor_title_id ILIKE $q)")
        params["q"] = f"%{filters.q}%"
        params["q_isbn"] = f"%{filters.q.replace('-', '').replace(' ', '')}%"
    if filters.vendor:
        where.append("vendor_slug = $vendor")
        params["vendor"] = filters.vendor
    if filters.model:
        where.append("model = $model")
        params["model"] = filters.model
    if filters.status == "active":
        where.append("is_active")
    elif filters.status == "ended":
        where.append("NOT is_active")
    if filters.within:
        where.append("is_active AND projected_end <= as_of + $within")
        params["within"] = filters.within
    order = LICENSE_SORTS.get(filters.sort, LICENSE_SORTS["ends"])
    clause = " AND ".join(where)
    total = cur.execute(f"SELECT count(*) FROM license_value WHERE {clause}", params).fetchone()[0]  # type: ignore[index]
    rows = fetch_dicts(
        cur,
        f"""
        SELECT * FROM license_value
        WHERE {clause}
        ORDER BY {order}
        LIMIT {int(limit)} OFFSET {int(offset)}
        """,
        params,
    )
    return rows, int(total)


def vendor_options(cur: duckdb.DuckDBPyConnection) -> list[dict[str, Any]]:
    return fetch_dicts(cur, "SELECT slug, name FROM vendors ORDER BY name")


def ending_soon(cur: duckdb.DuckDBPyConnection, limit: int = 8) -> list[dict[str, Any]]:
    return fetch_dicts(
        cur,
        f"""
        SELECT lv.*, tp.action, tp.is_decided
        FROM license_value lv JOIN title_plan tp ON tp.title_id = lv.title_id
        WHERE lv.is_active AND lv.projected_end IS NOT NULL
        ORDER BY lv.projected_end, lv.title
        LIMIT {int(limit)}
        """,
    )


def by_vendor(cur: duckdb.DuckDBPyConnection) -> list[dict[str, Any]]:
    return fetch_dicts(
        cur,
        """
        SELECT vendor_name AS vendor, vendor_slug AS slug,
               count(*) FILTER (is_active) AS active,
               count(*) FILTER (is_active AND projected_end <= as_of + 90) AS ending_90,
               coalesce(sum(spend), 0) AS spend,
               coalesce(sum(checkouts_used), 0) AS checkouts,
               sum(spend) FILTER (checkouts_used IS NOT NULL) / nullif(sum(checkouts_used), 0) AS cpc,
               coalesce(sum(spend) FILTER (ended_unused), 0) AS unused_spend
        FROM license_value
        GROUP BY ALL
        ORDER BY active DESC
        """,
    )


# ----------------------------------------------------------------------- value
CPC_BUCKETS = [
    ("Under $1", 0, 1),
    ("$1–2", 1, 2),
    ("$2–5", 2, 5),
    ("$5–10", 5, 10),
    ("$10–20", 10, 20),
    ("$20 and up", 20, None),
]


def value(cur: duckdb.DuckDBPyConnection) -> dict[str, Any]:
    totals = fetch_one(
        cur,
        """
        SELECT count(*) FILTER (NOT is_active) AS ended,
               coalesce(sum(spend) FILTER (NOT is_active), 0) AS ended_spend,
               coalesce(sum(checkouts_used) FILTER (NOT is_active), 0) AS ended_checkouts,
               sum(spend) FILTER (NOT is_active AND checkouts_used IS NOT NULL)
                   / nullif(sum(checkouts_used) FILTER (NOT is_active), 0) AS ended_cpc,
               sum(spend) FILTER (checkouts_used IS NOT NULL) / nullif(sum(checkouts_used), 0) AS overall_cpc,
               median(cost_per_checkout) AS median_cpc,
               count(*) FILTER (ended_unused) AS unused_count,
               coalesce(sum(spend) FILTER (ended_unused), 0) AS unused_spend,
               count(*) FILTER (ended_underused) AS underused_count,
               coalesce(sum(spend) FILTER (ended_underused), 0) AS underused_spend,
               count(*) FILTER (idle_at_risk) AS idle_count,
               coalesce(sum(spend) FILTER (idle_at_risk), 0) AS idle_spend
        FROM license_value
        """,
    )
    bucket_rows = fetch_dicts(
        cur,
        """
        SELECT
            CASE
                WHEN cost_per_checkout < 1 THEN 0
                WHEN cost_per_checkout < 2 THEN 1
                WHEN cost_per_checkout < 5 THEN 2
                WHEN cost_per_checkout < 10 THEN 3
                WHEN cost_per_checkout < 20 THEN 4
                ELSE 5
            END AS bucket,
            count(*) AS licenses,
            coalesce(sum(spend), 0) AS spend
        FROM license_value
        WHERE NOT is_active AND cost_per_checkout IS NOT NULL
        GROUP BY ALL
        """,
    )
    counts = {row["bucket"]: row for row in bucket_rows}
    buckets = [
        {
            "label": label,
            "licenses": counts.get(i, {}).get("licenses", 0),
            "spend": _num(counts.get(i, {}).get("spend")),
        }
        for i, (label, _, _) in enumerate(CPC_BUCKETS)
    ]
    buckets.append(
        {"label": "Never checked out", "licenses": totals["unused_count"], "spend": _num(totals["unused_spend"])}
    )
    flagged = fetch_dicts(
        cur,
        """
        SELECT *,
               CASE WHEN ended_unused THEN 'unused' WHEN ended_underused THEN 'underused' ELSE 'idle' END AS flag
        FROM license_value
        WHERE ended_unused OR ended_underused OR idle_at_risk
        ORDER BY ended_unused DESC, ended_underused DESC, spend DESC NULLS LAST
        LIMIT 200
        """,
    )
    priciest = fetch_dicts(
        cur,
        """
        SELECT * FROM license_value
        WHERE NOT is_active AND cost_per_checkout IS NOT NULL
        ORDER BY cost_per_checkout DESC
        LIMIT 15
        """,
    )
    by_model = fetch_dicts(
        cur,
        """
        SELECT model, count(*) AS licenses, coalesce(sum(spend), 0) AS spend,
               coalesce(sum(checkouts_used), 0) AS checkouts,
               sum(spend) FILTER (checkouts_used IS NOT NULL) / nullif(sum(checkouts_used), 0) AS cpc
        FROM license_value
        GROUP BY model
        ORDER BY spend DESC
        """,
    )
    return {
        "totals": totals,
        "buckets": buckets,
        "flagged": flagged,
        "priciest": priciest,
        "by_model": by_model,
        "by_vendor": by_vendor(cur),
    }


# ----------------------------------------------------------------------- queue
@dataclass
class QueueFilters:
    action: str = ""
    state: str = "open"
    vendor: str = ""
    q: str = ""


def queue(cur: duckdb.DuckDBPyConnection, filters: QueueFilters) -> list[dict[str, Any]]:
    where = ["tp.in_queue"]
    params: dict[str, Any] = {}
    if filters.state == "open":
        where.append("NOT tp.is_decided")
    elif filters.state == "decided":
        where.append("tp.is_decided")
    if filters.action:
        where.append("tp.action = $action")
        params["action"] = filters.action
    if filters.vendor:
        where.append(
            "EXISTS (SELECT 1 FROM license_projection lp WHERE lp.title_id = tp.title_id AND lp.vendor_slug = $vendor)"
        )
        params["vendor"] = filters.vendor
    if filters.q:
        where.append("(tp.title ILIKE $q OR tp.author ILIKE $q OR tp.isbn LIKE $q)")
        params["q"] = f"%{filters.q}%"
    rows = fetch_dicts(
        cur,
        f"""
        SELECT tp.*, v.name AS renewal_vendor, v.slug AS renewal_vendor_slug, v.offers_ppu,
               dv.name AS decided_vendor
        FROM title_plan tp
        LEFT JOIN vendors v ON v.id = tp.renewal_vendor_id
        LEFT JOIN vendors dv ON dv.id = tp.decided_vendor_id
        WHERE {" AND ".join(where)}
        ORDER BY coalesce(tp.next_end, tp.last_ended), tp.title
        """,
        params,
    )
    for row in rows:
        row["reason_text"] = REASONS.get(row["reason"] or "", "")
        row["suggested_label"] = ACTION_LABELS.get(row["suggested_action"] or "review", "")
        row["action_label"] = ACTION_LABELS.get(row["action"] or "review", "")
    return rows


def queue_counts(cur: duckdb.DuckDBPyConnection) -> dict[str, int]:
    row = fetch_one(
        cur,
        """
        SELECT count(*) FILTER (in_queue) AS total,
               count(*) FILTER (in_queue AND NOT is_decided) AS open,
               count(*) FILTER (in_queue AND is_decided) AS decided,
               count(*) FILTER (in_queue AND action = 'renew') AS renew,
               count(*) FILTER (in_queue AND action = 'ppu') AS ppu,
               count(*) FILTER (in_queue AND action = 'let_go') AS let_go,
               count(*) FILTER (in_queue AND action = 'review') AS review
        FROM title_plan
        """,
    )
    return {k: int(v or 0) for k, v in row.items()}


# ----------------------------------------------------------------------- title
def title_detail(cur: duckdb.DuckDBPyConnection, title_id: int) -> dict[str, Any]:
    plan = fetch_one(cur, "SELECT * FROM title_plan WHERE title_id = ?", [title_id])
    if plan:
        plan["reason_text"] = REASONS.get(plan["reason"] or "", "")
        plan["suggested_label"] = ACTION_LABELS.get(plan["suggested_action"] or "review", "")
    lics = fetch_dicts(
        cur,
        """
        SELECT lv.*, lp.reason AS license_reason, lp.action AS license_action, lp.remaining_after
        FROM license_value lv
        LEFT JOIN license_plan lp ON lp.license_id = lv.id
        WHERE lv.title_id = ?
        ORDER BY lv.is_active DESC, lv.projected_end NULLS LAST, lv.purchased_on DESC
        """,
        [title_id],
    )
    history = fetch_dicts(
        cur,
        """
        SELECT s.as_of, sum(s.checkouts_used) AS checkouts
        FROM snapshots s JOIN licenses l ON l.id = s.license_id
        WHERE l.title_id = ? AND s.checkouts_used IS NOT NULL
        GROUP BY s.as_of ORDER BY s.as_of
        """,
        [title_id],
    )
    return {"plan": plan, "licenses": lics, "history": history}


# ------------------------------------------------------------------------ cart
def cart_lines(cur: duckdb.DuckDBPyConnection, action: str | None = None) -> list[dict[str, Any]]:
    rows = fetch_dicts(
        cur,
        """
        SELECT d.title_id, d.action, d.quantity, d.note, d.decided_on, d.decided_by,
               t.isbn, t.title, coalesce(t.author, '') AS author, t.media_format,
               coalesce(dv.name, rv.name, 'Unassigned') AS vendor,
               coalesce(dv.slug, rv.slug, '') AS vendor_slug,
               coalesce(d.unit_price, tp.renewal_price) AS unit_price,
               tp.renewal_model, tp.renewal_term_months, tp.renewal_checkouts, tp.ppu_price,
               tp.holds, round(tp.demand, 1) AS demand, tp.next_end, tp.suggested_action,
               (SELECT any_value(vendor_title_id) FROM licenses l
                 WHERE l.title_id = d.title_id AND l.vendor_id = coalesce(d.vendor_id, tp.renewal_vendor_id)
                   AND vendor_title_id IS NOT NULL) AS vendor_title_id,
               (SELECT max(purchased_on) FROM licenses l WHERE l.title_id = d.title_id) AS last_purchase
        FROM decisions d
        JOIN titles t ON t.id = d.title_id
        JOIN title_plan tp ON tp.title_id = d.title_id
        LEFT JOIN vendors dv ON dv.id = d.vendor_id
        LEFT JOIN vendors rv ON rv.id = tp.renewal_vendor_id
        WHERE $action IS NULL OR d.action = $action
        ORDER BY vendor, t.title
        """,
        {"action": action},
    )
    for row in rows:
        price = row["unit_price"]
        row["line_total"] = (price * row["quantity"]) if price is not None and row["action"] == "renew" else None
        # A renewal is fulfilled once a license bought on or after the decision shows up in a report.
        row["fulfilled"] = bool(
            row["action"] == "renew"
            and row["last_purchase"]
            and row["decided_on"]
            and row["last_purchase"] >= row["decided_on"]
        )
        row["action_label"] = ACTION_LABELS.get(row["action"], row["action"])
    return rows


def money(value: Any) -> Decimal:
    return Decimal(str(value or 0)).quantize(Decimal("0.01"))

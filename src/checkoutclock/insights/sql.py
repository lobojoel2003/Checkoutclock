"""The DuckDB SQL behind every report.

Raw tables (vendors, titles, licenses, snapshots, decisions) are loaded from the
application database; ``params`` holds the report date and policy. The views
below build on each other:

    license_rates       checkouts per day for each license (recent snapshots, else lifetime)
    license_projection  status, time/checkout end dates, projected end and what binds it
    title_metrics       per title: copies, holds, demand, what expires, renewal terms
    title_plan          the selection queue: suggested action and the action in force
    license_plan        the same policy per license, for licenses ending later in the horizon
    forecast_events     every renewal, pay-per-use month and lapse in the forecast horizon
    license_value       cost per checkout of every license, with unused/underused flags
"""

SCHEMA = """
CREATE TABLE vendors (
    id BIGINT, slug VARCHAR, name VARCHAR, offers_ppu BOOLEAN
);
CREATE TABLE titles (
    id BIGINT, isbn VARCHAR, title VARCHAR, author VARCHAR, publisher VARCHAR, media_format VARCHAR
);
CREATE TABLE licenses (
    id BIGINT, title_id BIGINT, vendor_id BIGINT, vendor_license_id VARCHAR, vendor_title_id VARCHAR,
    model VARCHAR, purchased_on DATE, expires_on DATE, term_months INTEGER, checkouts_allowed INTEGER,
    checkouts_used INTEGER, copies INTEGER, price DECIMAL(12, 2), currency VARCHAR, ppu_price DECIMAL(10, 2),
    holds INTEGER, reported_expired BOOLEAN, ended_on DATE, last_seen_on DATE
);
CREATE TABLE snapshots (
    license_id BIGINT, as_of DATE, checkouts_used INTEGER
);
CREATE TABLE decisions (
    title_id BIGINT, action VARCHAR, vendor_id BIGINT, quantity INTEGER, unit_price DECIMAL(12, 2),
    note VARCHAR, decided_on DATE, decided_by VARCHAR
);
"""

COLUMNS = {
    "vendors": ["id", "slug", "name", "offers_ppu"],
    "titles": ["id", "isbn", "title", "author", "publisher", "media_format"],
    "licenses": [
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
    ],
    "snapshots": ["license_id", "as_of", "checkouts_used"],
    "decisions": ["title_id", "action", "vendor_id", "quantity", "unit_price", "note", "decided_on", "decided_by"],
}

PARAMS = """
CREATE TABLE params AS SELECT
    CAST($as_of AS DATE) AS as_of,
    CAST($review_days AS INTEGER) AS review_days,
    CAST($horizon_months AS INTEGER) AS horizon_months,
    CAST($rate_window_days AS INTEGER) AS rate_window_days,
    CAST($min_annual AS DOUBLE) AS min_annual,
    CAST($loan_days AS INTEGER) AS loan_days,
    CAST($utilization AS DOUBLE) AS utilization,
    CAST($holds_per_copy AS INTEGER) AS holds_per_copy,
    CAST($underused_share AS DOUBLE) AS underused_share,
    CAST(date_trunc('month', CAST($as_of AS DATE)) + to_months(CAST($horizon_months AS INTEGER)) AS DATE)
        AS horizon_end
"""

#: The selection policy, shared by the per-title queue and the per-license forecast.
MACROS = [
    """
    CREATE MACRO plan_reason(holds, remaining, demand, demand_unknown, ppu_price, renew_cpc, p) AS
    CASE
        WHEN holds > 0 AND holds >= remaining * p.holds_per_copy THEN 'holds'
        WHEN demand_unknown THEN 'unknown'
        WHEN remaining > 0 AND demand <= remaining * (365.0 / p.loan_days) * p.utilization THEN 'covered'
        WHEN demand = 0 THEN 'no_demand'
        WHEN demand < p.min_annual AND ppu_price IS NOT NULL THEN 'low_demand_ppu'
        WHEN demand < p.min_annual THEN 'low_demand'
        WHEN ppu_price IS NOT NULL AND renew_cpc IS NOT NULL AND ppu_price < renew_cpc THEN 'ppu_cheaper'
        ELSE 'circulates'
    END
    """,
    """
    CREATE MACRO reason_action(reason) AS
    CASE reason
        WHEN 'holds' THEN 'renew'
        WHEN 'circulates' THEN 'renew'
        WHEN 'ppu_cheaper' THEN 'ppu'
        WHEN 'low_demand_ppu' THEN 'ppu'
        WHEN 'covered' THEN 'let_go'
        WHEN 'no_demand' THEN 'let_go'
        WHEN 'low_demand' THEN 'let_go'
        WHEN 'unknown' THEN 'review'
    END
    """,
    """
    CREATE MACRO renew_cpc(price, checkouts_allowed, term_months, demand) AS
    CASE WHEN price IS NOT NULL THEN
        price / greatest(1.0, least(
            coalesce(CAST(checkouts_allowed AS DOUBLE), 1e9),
            demand * coalesce(term_months, 24) / 12.0
        ))
    END
    """,
]

VIEWS = [
    # ------------------------------------------------------------------ rates
    """
    CREATE VIEW license_rates AS
    WITH windowed AS (
        SELECT s.license_id,
               min(s.as_of) AS first_on,
               max(s.as_of) AS last_on,
               arg_min(s.checkouts_used, s.as_of) AS first_used,
               arg_max(s.checkouts_used, s.as_of) AS last_used
        FROM snapshots s, params p
        WHERE s.checkouts_used IS NOT NULL
          AND s.as_of > p.as_of - p.rate_window_days
          AND s.as_of <= p.as_of
        GROUP BY s.license_id
    )
    SELECT l.id AS license_id,
           CASE
               WHEN date_diff('day', w.first_on, w.last_on) >= 28
                   THEN greatest(w.last_used - w.first_used, 0) / date_diff('day', w.first_on, w.last_on)
               WHEN l.checkouts_used IS NOT NULL AND l.purchased_on IS NOT NULL
                   THEN l.checkouts_used / greatest(date_diff('day', l.purchased_on, coalesce(l.ended_on, p.as_of)), 30)
           END AS rate_per_day,
           CASE
               WHEN date_diff('day', w.first_on, w.last_on) >= 28 THEN 'recent'
               WHEN l.checkouts_used IS NOT NULL AND l.purchased_on IS NOT NULL THEN 'lifetime'
               ELSE 'unknown'
           END AS rate_basis
    FROM licenses l
    CROSS JOIN params p
    LEFT JOIN windowed w ON w.license_id = l.id
    """,
    # ------------------------------------------------------------- projection
    """
    CREATE VIEW license_projection AS
    WITH base AS (
        SELECT l.*,
               v.name AS vendor_name,
               v.slug AS vendor_slug,
               v.offers_ppu,
               r.rate_per_day,
               r.rate_basis,
               CASE WHEN l.model IN ('metered_time', 'metered_time_checkouts') THEN l.expires_on END AS time_end,
               CASE WHEN l.model IN ('metered_checkouts', 'metered_time_checkouts') AND l.checkouts_allowed IS NOT NULL
                    THEN greatest(l.checkouts_allowed - coalesce(l.checkouts_used, 0), 0) END AS checkouts_left,
               p.as_of
        FROM licenses l
        JOIN vendors v ON v.id = l.vendor_id
        JOIN license_rates r ON r.license_id = l.id
        CROSS JOIN params p
    ),
    status AS (
        SELECT *,
               model IN ('metered_time', 'metered_checkouts', 'metered_time_checkouts') AS is_metered,
               CASE
                   WHEN model IN ('perpetual', 'pay_per_use') THEN TRUE
                   WHEN coalesce(reported_expired, FALSE) THEN FALSE
                   WHEN time_end IS NOT NULL AND time_end <= as_of THEN FALSE
                   WHEN checkouts_left IS NOT NULL AND checkouts_left <= 0 THEN FALSE
                   ELSE TRUE
               END AS is_active
        FROM base
    ),
    projected AS (
        SELECT *,
               CASE WHEN is_active AND checkouts_left IS NOT NULL AND rate_per_day > 0
                    THEN as_of + CAST(least(ceil(checkouts_left / rate_per_day), 3650) AS INTEGER) END AS checkout_end
        FROM status
    )
    SELECT *,
           CASE WHEN is_active AND is_metered THEN least(time_end, checkout_end) END AS projected_end,
           CASE
               WHEN NOT is_active OR NOT is_metered THEN NULL
               WHEN time_end IS NOT NULL AND (checkout_end IS NULL OR time_end <= checkout_end) THEN 'time'
               WHEN checkout_end IS NOT NULL THEN 'checkouts'
           END AS binding,
           CASE WHEN time_end IS NOT NULL AND purchased_on IS NOT NULL AND time_end > purchased_on
                THEN least(greatest(date_diff('day', as_of, time_end), 0) / date_diff('day', purchased_on, time_end), 1)
           END AS time_share_left,
           CASE WHEN checkouts_left IS NOT NULL AND checkouts_allowed > 0
                THEN checkouts_left / checkouts_allowed END AS checkouts_share_left,
           CASE WHEN is_active AND is_metered AND least(time_end, checkout_end) IS NOT NULL
                THEN date_diff('day', as_of, least(time_end, checkout_end)) END AS days_left,
           coalesce(ended_on, CASE WHEN NOT is_active THEN least(time_end, as_of) END) AS ended_at
    FROM projected
    """,
    # ---------------------------------------------------------- title metrics
    """
    CREATE VIEW title_metrics AS
    WITH vendor_holds AS (
        SELECT title_id, vendor_id, max(holds) AS holds
        FROM license_projection
        WHERE is_active OR ended_at > as_of - 90
        GROUP BY ALL
    ),
    holds AS (
        SELECT title_id, sum(holds) AS holds FROM vendor_holds GROUP BY title_id
    ),
    agg AS (
        SELECT lp.title_id,
               count(*) FILTER (lp.is_active AND lp.model <> 'pay_per_use') AS active_licenses,
               coalesce(sum(lp.copies) FILTER (lp.is_active AND lp.model <> 'pay_per_use'), 0) AS active_copies,
               coalesce(sum(lp.copies) FILTER (lp.is_active AND lp.model = 'perpetual'), 0) AS perpetual_copies,
               coalesce(sum(lp.copies) FILTER (lp.is_active AND lp.projected_end <= p.as_of + p.review_days), 0)
                   AS expiring_copies,
               count(*) FILTER (lp.is_active AND lp.projected_end <= p.as_of + p.review_days) AS expiring_licenses,
               min(lp.projected_end) FILTER (lp.is_active) AS next_end,
               max(lp.ended_at) FILTER (NOT lp.is_active) AS last_ended,
               max(lp.projected_end) FILTER (lp.is_active) AS last_end,
               coalesce(bool_or(lp.is_active AND lp.model = 'pay_per_use'), FALSE) AS has_ppu_license,
               365 * sum(lp.rate_per_day) FILTER (
                   lp.is_active OR lp.ended_at > p.as_of - p.rate_window_days
               ) AS annual_demand,
               coalesce(bool_and(lp.rate_basis = 'unknown') FILTER (
                   lp.is_active OR lp.ended_at > p.as_of - p.rate_window_days
               ), TRUE) AS demand_unknown,
               arg_max(lp.price, lp.purchased_on) FILTER (lp.model <> 'pay_per_use' AND lp.price IS NOT NULL)
                   AS renewal_price,
               arg_max(lp.vendor_id, coalesce(lp.purchased_on, DATE '1900-01-01'))
                   FILTER (lp.model NOT IN ('pay_per_use', 'perpetual')) AS renewal_vendor_id,
               arg_max(lp.model, coalesce(lp.purchased_on, DATE '1900-01-01'))
                   FILTER (lp.model NOT IN ('pay_per_use', 'perpetual')) AS renewal_model,
               arg_max(lp.term_months, coalesce(lp.purchased_on, DATE '1900-01-01'))
                   FILTER (lp.model NOT IN ('pay_per_use', 'perpetual')) AS renewal_term_months,
               arg_max(lp.checkouts_allowed, coalesce(lp.purchased_on, DATE '1900-01-01'))
                   FILTER (lp.model NOT IN ('pay_per_use', 'perpetual')) AS renewal_checkouts,
               min(coalesce(lp.ppu_price, CASE WHEN lp.offers_ppu THEN NULL END)) AS ppu_price,
               coalesce(sum(lp.checkouts_used), 0) AS lifetime_checkouts,
               coalesce(sum(lp.price * lp.copies) FILTER (lp.model <> 'pay_per_use'), 0) AS lifetime_spend,
               count(DISTINCT lp.vendor_id) AS vendor_count,
               string_agg(DISTINCT lp.vendor_name, ', ' ORDER BY lp.vendor_name) AS vendor_names
        FROM license_projection lp, params p
        GROUP BY lp.title_id
    )
    SELECT t.id AS title_id, t.isbn, t.title, coalesce(t.author, '') AS author, t.media_format,
           coalesce(h.holds, 0) AS holds,
           a.* EXCLUDE (title_id),
           coalesce(a.annual_demand, 0) AS demand,
           (a.active_copies = 0 AND NOT a.has_ppu_license AND a.last_ended > p.as_of - p.review_days)
               AS recently_lapsed
    FROM titles t
    CROSS JOIN params p
    JOIN agg a ON a.title_id = t.id
    LEFT JOIN holds h ON h.title_id = t.id
    """,
    # ---------------------------------------------------------------- the plan
    """
    CREATE VIEW title_plan AS
    WITH m AS (
        SELECT tm.*,
               tm.active_copies - tm.expiring_copies AS remaining_copies,
               renew_cpc(tm.renewal_price, tm.renewal_checkouts, tm.renewal_term_months, tm.demand)
                   AS renew_cost_per_checkout,
               (tm.expiring_copies > 0 OR tm.recently_lapsed) AS in_queue,
               p AS policy
        FROM title_metrics tm, params p
    ),
    reasoned AS (
        SELECT * EXCLUDE (policy),
               CASE WHEN in_queue THEN plan_reason(
                   holds, remaining_copies, demand, demand_unknown, ppu_price, renew_cost_per_checkout, policy
               ) END AS reason,
               policy.holds_per_copy AS holds_per_copy,
               (365.0 / policy.loan_days) * policy.utilization AS copy_capacity
        FROM m
    )
    SELECT r.*,
           reason_action(r.reason) AS suggested_action,
           -- Enough copies for the measured demand and the holds ratio, net of copies that stay.
           CASE WHEN r.in_queue THEN greatest(
               1,
               CAST(ceil(r.demand / r.copy_capacity) AS INTEGER) - r.remaining_copies,
               CAST(ceil(r.holds / r.holds_per_copy) AS INTEGER) - r.remaining_copies
           ) ELSE 0 END AS suggested_quantity,
           d.action AS decided_action,
           d.quantity AS decided_quantity,
           d.unit_price AS decided_unit_price,
           d.vendor_id AS decided_vendor_id,
           d.note AS decision_note,
           d.decided_on,
           d.decided_by,
           coalesce(d.action, reason_action(r.reason)) AS action,
           d.action IS NOT NULL AS is_decided
    FROM reasoned r
    LEFT JOIN decisions d ON d.title_id = r.title_id
    """,
    """
    CREATE VIEW license_plan AS
    WITH remaining AS (
        SELECT lp.id AS license_id,
               coalesce((
                   SELECT sum(o.copies) FROM license_projection o
                   WHERE o.title_id = lp.title_id AND o.id <> lp.id AND o.is_active AND o.model <> 'pay_per_use'
                     AND (o.projected_end IS NULL OR o.projected_end > lp.projected_end)
               ), 0) AS remaining_after
        FROM license_projection lp
        WHERE lp.is_active AND lp.is_metered
    )
    SELECT lp.id AS license_id, lp.title_id, r.remaining_after,
           plan_reason(
               tm.holds, r.remaining_after, tm.demand, tm.demand_unknown, tm.ppu_price,
               renew_cpc(lp.price, lp.checkouts_allowed, lp.term_months, tm.demand), p
           ) AS reason,
           d.action AS decided_action,
           coalesce(d.action, reason_action(plan_reason(
               tm.holds, r.remaining_after, tm.demand, tm.demand_unknown, tm.ppu_price,
               renew_cpc(lp.price, lp.checkouts_allowed, lp.term_months, tm.demand), p
           ))) AS action
    FROM license_projection lp
    JOIN remaining r ON r.license_id = lp.id
    JOIN title_metrics tm ON tm.title_id = lp.title_id
    CROSS JOIN params p
    LEFT JOIN decisions d ON d.title_id = lp.title_id
    """,
    # --------------------------------------------------------------- forecast
    """
    CREATE VIEW forecast_events AS
    WITH lic AS (
        SELECT lp.id AS license_id, lp.title_id, lp.vendor_id, lp.vendor_name, lp.projected_end,
               lp.copies, lp.binding,
               coalesce(tp.decided_unit_price, lp.price, tp.renewal_price, 0) * lp.copies AS renewal_cost,
               pl.action, tp.demand, tp.ppu_price,
               -- How long a like-for-like replacement would last at the title's current demand.
               least(
                   coalesce(lp.term_months * 30.4375, 1e9),
                   CASE WHEN lp.checkouts_allowed IS NOT NULL AND lp.rate_per_day > 0
                        THEN lp.checkouts_allowed / lp.rate_per_day ELSE 1e9 END
               ) AS cycle_days,
               p.horizon_end, p.as_of
        FROM license_projection lp
        JOIN license_plan pl ON pl.license_id = lp.id
        JOIN title_plan tp ON tp.title_id = lp.title_id
        CROSS JOIN params p
        WHERE lp.is_active AND lp.is_metered AND lp.projected_end < p.horizon_end
    ),
    cycles AS (
        SELECT lic.*, k.cycle,
               CAST(lic.projected_end + CAST(round(k.cycle * lic.cycle_days) AS INTEGER) AS DATE) AS due_on
        FROM lic
        CROSS JOIN (SELECT range AS cycle FROM range(0, 24)) k
        WHERE k.cycle = 0 OR (lic.action = 'renew' AND lic.cycle_days < 1e8 AND lic.cycle_days >= 14)
    ),
    renewals AS (
        SELECT license_id, title_id, vendor_id, vendor_name, due_on, cycle, binding,
               CASE action WHEN 'renew' THEN 'renew' WHEN 'review' THEN 'review'
                           WHEN 'ppu' THEN 'lapse_ppu' ELSE 'let_go' END AS kind,
               renewal_cost AS amount
        FROM cycles
        WHERE due_on < horizon_end
    ),
    ppu_start AS (
        SELECT title_id, min(projected_end) AS starts_on, any_value(vendor_id) AS vendor_id,
               any_value(vendor_name) AS vendor_name, any_value(demand) AS demand,
               any_value(ppu_price) AS ppu_price
        FROM lic
        WHERE action = 'ppu'
        GROUP BY title_id
    ),
    months AS (
        SELECT CAST(date_trunc('month', p.as_of) + to_months(m.range) AS DATE) AS month_start
        FROM params p, range(0, (SELECT horizon_months FROM params)) m
    ),
    ppu_months AS (
        SELECT NULL::BIGINT AS license_id, s.title_id, s.vendor_id, s.vendor_name,
               m.month_start AS due_on, 0 AS cycle, NULL::VARCHAR AS binding, 'ppu' AS kind,
               CAST(s.demand / 12.0 * coalesce(s.ppu_price, 0) AS DECIMAL(12, 2)) AS amount
        FROM ppu_start s
        JOIN months m ON m.month_start >= date_trunc('month', s.starts_on)
    )
    SELECT *, CAST(date_trunc('month', due_on) AS DATE) AS month_start FROM renewals
    UNION ALL
    SELECT *, due_on AS month_start FROM ppu_months
    """,
    # --------------------------------------------------------- value / CPC
    """
    CREATE VIEW license_value AS
    SELECT lp.*,
           t.title, t.isbn, coalesce(t.author, '') AS author, t.media_format,
           lp.price * lp.copies AS spend,
           CASE WHEN lp.checkouts_used > 0 AND lp.price IS NOT NULL
                THEN lp.price * lp.copies / lp.checkouts_used END AS cost_per_checkout,
           (NOT lp.is_active AND lp.checkouts_used = 0) AS ended_unused,
           (NOT lp.is_active AND lp.checkouts_used > 0 AND lp.checkouts_allowed IS NOT NULL
               AND lp.checkouts_used < lp.checkouts_allowed * p.underused_share) AS ended_underused,
           (lp.is_active AND lp.is_metered AND coalesce(lp.checkouts_used, 1) = 0 AND lp.time_share_left < 0.5)
               AS idle_at_risk
    FROM license_projection lp
    JOIN titles t ON t.id = lp.title_id
    CROSS JOIN params p
    WHERE lp.model <> 'pay_per_use'
    """,
]

"""The DuckDB views: rates, projections, the selection policy, the forecast and value flags."""

import datetime as dt
from decimal import Decimal

import pytest
from tests.conftest import AS_OF

from checkoutclock.insights import reports
from checkoutclock.insights.warehouse import fetch_dicts, fetch_one, fingerprint, warehouse
from checkoutclock.selection.models import Decision

pytestmark = pytest.mark.django_db
DAY = dt.timedelta(days=1)


def cursor():
    return warehouse.cursor(as_of=AS_OF)


def projection(lic):
    return fetch_one(cursor(), "SELECT * FROM license_projection WHERE id = ?", [lic.pk])


def plan(title):
    return fetch_one(cursor(), "SELECT * FROM title_plan WHERE title_id = ?", [title.pk])


def test_rate_from_snapshots_projects_checkout_exhaustion(make):
    title = make.title()
    lic = make.license(
        title, model="metered_checkouts", expires_on=None, term_months=None, checkouts_allowed=26, checkouts_used=20
    )
    make.snapshot(lic, 120, 8)
    make.snapshot(lic, 0, 20)
    row = projection(lic)
    assert row["rate_basis"] == "recent"
    assert row["rate_per_day"] == pytest.approx(0.1)
    assert row["checkouts_left"] == 6
    assert row["checkout_end"] == AS_OF + 60 * DAY
    assert row["projected_end"] == AS_OF + 60 * DAY
    assert row["binding"] == "checkouts"
    assert row["days_left"] == 60
    assert row["checkouts_share_left"] == pytest.approx(6 / 26)


def test_time_and_checkouts_whichever_comes_first(make):
    title = make.title()
    lic = make.license(
        title, model="metered_time_checkouts", expires_on=AS_OF + 200 * DAY, checkouts_allowed=36, checkouts_used=30
    )
    make.snapshot(lic, 100, 20)
    make.snapshot(lic, 0, 30)
    row = projection(lic)
    assert row["binding"] == "checkouts"
    assert row["projected_end"] == AS_OF + 60 * DAY
    assert 0 < row["time_share_left"] < 1


def test_time_binding_and_lifetime_rate_fallback(make):
    title = make.title()
    lic = make.license(title, expires_on=AS_OF + 30 * DAY, checkouts_used=30)
    row = projection(lic)
    assert row["rate_basis"] == "lifetime"
    assert row["rate_per_day"] == pytest.approx(30 / 600)
    assert (row["binding"], row["projected_end"], row["days_left"]) == ("time", AS_OF + 30 * DAY, 30)


def test_ended_and_perpetual_and_unknown(make):
    title = make.title()
    ended = make.license(title, expires_on=AS_OF - 5 * DAY)
    owned = make.license(title, model="perpetual", expires_on=None, term_months=None)
    unknown = make.license(make.title(), checkouts_used=None)
    assert projection(ended)["is_active"] is False
    assert projection(ended)["ended_at"] == AS_OF - 5 * DAY
    assert projection(owned)["is_active"] is True
    assert projection(owned)["projected_end"] is None
    assert projection(unknown)["rate_basis"] == "unknown"


def expiring(make, title, used, **kwargs):
    """A license that ends within the review window, bought 365 days ago with ``used`` checkouts."""
    return make.license(
        title, purchased_on=AS_OF - 365 * DAY, expires_on=AS_OF + 20 * DAY, checkouts_used=used, **kwargs
    )


@pytest.mark.parametrize(
    ("used", "holds", "ppu", "other_copy", "reason", "action"),
    [
        (20, 3, None, False, "holds", "renew"),
        (20, 0, None, False, "circulates", "renew"),
        (5, 0, None, True, "covered", "let_go"),
        (0, 0, None, False, "no_demand", "let_go"),
        (2, 0, None, False, "low_demand", "let_go"),
        (2, 0, Decimal("2.99"), False, "low_demand_ppu", "ppu"),
        (10, 0, Decimal("1.00"), False, "ppu_cheaper", "ppu"),
        (None, 0, None, False, "unknown", "review"),
    ],
)
def test_selection_policy(make, used, holds, ppu, other_copy, reason, action):
    title = make.title()
    expiring(make, title, used, holds=holds, ppu_price=ppu)
    if other_copy:
        make.license(title, purchased_on=AS_OF - 365 * DAY, expires_on=AS_OF + 400 * DAY, checkouts_used=0)
    row = plan(title)
    assert row["in_queue"] is True
    assert row["reason"] == reason
    assert row["action"] == action
    assert row["suggested_quantity"] >= 1


def test_quantity_covers_holds_ratio(make):
    title = make.title()
    expiring(make, title, 40, holds=12)
    assert plan(title)["suggested_quantity"] == 3  # 12 holds / 5 per copy


def test_decision_overrides_suggestion(make):
    title = make.title()
    expiring(make, title, 20)
    Decision.objects.create(title=title, action="let_go")
    row = plan(title)
    assert (row["suggested_action"], row["action"], row["is_decided"]) == ("renew", "let_go", True)


def test_title_outside_window_is_not_queued(make):
    title = make.title()
    make.license(title, expires_on=AS_OF + 200 * DAY, checkouts_used=50)
    assert plan(title)["in_queue"] is False


def test_recently_lapsed_title_is_queued(make):
    title = make.title()
    make.license(title, expires_on=AS_OF - 10 * DAY, checkouts_used=60)
    row = plan(title)
    assert row["recently_lapsed"] is True
    assert row["action"] == "renew"


def test_forecast_counts_repeat_renewals(make):
    title = make.title()
    lic = make.license(
        title,
        model="metered_checkouts",
        expires_on=None,
        term_months=None,
        checkouts_allowed=26,
        checkouts_used=20,
        price=Decimal("40.00"),
    )
    make.snapshot(lic, 50, 10)
    make.snapshot(lic, 0, 20)  # 0.2 a day: 26 checkouts last 130 days
    events = fetch_dicts(cursor(), "SELECT * FROM forecast_events WHERE license_id = ? ORDER BY due_on", [lic.pk])
    assert [e["kind"] for e in events] == ["renew"] * len(events)
    assert len(events) == 3  # ends in 30 days, then every 130 days within 12 months
    assert events[0]["due_on"] == AS_OF + 30 * DAY
    assert all(e["amount"] == Decimal("40.00") for e in events)


def test_forecast_let_go_and_ppu(make):
    idle = make.title()
    expiring(make, idle, 0, price=Decimal("30.00"))
    cheap = make.title()
    expiring(make, cheap, 12, ppu_price=Decimal("1.00"))
    rows = fetch_dicts(cursor(), "SELECT title_id, kind, sum(amount) AS amount FROM forecast_events GROUP BY ALL")
    kinds = {(r["title_id"], r["kind"]): r["amount"] for r in rows}
    assert kinds[(idle.pk, "let_go")] == Decimal("30.00")
    assert kinds[(cheap.pk, "lapse_ppu")] == Decimal("50.00")
    assert kinds[(cheap.pk, "ppu")] > 0  # 12 a year × $1 spread over the remaining months


def test_value_flags(make):
    title = make.title()
    unused = make.license(title, expires_on=AS_OF - 10 * DAY, checkouts_used=0)
    under = make.license(
        title, model="metered_time_checkouts", expires_on=AS_OF - 3 * DAY, checkouts_allowed=36, checkouts_used=3
    )
    idle = make.license(title, purchased_on=AS_OF - 500 * DAY, expires_on=AS_OF + 200 * DAY, checkouts_used=0)
    good = make.license(title, expires_on=AS_OF - 1 * DAY, checkouts_used=25, price=Decimal("50.00"))
    rows = {r["id"]: r for r in fetch_dicts(cursor(), "SELECT * FROM license_value")}
    assert rows[unused.pk]["ended_unused"] is True
    assert rows[under.pk]["ended_underused"] is True
    assert rows[idle.pk]["idle_at_risk"] is True
    assert rows[good.pk]["cost_per_checkout"] == pytest.approx(2.0)


def test_report_functions_run_on_data(make):
    title = make.title("Report Title", author="Someone")
    expiring(make, title, 20, holds=4)
    Decision.objects.create(title=title, action="renew", quantity=2, unit_price=Decimal("45.00"))
    cur = cursor()
    stats = reports.summary(cur)
    assert stats["active_licenses"] == 1
    assert stats["queue"]["in_queue"] == 1
    forecast = reports.forecast(cur)
    assert len(forecast.months) == 12
    assert forecast.total == pytest.approx(45.0)
    assert reports.forecast_lines(cur, None)[0]["title"] == "Report Title"
    assert len(reports.forecast_lines(cur, AS_OF.replace(day=1))) == 1
    assert reports.forecast_lines(cur, dt.date(2027, 1, 1)) == []
    rows, total = reports.licenses(cur, reports.LicenseFilters(q="report", within=90), 10, 0)
    assert total == 1 and rows[0]["title"] == "Report Title"
    assert reports.queue(cur, reports.QueueFilters(state="decided"))[0]["action_label"] == "Renew"
    assert reports.queue_counts(cur)["decided"] == 1
    lines = reports.cart_lines(cur)
    assert lines[0]["line_total"] == Decimal("90.00")
    assert reports.value(cur)["buckets"][-1]["label"] == "Never checked out"
    assert reports.title_detail(cur, title.pk)["plan"]["holds"] == 4


def test_empty_database_reports(db):
    cur = cursor()
    assert reports.summary(cur)["active_licenses"] == 0
    assert reports.forecast(cur).total == 0
    assert reports.value(cur)["totals"]["ended"] == 0


def test_fingerprint_changes_and_rebuilds(make):
    before = fingerprint()
    first = warehouse.cursor(as_of=AS_OF)
    make.license(make.title())
    assert fingerprint() != before
    second = warehouse.cursor(as_of=AS_OF)
    assert fetch_one(second, "SELECT count(*) AS n FROM licenses")["n"] == 1
    first.close()

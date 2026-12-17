import json

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from checkoutclock import __version__, build
from checkoutclock.catalog.models import License, Title
from checkoutclock.checks import policy_is_sane, secret_key_is_set
from checkoutclock.insights import charts
from checkoutclock.selection.models import Decision
from checkoutclock.templatetags import clock


def test_build_info_defaults_and_env(monkeypatch, tmp_path):
    build.build_info.cache_clear()
    monkeypatch.setattr(build, "BUILD_FILE", tmp_path / "missing.json")
    monkeypatch.delenv("CHECKOUTCLOCK_BUILD_NUMBER", raising=False)
    monkeypatch.delenv("CHECKOUTCLOCK_GIT_SHA", raising=False)
    info = build.build_info()
    assert info.version == __version__
    assert info.label == f"{__version__} (dev)"

    build.build_info.cache_clear()
    path = tmp_path / "_build.json"
    path.write_text(json.dumps({"build_number": 42, "commit": "0123456789abcdef", "built_at": "2026-12-17T00:00:00Z"}))
    monkeypatch.setattr(build, "BUILD_FILE", path)
    info = build.build_info()
    assert info.label == f"{__version__} (build 42, 0123456)"
    assert info.as_dict()["built_at"] == "2026-12-17T00:00:00Z"

    build.build_info.cache_clear()
    monkeypatch.setenv("CHECKOUTCLOCK_BUILD_NUMBER", "7")
    assert build.build_info().build_number == "7"
    build.build_info.cache_clear()


def test_secret_key_check(settings):
    settings.SECRET_KEY = settings.INSECURE_DEFAULT_SECRET_KEY
    assert [e.id for e in secret_key_is_set(None)] == ["checkoutclock.E001"]
    settings.SECRET_KEY = "x" * 60
    assert secret_key_is_set(None) == []


def test_policy_check(settings):
    settings.CHECKOUTCLOCK = {**settings.CHECKOUTCLOCK, "FORECAST_MONTHS": 0, "TARGET_UTILIZATION": 2, "LOAN_DAYS": 0}
    assert {w.id for w in policy_is_sane(None)} == {"checkoutclock.W001", "checkoutclock.W002", "checkoutclock.W003"}


def test_chart_helpers():
    assert charts.nice_ceiling(0) == 1
    assert charts.nice_ceiling(870) == 1000
    assert charts.nice_ceiling(1300) == 2000
    assert charts.nice_ceiling(2100) == 2500
    assert charts.compact_money(950) == "$950"
    assert charts.compact_money(12_500) == "$12K"
    assert charts.compact_money(2_000_000) == "$2M"
    svg = charts.stacked_columns(
        ["<b>"], [charts.Series("a", "A", "--series-1")], [{"a": 5.0}], tooltip=lambda i: "<script>", title="t"
    )
    assert "<script>" not in svg and "&lt;script&gt;" in svg
    assert charts.sparkline([1.0], title="x") == ""
    assert "<circle" in charts.sparkline([1.0, 3.0, 2.0], title="x")
    bars = charts.horizontal_bars(["a", "b"], [0, 3], value_label=str, tooltip=str, title="t", emphasis=[False, True])
    assert "--status-critical" in bars


def test_template_filters():
    assert clock.money(None) == "—"
    assert clock.money(-5) == "−$5.00"
    assert clock.money0(1234.5) == "$1,234"
    assert clock.compact_money(12_900) == "$12.9K"
    assert clock.compact_money(4_200_000) == "$4.2M"
    assert clock.days_until(0) == "today"
    assert clock.days_until(1) == "tomorrow"
    assert clock.days_until(12) == "in 12 days"
    assert clock.days_until(120) == "in 4 months"
    assert clock.urgency_class(10) == "critical"
    assert clock.urgency_label(60) == "Ends within 90 days"
    assert clock.percent(0.25) == "25%"
    assert "Pay per use" in clock.license_bar({"model": "pay_per_use"})
    assert "Owned" in clock.license_bar({"model": "perpetual"})


@pytest.mark.django_db
def test_seed_demo_command(capsys):
    call_command("seed_demo", "--titles", "40", "--reports", "3", "--user", "demo", "--password", "demo-pass-123")
    assert Title.objects.count() == 40
    assert License.objects.exists()
    assert Decision.objects.exists()
    out = capsys.readouterr().out
    assert "Demo data ready" in out and "Created user 'demo'" in out

    call_command("seed_demo", "--if-empty")
    assert "skipping" in capsys.readouterr().out
    with pytest.raises(CommandError, match="--force"):
        call_command("seed_demo", "--titles", "5")
    call_command(
        "seed_demo", "--titles", "10", "--reports", "2", "--force", "--decide", "0", "--user", "demo", "--password", "x"
    )
    assert Title.objects.count() == 10
    assert not Decision.objects.exists()
    with pytest.raises(CommandError, match="needs --password"):
        call_command("seed_demo", "--force", "--titles", "3", "--reports", "1", "--user", "someone")


def test_cli_entry_point(monkeypatch, capsys):
    from checkoutclock.__main__ import main

    monkeypatch.setattr("sys.argv", ["checkoutclock", "check"])
    main()
    assert "no issues" in capsys.readouterr().out

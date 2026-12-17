"""System checks run by ``checkoutclock check``."""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.core.checks import Error, Tags, Warning, register


@register(Tags.security, deploy=True)
def secret_key_is_set(app_configs: Any, **kwargs: Any) -> list[Error]:
    if settings.SECRET_KEY == settings.INSECURE_DEFAULT_SECRET_KEY:
        return [
            Error(
                "CHECKOUTCLOCK_SECRET_KEY is not set, so the public trial key is in use.",
                hint="Set CHECKOUTCLOCK_SECRET_KEY to a long random value before serving real data.",
                id="checkoutclock.E001",
            )
        ]
    return []


@register()
def policy_is_sane(app_configs: Any, **kwargs: Any) -> list[Warning]:
    policy = settings.CHECKOUTCLOCK
    problems = []
    if not 1 <= policy["FORECAST_MONTHS"] <= 36:
        problems.append(Warning("CHECKOUTCLOCK_FORECAST_MONTHS should be between 1 and 36.", id="checkoutclock.W001"))
    if not 0 < policy["TARGET_UTILIZATION"] <= 1:
        problems.append(
            Warning("CHECKOUTCLOCK_TARGET_UTILIZATION should be above 0 and at most 1.", id="checkoutclock.W002")
        )
    if policy["LOAN_DAYS"] < 1 or policy["HOLDS_PER_COPY"] < 1:
        problems.append(
            Warning(
                "CHECKOUTCLOCK_LOAN_DAYS and CHECKOUTCLOCK_HOLDS_PER_COPY must be at least 1.", id="checkoutclock.W003"
            )
        )
    return problems

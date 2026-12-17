"""Formatting helpers and the shrinking license bar."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Any

from django import template
from django.utils.html import format_html
from django.utils.safestring import SafeString, mark_safe

register = template.Library()

MODEL_SHORT = {
    "perpetual": "Perpetual",
    "metered_time": "Time",
    "metered_checkouts": "Checkouts",
    "metered_time_checkouts": "Time + checkouts",
    "pay_per_use": "Pay per use",
}


@register.filter
def money(value: Any, places: int = 2) -> str:
    if value is None or value == "":
        return "—"
    amount = float(value)
    sign = "−" if amount < 0 else ""
    return f"{sign}${abs(amount):,.{int(places)}f}"


@register.filter
def money0(value: Any) -> str:
    return money(value, 0)


@register.filter
def compact_money(value: Any) -> str:
    """$1,284 / $12.9K / $4.2M for stat tiles."""
    if value is None:
        return "—"
    amount = float(value)
    if abs(amount) >= 1_000_000:
        return f"${amount / 1_000_000:.1f}M"
    if abs(amount) >= 10_000:
        return f"${amount / 1000:.1f}K"
    return f"${amount:,.0f}"


@register.filter
def number(value: Any, places: int = 0) -> str:
    if value is None:
        return "—"
    return f"{float(value):,.{int(places)}f}"


@register.filter
def model_short(value: str) -> str:
    return MODEL_SHORT.get(value, value)


@register.filter
def percent(value: Any) -> str:
    if value is None:
        return "—"
    return f"{float(value) * 100:.0f}%"


@register.filter
def days_until(days: Any) -> str:
    if days is None:
        return ""
    days = int(days)
    if days <= 0:
        return "today"
    if days == 1:
        return "tomorrow"
    if days < 60:
        return f"in {days} days"
    return f"in {round(days / 30.4375)} months"


def human_date(value: dt.date) -> str:
    return f"{value:%b} {value.day}, {value.year}"


def urgency(days: int | None) -> str:
    if days is None:
        return "none"
    if days <= 30:
        return "critical"
    if days <= 90:
        return "warning"
    return "good"


URGENCY_LABEL = {"critical": "Ends within 30 days", "warning": "Ends within 90 days", "good": "More than 90 days"}


@register.filter
def urgency_class(days: Any) -> str:
    return urgency(None if days is None else int(days))


@register.filter
def urgency_label(days: Any) -> str:
    return URGENCY_LABEL.get(urgency(None if days is None else int(days)), "")


def _share(value: Any) -> float:
    if value is None:
        return 0.0
    return max(0.0, min(float(value), 1.0))


@register.simple_tag
def license_bar(row: dict[str, Any]) -> SafeString:
    """The license as a bar that shrinks by date or by checkouts.

    Time-metered licenses shrink with the calendar, checkout-metered ones with
    every checkout; licenses with both show two tracks and color the one that
    will run out first. Text always states the remaining time and checkouts.
    """
    model = row.get("model")
    if model == "pay_per_use":
        return mark_safe(
            '<div class="lbar lbar--static"><span class="lbar__meta">Pay per use · never expires</span></div>'
        )
    if model == "perpetual":
        return mark_safe(
            '<div class="lbar lbar--static"><div class="lbar__track"><span class="lbar__fill lbar__fill--owned" '
            'style="width:100%"></span></div><span class="lbar__meta">Owned · no end date</span></div>'
        )
    if not row.get("is_active"):
        ended = row.get("ended_at")
        when = human_date(ended) if isinstance(ended, dt.date) else "ended"
        used = row.get("checkouts_used")
        used_text = f"{used:,} checkouts" if used is not None else "checkouts not reported"
        return format_html(
            '<div class="lbar lbar--ended"><div class="lbar__track"></div>'
            '<span class="lbar__meta">Ended {} · {}</span></div>',
            when,
            used_text,
        )

    days = row.get("days_left")
    level = urgency(days)
    binding = row.get("binding")
    tracks = []
    meta = []
    if row.get("time_end") is not None:
        share = _share(row.get("time_share_left"))
        cls = level if binding == "time" else "muted"
        tracks.append(
            format_html(
                '<div class="lbar__track" title="Time left"><span class="lbar__fill lbar__fill--{}" '
                'style="width:{}%"></span></div>',
                cls,
                f"{share * 100:.1f}",
            )
        )
        time_days = max(int((row["time_end"] - row["as_of"]).days), 0)
        meta.append(f"{time_days:,} day{'s' if time_days != 1 else ''} left")
    if row.get("checkouts_left") is not None:
        share = _share(row.get("checkouts_share_left"))
        cls = level if binding == "checkouts" else "muted"
        tracks.append(
            format_html(
                '<div class="lbar__track" title="Checkouts left"><span class="lbar__fill lbar__fill--{}" '
                'style="width:{}%"></span></div>',
                cls,
                f"{share * 100:.1f}",
            )
        )
        meta.append(f"{row['checkouts_left']:,} of {row['checkouts_allowed']:,} checkouts left")
    if row.get("projected_end") is not None:
        if binding == "checkouts":
            meta.append(f"runs out ≈ {human_date(row['projected_end'])} at the current pace")
        else:
            meta.append(f"ends {human_date(row['projected_end'])}")
    elif row.get("checkouts_left") is not None:
        meta.append("no recent checkouts")
    return format_html(
        '<div class="lbar lbar--{}" data-urgency="{}">{}<span class="lbar__meta">{}</span></div>',
        level,
        URGENCY_LABEL.get(level, ""),
        SafeString("".join(tracks)),
        " · ".join(meta),
    )


@register.filter
def get_item(mapping: dict[str, Any], key: str) -> Any:
    return mapping.get(key)


@register.filter
def as_decimal(value: Any) -> Decimal | None:
    return None if value is None else Decimal(str(value))


@register.filter
def attr_sum(obj: Any, attr: str) -> float:
    """``forecast|attr_sum:"renew"`` sums one series over the forecast months."""
    return float(obj.sum(attr))


@register.filter
def make_list_of_ints(value: str) -> list[int]:
    return [int(part) for part in value.split()]

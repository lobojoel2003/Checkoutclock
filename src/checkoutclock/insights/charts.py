"""Server-rendered SVG charts.

Marks follow one spec: columns at most 24px wide with a 4px rounded data end
and a square baseline, a 2px surface gap between stacked segments, hairline
solid gridlines, and series colors set by CSS role variables so light and dark
themes swap in one place. Every mark carries a ``data-tip`` for the hover and
keyboard tooltip (see ``static/checkoutclock/app.js``); every chart has a table
view next to it in the template.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from html import escape

from django.utils.safestring import SafeString, mark_safe


@dataclass(frozen=True)
class Series:
    key: str
    label: str
    css_var: str  # e.g. "--series-1"


def nice_ceiling(value: float) -> float:
    """Round up to 1, 2, 2.5 or 5 × a power of ten so axis ticks are clean numbers."""
    if value <= 0:
        return 1.0
    exponent = math.floor(math.log10(value))
    base = 10**exponent
    for step in (1, 2, 2.5, 5, 10):
        if value <= step * base:
            return step * base
    return 10 * base  # pragma: no cover


def compact_money(value: float, symbol: str = "$") -> str:
    """Axis labels: in full under 10,000, compact above (12K, 1.2M)."""
    if abs(value) >= 1_000_000:
        return f"{symbol}{value / 1_000_000:.1f}M".replace(".0M", "M")
    if abs(value) >= 10_000:
        return f"{symbol}{value / 1000:.0f}K"
    return f"{symbol}{value:,.0f}"


def _rounded_top(x: float, y: float, w: float, h: float, r: float) -> str:
    """A column path with rounded top corners (the data end) and a square base."""
    r = min(r, w / 2, h)
    if h <= 0:
        return ""
    return (
        f"M{x:.2f},{y + h:.2f}"
        f"V{y + r:.2f}"
        f"Q{x:.2f},{y:.2f} {x + r:.2f},{y:.2f}"
        f"H{x + w - r:.2f}"
        f"Q{x + w:.2f},{y:.2f} {x + w:.2f},{y + r:.2f}"
        f"V{y + h:.2f}Z"
    )


def _rounded_right(x: float, y: float, w: float, h: float, r: float) -> str:
    """A horizontal bar path with a rounded right end (the data end)."""
    r = min(r, h / 2, w)
    if w <= 0:
        return ""
    return (
        f"M{x:.2f},{y:.2f}"
        f"H{x + w - r:.2f}"
        f"Q{x + w:.2f},{y:.2f} {x + w:.2f},{y + r:.2f}"
        f"V{y + h - r:.2f}"
        f"Q{x + w:.2f},{y + h:.2f} {x + w - r:.2f},{y + h:.2f}"
        f"H{x:.2f}Z"
    )


def stacked_columns(
    categories: Sequence[str],
    series: Sequence[Series],
    values: Sequence[dict[str, float]],
    *,
    tooltip: Callable[[int], str],
    title: str,
    symbol: str = "$",
    height: int = 260,
    width: int = 720,
) -> SafeString:
    """Stacked columns, one per category, with the axis in money."""
    left, right, top, bottom = 56, 12, 16, 30
    plot_w, plot_h = width - left - right, height - top - bottom
    totals = [sum(v.get(s.key, 0.0) for s in series) for v in values]
    ceiling = nice_ceiling(max(totals, default=0.0) * 1.08)
    band = plot_w / max(len(categories), 1)
    col_w = min(24.0, band * 0.6)
    gap = 2.0

    out = [
        f'<svg class="chart" viewBox="0 0 {width} {height}" role="img" aria-label="{escape(title)}" '
        f'preserveAspectRatio="xMidYMid meet">'
    ]
    ticks = 4
    for i in range(ticks + 1):
        value = ceiling * i / ticks
        y = top + plot_h - plot_h * i / ticks
        css = "axis" if i == 0 else "grid"
        out.append(f'<line class="{css}" x1="{left}" x2="{width - right}" y1="{y:.1f}" y2="{y:.1f}"/>')
        out.append(
            f'<text class="tick" x="{left - 8}" y="{y + 4:.1f}" text-anchor="end">'
            f"{escape(compact_money(value, symbol))}</text>"
        )
    for index, (label, value_map) in enumerate(zip(categories, values, strict=True)):
        cx = left + band * index + band / 2
        x = cx - col_w / 2
        y_cursor = top + plot_h
        drawn = [(s, value_map.get(s.key, 0.0)) for s in series if value_map.get(s.key, 0.0) > 0]
        for position, (s, amount) in enumerate(drawn):
            h = plot_h * amount / ceiling
            is_top = position == len(drawn) - 1
            seg_y = y_cursor - h
            # A 2px surface gap separates each segment from the one below it.
            seg_h = max(h - gap if position > 0 else h, 0.5)
            path = (
                _rounded_top(x, seg_y, col_w, seg_h, 4)
                if is_top
                else f"M{x:.2f},{seg_y + seg_h:.2f}V{seg_y:.2f}H{x + col_w:.2f}V{seg_y + seg_h:.2f}Z"
            )
            out.append(f'<path class="mark" style="fill:var({s.css_var})" d="{path}"/>')
            y_cursor -= h
        # One hit target per column, wider and taller than the marks.
        out.append(
            f'<rect class="hit" x="{cx - band / 2:.2f}" y="{top}" width="{band:.2f}" height="{plot_h}" '
            f'tabindex="0" data-tip="{escape(tooltip(index))}"/>'
        )
        out.append(f'<text class="tick" x="{cx:.2f}" y="{height - 10}" text-anchor="middle">{escape(label)}</text>')
    out.append("</svg>")
    return mark_safe("".join(out))  # noqa: S308 - every interpolated value is escaped above


def horizontal_bars(
    labels: Sequence[str],
    values: Sequence[float],
    *,
    value_label: Callable[[int], str],
    tooltip: Callable[[int], str],
    title: str,
    css_var: str = "--series-1",
    emphasis: Sequence[bool] | None = None,
    width: int = 560,
    row: int = 30,
) -> SafeString:
    """One series of horizontal bars with the value at the tip."""
    label_w, value_w, pad = 150, 92, 8
    plot_w = width - label_w - value_w
    height = row * len(labels) + pad * 2
    peak = max(values, default=0.0) or 1.0
    bar_h = min(18.0, row - 10)
    out = [
        f'<svg class="chart" viewBox="0 0 {width} {height}" role="img" aria-label="{escape(title)}" '
        f'preserveAspectRatio="xMidYMid meet">'
    ]
    out.append(f'<line class="axis" x1="{label_w}" x2="{label_w}" y1="{pad}" y2="{height - pad}"/>')
    for i, (label, value) in enumerate(zip(labels, values, strict=True)):
        y = pad + row * i + (row - bar_h) / 2
        w = plot_w * value / peak
        fill = "--status-critical" if emphasis and emphasis[i] else css_var
        if w > 0:
            out.append(
                f'<path class="mark" style="fill:var({fill})" d="{_rounded_right(label_w, y, max(w, 2), bar_h, 4)}"/>'
            )
        out.append(
            f'<text class="tick label" x="{label_w - 10}" y="{y + bar_h / 2 + 4:.1f}" text-anchor="end">'
            f"{escape(label)}</text>"
        )
        out.append(
            f'<text class="value" x="{label_w + max(w, 2) + 8:.1f}" y="{y + bar_h / 2 + 4:.1f}">'
            f"{escape(value_label(i))}</text>"
        )
        out.append(
            f'<rect class="hit" x="0" y="{pad + row * i}" width="{width}" height="{row}" tabindex="0" '
            f'data-tip="{escape(tooltip(i))}"/>'
        )
    out.append("</svg>")
    return mark_safe("".join(out))  # noqa: S308 - every interpolated value is escaped above


def sparkline(points: Sequence[float], *, title: str, width: int = 240, height: int = 48) -> SafeString:
    """A 2px line of cumulative checkouts with an end marker."""
    if len(points) < 2:
        return mark_safe("")
    lo, hi = min(points), max(points)
    span = (hi - lo) or 1.0
    step = (width - 12) / (len(points) - 1)
    coords = [(6 + step * i, height - 6 - (height - 12) * (p - lo) / span) for i, p in enumerate(points)]
    d = "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in coords)
    end_x, end_y = coords[-1]
    return mark_safe(  # noqa: S308 - numbers and escaped title only
        f'<svg class="sparkline" viewBox="0 0 {width} {height}" role="img" aria-label="{escape(title)}">'
        f'<path class="line" d="{d}"/>'
        f'<circle class="end" cx="{end_x:.1f}" cy="{end_y:.1f}" r="4"/></svg>'
    )

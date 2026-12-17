from __future__ import annotations

import csv
import datetime as dt
from typing import Any

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.paginator import Page, Paginator
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.utils import timezone

from checkoutclock.catalog.models import ImportBatch, License
from checkoutclock.insights import charts, reports
from checkoutclock.insights.warehouse import report_cursor
from checkoutclock.templatetags.clock import MODEL_SHORT

FORECAST_SERIES = [
    charts.Series("renew", "Renew", "--series-1"),
    charts.Series("ppu", "Pay-per-use", "--series-2"),
    charts.Series("review", "Needs review", "--series-3"),
]


def _money(value: float) -> str:
    return f"${value:,.0f}"


def forecast_chart(forecast: reports.Forecast, height: int = 260, width: int = 720) -> Any:
    months = forecast.months

    def tip(i: int) -> str:
        m = months[i]
        lines = [m.month.strftime("%B %Y"), f"{_money(m.total)} total"]
        lines += [f"{_money(m.renew)} renew ({m.renew_count} licenses)", f"{_money(m.ppu)} pay-per-use"]
        if m.review:
            lines.append(f"{_money(m.review)} needs review")
        if m.avoided:
            lines.append(f"{_money(m.avoided)} not renewed ({m.lapse_count} licenses)")
        return "\n".join(lines)

    return charts.stacked_columns(
        [m.month.strftime("%b") for m in months],
        FORECAST_SERIES,
        [{"renew": m.renew, "ppu": m.ppu, "review": m.review} for m in months],
        tooltip=tip,
        title="Money needed each month to keep circulating titles",
        height=height,
        width=width,
    )


@login_required
def dashboard(request: HttpRequest) -> HttpResponse:
    with report_cursor() as cur:
        stats = reports.summary(cur)
        forecast = reports.forecast(cur)
        soon = reports.ending_soon(cur, limit=7)
        vendors = reports.by_vendor(cur)
    context = {
        "stats": stats,
        "forecast": forecast,
        "forecast_chart": forecast_chart(forecast, height=250, width=760),
        "series": FORECAST_SERIES,
        "soon": soon,
        "vendors": vendors,
        "imports": ImportBatch.objects.select_related("vendor")[:5],
        "empty": not License.objects.exists(),
        "today": timezone.localdate(),
    }
    return render(request, "insights/dashboard.html", context)


@login_required
def forecast_view(request: HttpRequest) -> HttpResponse:
    month = _parse_month(request.GET.get("month"))
    with report_cursor() as cur:
        forecast = reports.forecast(cur)
        lines = reports.forecast_lines(cur, month)
    if request.GET.get("format") == "csv":
        return _forecast_csv(lines)
    return render(
        request,
        "insights/forecast.html",
        {
            "forecast": forecast,
            "chart": forecast_chart(forecast, height=300, width=1100),
            "series": FORECAST_SERIES,
            "lines": lines[:500],
            "line_count": len(lines),
            "month": month,
        },
    )


def _parse_month(value: str | None) -> dt.date | None:
    if not value:
        return None
    try:
        return dt.date.fromisoformat(f"{value}-01" if len(value) == 7 else value).replace(day=1)
    except ValueError:
        return None


def _forecast_csv(lines: list[dict[str, Any]]) -> HttpResponse:
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="checkoutclock-forecast.csv"'
    writer = csv.writer(response)
    writer.writerow(
        ["due_on", "month", "kind", "amount", "vendor", "isbn", "title", "author", "holds", "checkouts_per_year"]
    )
    for line in lines:
        writer.writerow(
            [
                line["due_on"],
                line["month_start"],
                line["kind"],
                line["amount"],
                line["vendor_name"],
                line["isbn"],
                line["title"],
                line["author"],
                line["holds"],
                line["demand"],
            ]
        )
    return response


@login_required
def licenses_view(request: HttpRequest) -> HttpResponse:
    filters = reports.LicenseFilters(
        q=request.GET.get("q", "").strip(),
        vendor=request.GET.get("vendor", ""),
        model=request.GET.get("model", ""),
        status=request.GET.get("status", "active"),
        within=_int_or_none(request.GET.get("within")),
        sort=request.GET.get("sort", "ends"),
    )
    page_number = max(_int_or_none(request.GET.get("page")) or 1, 1)
    per_page = 50
    with report_cursor() as cur:
        rows, total = reports.licenses(cur, filters, per_page, (page_number - 1) * per_page)
        vendors = reports.vendor_options(cur)
    paginator = Paginator(range(total), per_page)
    page: Page[Any] = paginator.get_page(page_number)
    query = request.GET.copy()
    query.pop("page", None)
    return render(
        request,
        "insights/licenses.html",
        {
            "rows": rows,
            "total": total,
            "page": page,
            "filters": filters,
            "vendors": vendors,
            "models": [(value, MODEL_SHORT.get(value, label)) for value, label in License.Model.choices],
            "query": query.urlencode(),
        },
    )


def _int_or_none(value: str | None) -> int | None:
    try:
        return int(value) if value else None
    except ValueError:
        return None


@login_required
def value_view(request: HttpRequest) -> HttpResponse:
    with report_cursor() as cur:
        data = reports.value(cur)
    buckets = data["buckets"]
    chart = charts.horizontal_bars(
        [b["label"] for b in buckets],
        [b["licenses"] for b in buckets],
        value_label=lambda i: f"{buckets[i]['licenses']:,}",
        tooltip=lambda i: (
            f"{buckets[i]['label']}\n{buckets[i]['licenses']:,} ended licenses\n{_money(buckets[i]['spend'])} spent"
        ),
        title="Ended licenses by cost per checkout",
        emphasis=[i == len(buckets) - 1 for i in range(len(buckets))],
    )
    share = f"{settings.CHECKOUTCLOCK['UNDERUSED_SHARE'] * 100:.0f}%"
    return render(request, "insights/value.html", {"data": data, "chart": chart, "underused_share": share})

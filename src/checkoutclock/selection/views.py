from __future__ import annotations

import csv
from decimal import Decimal
from itertools import groupby
from typing import Any

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from checkoutclock.catalog.models import Title, Vendor
from checkoutclock.insights import reports
from checkoutclock.insights.warehouse import report_cursor
from checkoutclock.selection.forms import DecisionForm
from checkoutclock.selection.models import Decision

ACTIONS = {choice for choice, _ in Decision.Action.choices}


@login_required
def queue_view(request: HttpRequest) -> HttpResponse:
    filters = reports.QueueFilters(
        action=request.GET.get("action", ""),
        state=request.GET.get("state", "open"),
        vendor=request.GET.get("vendor", ""),
        q=request.GET.get("q", "").strip(),
    )
    with report_cursor() as cur:
        rows = reports.queue(cur, filters)
        counts = reports.queue_counts(cur)
        vendors = reports.vendor_options(cur)
    return render(
        request,
        "selection/queue.html",
        {"rows": rows, "counts": counts, "filters": filters, "vendors": vendors, "actions": Decision.Action.choices},
    )


def _next_url(request: HttpRequest, default: str) -> str:
    candidate = request.POST.get("next", "")
    if candidate and url_has_allowed_host_and_scheme(
        candidate, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return candidate
    return default


def _wants_json(request: HttpRequest) -> bool:
    return request.headers.get("Accept", "").startswith("application/json")


@login_required
@require_POST
def decide(request: HttpRequest, title_id: int) -> HttpResponse:
    """Tag a title renew / pay-per-use / let go. Quick tags from the queue send only ``action``."""
    title = get_object_or_404(Title, pk=title_id)
    decision = Decision.objects.filter(title=title).first()
    data = request.POST.copy()
    if data.get("action") not in ACTIONS:
        return _reject(request, title, {"action": ["Choose renew, switch to pay-per-use or let go."]})
    if "quantity" not in data:
        # Quick tag: fill the rest from the existing decision or the suggestion.
        with report_cursor() as cur:
            plan = reports.title_detail(cur, title.pk)["plan"] or {}
        data.setdefault("quantity", str(decision.quantity if decision else plan.get("suggested_quantity") or 1))
        vendor_id = decision.vendor_id if decision else plan.get("renewal_vendor_id")
        data.setdefault("vendor", str(vendor_id or ""))
        price = decision.unit_price if decision else plan.get("renewal_price")
        data.setdefault("unit_price", "" if price is None else str(price))
        data.setdefault("note", decision.note if decision else "")
    form = DecisionForm(data, instance=decision)
    if not form.is_valid():
        return _reject(request, title, form.errors)
    saved = form.save(commit=False)
    saved.title = title
    saved.decided_by = request.user if request.user.is_authenticated else None
    saved.save()
    if _wants_json(request):
        return JsonResponse(
            {
                "title_id": title.pk,
                "action": saved.action,
                "action_label": saved.get_action_display(),
                "quantity": saved.quantity,
                "decided_by": request.user.get_username(),
            }
        )
    messages.success(request, f"“{title.title}”: {saved.get_action_display().lower()}.")
    return redirect(_next_url(request, "selection:queue"))


def _reject(request: HttpRequest, title: Title, errors: Any) -> HttpResponse:
    if _wants_json(request):
        return JsonResponse({"title_id": title.pk, "errors": errors}, status=400)
    messages.error(
        request, "The decision was not saved: " + "; ".join(str(e) for v in dict(errors).values() for e in v)
    )
    return redirect("catalog:title", pk=title.pk)


@login_required
@require_POST
def clear_decision(request: HttpRequest, title_id: int) -> HttpResponse:
    Decision.objects.filter(title_id=title_id).delete()
    if _wants_json(request):
        return JsonResponse({"title_id": title_id, "action": None})
    messages.info(request, "Decision cleared; the suggestion applies again.")
    return redirect(_next_url(request, "selection:queue"))


@login_required
def cart_view(request: HttpRequest) -> HttpResponse:
    with report_cursor() as cur:
        lines = reports.cart_lines(cur)
    renew = [line for line in lines if line["action"] == "renew"]
    groups = []
    for vendor, grouped in groupby(renew, key=lambda line: line["vendor"]):
        items = list(grouped)
        groups.append(
            {
                "vendor": vendor,
                "slug": items[0]["vendor_slug"],
                "lines": items,
                "copies": sum(i["quantity"] for i in items if not i["fulfilled"]),
                "total": sum((i["line_total"] or Decimal(0)) for i in items if not i["fulfilled"]),
            }
        )
    context = {
        "groups": groups,
        "ppu": [line for line in lines if line["action"] == "ppu"],
        "let_go": [line for line in lines if line["action"] == "let_go"],
        "grand_total": sum(g["total"] for g in groups),
        "vendors": Vendor.objects.all(),
    }
    return render(request, "selection/cart.html", context)


EXPORT_COLUMNS = [
    "vendor",
    "isbn",
    "vendor_title_id",
    "title",
    "author",
    "format",
    "action",
    "quantity",
    "unit_price",
    "line_total",
    "license_model",
    "term_months",
    "checkouts_allowed",
    "holds",
    "checkouts_per_year",
    "current_license_ends",
    "note",
    "decided_by",
    "decided_on",
]


@login_required
def cart_export(request: HttpRequest) -> HttpResponse:
    """CSV cart: one row per decided title. Filter with ?vendor=<slug>&action=renew|ppu|let_go."""
    action = request.GET.get("action") or None
    if action not in ACTIONS:
        action = None
    vendor = request.GET.get("vendor", "")
    include_done = request.GET.get("include_fulfilled") == "1"
    with report_cursor() as cur:
        lines = reports.cart_lines(cur, action)
    lines = [
        line
        for line in lines
        if (not vendor or line["vendor_slug"] == vendor) and (include_done or not line["fulfilled"])
    ]
    stamp = timezone.localdate().isoformat()
    name = "-".join(filter(None, ["checkoutclock-cart", vendor, action, stamp]))
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{name}.csv"'
    writer = csv.writer(response)
    writer.writerow(EXPORT_COLUMNS)
    for line in lines:
        writer.writerow(
            [
                line["vendor"],
                line["isbn"],
                line["vendor_title_id"] or "",
                line["title"],
                line["author"],
                line["media_format"],
                line["action_label"],
                line["quantity"] if line["action"] == "renew" else "",
                "" if line["unit_price"] is None or line["action"] != "renew" else f"{line['unit_price']:.2f}",
                "" if line["line_total"] is None else f"{line['line_total']:.2f}",
                line["renewal_model"] or "",
                line["renewal_term_months"] or "",
                line["renewal_checkouts"] or "",
                line["holds"],
                line["demand"],
                line["next_end"] or "",
                line["note"] or "",
                line["decided_by"] or "",
                line["decided_on"] or "",
            ]
        )
    Decision.objects.filter(title_id__in=[line["title_id"] for line in lines]).update(exported_at=timezone.now())
    return response

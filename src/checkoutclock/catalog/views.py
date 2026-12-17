from __future__ import annotations

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render

from checkoutclock.catalog.forms import ImportForm
from checkoutclock.catalog.models import ImportBatch, Title, Vendor
from checkoutclock.catalog.services import ImportFailed, ImportOptions, import_report
from checkoutclock.insights import charts, reports
from checkoutclock.insights.warehouse import report_cursor
from checkoutclock.selection.forms import DecisionForm
from checkoutclock.selection.models import Decision


@login_required
def title_detail(request: HttpRequest, pk: int) -> HttpResponse:
    title = get_object_or_404(Title, pk=pk)
    with report_cursor() as cur:
        detail = reports.title_detail(cur, pk)
    if not detail["plan"]:
        raise Http404("No licenses for this title")
    history = detail["history"]
    spark = charts.sparkline(
        [float(h["checkouts"] or 0) for h in history], title="Checkouts recorded at each report date"
    )
    decision = Decision.objects.filter(title=title).select_related("vendor", "decided_by").first()
    plan = detail["plan"]
    form = DecisionForm(
        instance=decision,
        initial=None
        if decision
        else {
            "action": plan.get("suggested_action") if plan.get("suggested_action") != "review" else None,
            "quantity": plan.get("suggested_quantity") or 1,
            "vendor": plan.get("renewal_vendor_id"),
            "unit_price": plan.get("renewal_price"),
        },
    )
    return render(
        request,
        "catalog/title_detail.html",
        {
            "title": title,
            "plan": plan,
            "licenses": detail["licenses"],
            "history": history,
            "sparkline": spark,
            "decision": decision,
            "form": form,
        },
    )


@login_required
def import_list(request: HttpRequest) -> HttpResponse:
    if request.method == "POST":
        form = ImportForm(request.POST, request.FILES)
        if form.is_valid():
            upload = form.cleaned_data["file"]
            options = ImportOptions(
                importer=form.cleaned_data["importer"] or None,
                as_of=form.cleaned_data["as_of"],
                date_order=form.cleaned_data["date_order"],
                currency=form.cleaned_data["currency"] or None,
            )
            try:
                batch = import_report(upload.read(), upload.name, options, user=request.user)
            except ImportFailed as exc:
                form.add_error("file", str(exc))
            else:
                if batch.status == ImportBatch.Status.FAILED:
                    messages.error(request, f"Nothing was imported from {batch.filename}. See the problems below.")
                else:
                    messages.success(
                        request,
                        f"{batch.filename}: {batch.licenses_created} new and {batch.licenses_updated} updated licenses"
                        + (f", {batch.rows_rejected} rows rejected." if batch.rows_rejected else "."),
                    )
                return redirect("catalog:import_detail", pk=batch.pk)
    else:
        form = ImportForm()
    batches = ImportBatch.objects.select_related("vendor", "imported_by")[:50]
    return render(
        request,
        "catalog/imports.html",
        {"form": form, "batches": batches, "vendors": Vendor.objects.all()},
    )


@login_required
def import_detail(request: HttpRequest, pk: int) -> HttpResponse:
    batch = get_object_or_404(ImportBatch.objects.select_related("vendor", "imported_by"), pk=pk)
    return render(request, "catalog/import_detail.html", {"batch": batch})


@login_required
def template_csv(request: HttpRequest) -> HttpResponse:
    from checkoutclock_importers.vendors.generic import TEMPLATE_COLUMNS, TEMPLATE_EXAMPLE

    response = HttpResponse(
        ",".join(TEMPLATE_COLUMNS) + "\r\n" + ",".join(TEMPLATE_EXAMPLE) + "\r\n",
        content_type="text/csv; charset=utf-8",
    )
    response["Content-Disposition"] = 'attachment; filename="checkoutclock-template.csv"'
    return response

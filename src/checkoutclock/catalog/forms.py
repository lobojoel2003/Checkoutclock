from __future__ import annotations

from django import forms
from django.conf import settings
from django.utils import timezone

from checkoutclock_importers import available_importers


def importer_choices() -> list[tuple[str, str]]:
    choices = [("", "Detect from the file")]
    choices += [(slug, cls.name) for slug, cls in sorted(available_importers().items(), key=lambda kv: kv[1].name)]
    return choices


class ImportForm(forms.Form):
    file = forms.FileField(
        help_text="A license or title report exported from the vendor's admin site: CSV, TSV or XLSX."
    )
    importer = forms.ChoiceField(label="Vendor", required=False, choices=importer_choices)
    as_of = forms.DateField(
        label="Report date",
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}),
        help_text="The day the report was generated. Checkout rates are measured between report dates.",
    )
    date_order = forms.ChoiceField(
        label="Dates written as",
        choices=[("MDY", "Month/Day/Year (US)"), ("DMY", "Day/Month/Year"), ("YMD", "Year-Month-Day")],
        initial="MDY",
    )
    currency = forms.CharField(
        max_length=3,
        required=False,
        help_text="Currency for prices without a symbol. Leave blank for the library default.",
    )

    def clean_file(self):  # type: ignore[no-untyped-def]
        upload = self.cleaned_data["file"]
        limit = settings.CHECKOUTCLOCK_MAX_UPLOAD_MB * 1024 * 1024
        if upload.size > limit:
            raise forms.ValidationError(f"The file is larger than {settings.CHECKOUTCLOCK_MAX_UPLOAD_MB} MB.")
        name = upload.name.lower()
        if not name.endswith((".csv", ".tsv", ".txt", ".xlsx", ".xlsm")):
            raise forms.ValidationError("Upload a .csv, .tsv, .txt or .xlsx export.")
        return upload

    def clean_as_of(self):  # type: ignore[no-untyped-def]
        value = self.cleaned_data.get("as_of")
        if value and value > timezone.localdate():
            raise forms.ValidationError("The report date cannot be in the future.")
        return value

    def clean_currency(self) -> str:
        return (self.cleaned_data.get("currency") or "").strip().upper()

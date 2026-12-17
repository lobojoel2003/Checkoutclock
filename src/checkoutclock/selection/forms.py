from __future__ import annotations

from django import forms

from checkoutclock.catalog.models import Vendor
from checkoutclock.selection.models import Decision


class DecisionForm(forms.ModelForm):
    class Meta:
        model = Decision
        fields = ["action", "quantity", "vendor", "unit_price", "note"]
        widgets = {
            "action": forms.RadioSelect,
            "note": forms.TextInput(attrs={"placeholder": "Optional note for the cart"}),
        }
        labels = {"unit_price": "Unit price", "vendor": "Buy from"}

    def __init__(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        super().__init__(*args, **kwargs)
        self.fields["action"].choices = Decision.Action.choices
        self.fields["vendor"].queryset = Vendor.objects.all()
        self.fields["quantity"].min_value = 1
        self.fields["quantity"].widget.attrs["min"] = 1

    def clean_quantity(self) -> int:
        quantity = self.cleaned_data["quantity"]
        if quantity < 1 or quantity > 999:
            raise forms.ValidationError("Enter a quantity between 1 and 999.")
        return quantity

    def clean_unit_price(self):  # type: ignore[no-untyped-def]
        price = self.cleaned_data.get("unit_price")
        if price is not None and price < 0:
            raise forms.ValidationError("The price cannot be negative.")
        return price

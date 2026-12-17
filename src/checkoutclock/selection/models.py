"""What selectors decide for titles whose licenses are running out."""

from __future__ import annotations

from django.conf import settings
from django.db import models

from checkoutclock.catalog.models import Title, Vendor


class Decision(models.Model):
    class Action(models.TextChoices):
        RENEW = "renew", "Renew"
        PAY_PER_USE = "ppu", "Switch to pay-per-use"
        LET_GO = "let_go", "Let go"

    title = models.OneToOneField(Title, on_delete=models.CASCADE, related_name="decision")
    action = models.CharField(max_length=10, choices=Action.choices)
    vendor = models.ForeignKey(
        Vendor, null=True, blank=True, on_delete=models.SET_NULL, related_name="+", help_text="Where to buy."
    )
    quantity = models.PositiveSmallIntegerField(default=1)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    note = models.CharField(max_length=500, blank=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    decided_at = models.DateTimeField(auto_now=True)
    exported_at = models.DateTimeField(null=True, blank=True, help_text="Last time this line went into a cart export.")

    class Meta:
        ordering = ["-decided_at"]

    def __str__(self) -> str:
        return f"{self.title.title}: {self.get_action_display()}"

    @property
    def line_total(self):  # type: ignore[no-untyped-def]
        if self.unit_price is None or self.action != self.Action.RENEW:
            return None
        return self.unit_price * self.quantity

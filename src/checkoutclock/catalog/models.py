"""Vendors, titles and the licenses a library holds for them, as imported from vendor reports."""

from __future__ import annotations

import datetime as dt

from django.conf import settings
from django.db import models

from checkoutclock_importers import LicenseModel, MediaFormat

KNOWN_VENDORS = {
    "overdrive": ("OverDrive", True),
    "cloudlibrary": ("cloudLibrary", False),
    "boundless": ("Boundless", True),
    "hoopla": ("hoopla", True),
    "palace": ("Palace", False),
    "other": ("Other vendor", False),
}


class Vendor(models.Model):
    slug = models.SlugField(max_length=40, unique=True)
    name = models.CharField(max_length=80)
    offers_pay_per_use = models.BooleanField(
        default=False,
        help_text="The vendor sells pay-per-use (cost per circ) access, so 'switch to pay-per-use' is an option.",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name

    @classmethod
    def for_slug(cls, slug: str) -> Vendor:
        name, ppu = KNOWN_VENDORS.get(slug, (slug.replace("-", " ").title(), False))
        vendor, _ = cls.objects.get_or_create(slug=slug, defaults={"name": name, "offers_pay_per_use": ppu})
        return vendor


class Title(models.Model):
    Format = models.TextChoices("Format", [(f.name, (f.value, f.label)) for f in MediaFormat])

    isbn = models.CharField("ISBN", max_length=13, unique=True)
    title = models.CharField(max_length=500)
    author = models.CharField(max_length=300, blank=True)
    publisher = models.CharField(max_length=300, blank=True)
    media_format = models.CharField("format", max_length=12, choices=Format.choices, default=MediaFormat.EBOOK)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["title"]

    def __str__(self) -> str:
        return f"{self.title} ({self.isbn})"


class ImportBatch(models.Model):
    class Status(models.TextChoices):
        OK = "ok", "Imported"
        PARTIAL = "partial", "Imported with rejected rows"
        FAILED = "failed", "Nothing imported"

    vendor = models.ForeignKey(Vendor, null=True, blank=True, on_delete=models.PROTECT, related_name="imports")
    importer = models.CharField(max_length=40)
    filename = models.CharField(max_length=255)
    sha256 = models.CharField(max_length=64, db_index=True)
    as_of = models.DateField(help_text="The date the report describes.")
    imported_at = models.DateTimeField(auto_now_add=True)
    imported_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OK)
    rows_read = models.PositiveIntegerField(default=0)
    rows_rejected = models.PositiveIntegerField(default=0)
    licenses_created = models.PositiveIntegerField(default=0)
    licenses_updated = models.PositiveIntegerField(default=0)
    titles_created = models.PositiveIntegerField(default=0)
    warnings = models.PositiveIntegerField(default=0)
    issues = models.JSONField(default=list, blank=True)
    columns = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-imported_at", "-id"]
        verbose_name_plural = "import batches"

    def __str__(self) -> str:
        return f"{self.filename} ({self.as_of:%Y-%m-%d})"


class License(models.Model):
    Model = models.TextChoices("Model", [(m.name, (m.value, m.label)) for m in LicenseModel])

    title = models.ForeignKey(Title, on_delete=models.CASCADE, related_name="licenses")
    vendor = models.ForeignKey(Vendor, on_delete=models.PROTECT, related_name="licenses")
    vendor_license_id = models.CharField("vendor license ID", max_length=200)
    vendor_title_id = models.CharField("vendor title ID", max_length=100, blank=True)
    model = models.CharField(max_length=32, choices=Model.choices)
    purchased_on = models.DateField(null=True, blank=True)
    expires_on = models.DateField(null=True, blank=True, help_text="When the license ends by time, if it does.")
    term_months = models.PositiveSmallIntegerField(null=True, blank=True)
    checkouts_allowed = models.PositiveIntegerField(null=True, blank=True)
    checkouts_used = models.PositiveIntegerField(null=True, blank=True, help_text="Blank when the vendor reports none.")
    copies = models.PositiveSmallIntegerField(default=1, help_text="Concurrent users the license allows.")
    price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, help_text="Price per copy.")
    currency = models.CharField(max_length=3, default="USD")
    ppu_price = models.DecimalField(
        "pay-per-use price", max_digits=8, decimal_places=2, null=True, blank=True, help_text="Price per checkout."
    )
    holds = models.PositiveIntegerField(default=0, help_text="Holds on the title at this vendor in the latest report.")
    reported_expired = models.BooleanField(null=True, blank=True)
    ended_on = models.DateField(null=True, blank=True, help_text="First date the license was seen ended.")
    last_seen_on = models.DateField(null=True, blank=True)
    first_batch = models.ForeignKey(ImportBatch, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    last_batch = models.ForeignKey(ImportBatch, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["expires_on", "id"]
        constraints = [
            models.UniqueConstraint(fields=["vendor", "vendor_license_id"], name="unique_license_per_vendor"),
        ]
        indexes = [models.Index(fields=["title", "vendor"]), models.Index(fields=["expires_on"])]

    def __str__(self) -> str:
        return f"{self.title.title} — {self.vendor} {self.get_model_display()}"

    @property
    def license_model(self) -> LicenseModel:
        return LicenseModel(self.model)

    @property
    def checkouts_remaining(self) -> int | None:
        if self.checkouts_allowed is None:
            return None
        return max(self.checkouts_allowed - (self.checkouts_used or 0), 0)

    def is_ended(self, as_of: dt.date) -> bool:
        model = self.license_model
        if not model.is_metered:
            return False
        if self.reported_expired:
            return True
        if model.ends_by_time and self.expires_on and self.expires_on <= as_of:
            return True
        remaining = self.checkouts_remaining
        return bool(model.ends_by_checkouts and remaining is not None and remaining <= 0)


class LicenseSnapshot(models.Model):
    """Checkouts and holds of one license on one report date; the basis of circulation rates."""

    license = models.ForeignKey(License, on_delete=models.CASCADE, related_name="snapshots")
    batch = models.ForeignKey(ImportBatch, on_delete=models.CASCADE, related_name="snapshots")
    as_of = models.DateField()
    checkouts_used = models.PositiveIntegerField(null=True, blank=True)
    holds = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["license", "as_of"]
        constraints = [models.UniqueConstraint(fields=["license", "as_of"], name="one_snapshot_per_day")]

    def __str__(self) -> str:
        return f"{self.license_id} @ {self.as_of}"

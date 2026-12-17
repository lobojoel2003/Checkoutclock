from django.contrib import admin

from checkoutclock.catalog.models import ImportBatch, License, LicenseSnapshot, Title, Vendor


@admin.register(Vendor)
class VendorAdmin(admin.ModelAdmin):
    list_display = ["name", "slug", "offers_pay_per_use"]
    list_editable = ["offers_pay_per_use"]
    search_fields = ["name", "slug"]


class LicenseInline(admin.TabularInline):
    model = License
    extra = 0
    fields = ["vendor", "model", "purchased_on", "expires_on", "checkouts_allowed", "checkouts_used", "copies", "price"]
    show_change_link = True


@admin.register(Title)
class TitleAdmin(admin.ModelAdmin):
    list_display = ["title", "author", "isbn", "media_format"]
    list_filter = ["media_format"]
    search_fields = ["title", "author", "isbn"]
    inlines = [LicenseInline]


@admin.register(License)
class LicenseAdmin(admin.ModelAdmin):
    list_display = [
        "title",
        "vendor",
        "model",
        "purchased_on",
        "expires_on",
        "checkouts_used",
        "checkouts_allowed",
        "price",
    ]
    list_filter = ["vendor", "model", "currency"]
    search_fields = ["title__title", "title__isbn", "vendor_license_id", "vendor_title_id"]
    raw_id_fields = ["title", "first_batch", "last_batch"]
    date_hierarchy = "expires_on"


@admin.register(ImportBatch)
class ImportBatchAdmin(admin.ModelAdmin):
    list_display = [
        "filename",
        "vendor",
        "importer",
        "as_of",
        "status",
        "licenses_created",
        "licenses_updated",
        "rows_rejected",
        "imported_at",
    ]
    list_filter = ["status", "vendor", "importer"]
    readonly_fields = ["sha256", "issues", "columns", "imported_at"]


@admin.register(LicenseSnapshot)
class LicenseSnapshotAdmin(admin.ModelAdmin):
    list_display = ["license", "as_of", "checkouts_used", "holds"]
    raw_id_fields = ["license", "batch"]
    date_hierarchy = "as_of"

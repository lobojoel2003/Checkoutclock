from django.contrib import admin

from checkoutclock.selection.models import Decision


@admin.register(Decision)
class DecisionAdmin(admin.ModelAdmin):
    list_display = ["title", "action", "quantity", "vendor", "unit_price", "decided_by", "decided_at", "exported_at"]
    list_filter = ["action", "vendor"]
    search_fields = ["title__title", "title__isbn", "note"]
    raw_id_fields = ["title"]

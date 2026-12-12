from django.contrib import admin

from .models import Station


@admin.register(Station)
class StationAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ("opis_id", "name", "city", "state", "retail_price", "geocode_source")
    list_filter = ("state", "geocode_source")
    search_fields = ("name", "city", "opis_id")
    ordering = ("state", "city", "name")
    readonly_fields = ("created", "modified")

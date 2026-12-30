from django import forms
from django.contrib import admin

from .models import Location, Warehouse, Stock, StockMove, StockMoveLine

# Register your models here.

@admin.register(Warehouse)
class WarehouseAdmin(admin.ModelAdmin):
    list_display = ("name", "short_code", "location", "city", "zip_code", "state", "country")
    list_filter = ("country", "state")
    search_fields = ("name", "short_code", "city")


class LocationAdminForm(forms.ModelForm):
    class Meta:
        model = Location
        fields = ("name", "short_code", "parent_location")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # the parent can be any location except this one (and the ones under it)
        self.fields["parent_location"].queryset = Location.parent_choices(self.instance)
        self.fields["parent_location"].label_from_instance = lambda obj: obj.display_name


@admin.register(Location)
class LocationAdmin(admin.ModelAdmin):
    form = LocationAdminForm
    list_display = ("display_name", "name", "short_code", "parent_location", "warehouse")
    list_filter = ("warehouse",)
    search_fields = ("display_name", "name", "short_code")
    readonly_fields = ("display_name", "warehouse")


@admin.register(Stock)
class StockAdmin(admin.ModelAdmin):
    list_display = ("location", "product", "quantity", "unit")
    list_filter = ("location__warehouse", "unit")
    search_fields = ("location__display_name", "product__name")
    list_select_related = ("location", "product", "unit")

class StockMoveLineInline(admin.TabularInline):
    model = StockMoveLine
    extra = 0

@admin.register(StockMove)
class StockMoveAdmin(admin.ModelAdmin):
    list_display = ("reference", "move_type", "status", "contact", "origin", "expected_date", "delivery_date")
    list_filter = ("status", "move_type")
    search_fields = ("reference", "origin", "contact__organisation_name")
    readonly_fields = ("reference", "backorder_of", "created_on", "created_by")
    inlines = [StockMoveLineInline]

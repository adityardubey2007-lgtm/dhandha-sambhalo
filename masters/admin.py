from django.contrib import admin

from .models import Country, State

# Register your models here.

@admin.register(Country)
class CountryAdmin(admin.ModelAdmin):
    list_display = ("name", "short_name")
    search_fields = ("name", "short_name")
    ordering = ("name",)


@admin.register(State)
class StateAdmin(admin.ModelAdmin):
    list_display = ("name", "short_name", "country")
    list_filter = ("country",)
    search_fields = ("name", "short_name", "country__name")
    ordering = ("country__name", "name")
    list_select_related = ("country",)

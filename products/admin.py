from django.contrib import admin
from .models import Product, Unit, Tax, ProductCategory, Variant, VariantValue, ProductVariant, ComboItem


# Register your models here.
@admin.register(ProductCategory)
class ProductCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "description")
    search_fields = ("name",)
    ordering = ("name",)

@admin.register(Unit)
class UnitAdmin(admin.ModelAdmin):
    list_display = ("name", "short_code")
    search_fields = ("name", "short_code")
    ordering = ("name",)


@admin.register(Tax)
class TaxAdmin(admin.ModelAdmin):
    list_display = ("name", "rate")
    search_fields = ("name",)
    ordering = ("rate",)

class VariantValueInline(admin.TabularInline):
    model = VariantValue
    extra = 1

@admin.register(Variant)
class VariantAdmin(admin.ModelAdmin):
    list_display = ("name", "product")
    list_filter = ("product",)
    search_fields = ("name", "product__name")
    inlines = [VariantValueInline]
    ordering = ("name",)

class VariantInline(admin.TabularInline):
    model = Variant
    extra = 1

class ComboItemInline(admin.TabularInline):
    model = ComboItem
    fk_name = "combo_product"
    extra = 1

@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("name", "sku", "product_type", "category", "price", "tax", "unit", "stock_quantity", "is_active", "created_on", "has_variants")
    list_filter = ("product_type", "category", "tax", "unit", "is_active")
    search_fields = ("name", "sku", "hsn_code")
    ordering = ("name",)
    inlines = [VariantInline, ComboItemInline]

@admin.register(ProductVariant)
class ProductVariantAdmin(admin.ModelAdmin):
    list_display = ("display_name", "product", "sku", "effective_price", "stock_quantity", "is_active")
    list_filter = ("product", "is_active")
    search_fields = ("product__name", "sku")
    filter_horizontal = ("variant_values",)

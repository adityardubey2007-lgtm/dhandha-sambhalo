from django.contrib import admin
from .models import SaleOrder, SaleOrderLine

class SaleOrderInLine(admin.TabularInline):
    model = SaleOrderLine
    extra = 1
    readonly_fields = ("price_subtotal", "price_total")

# Register your models here.
@admin.register(SaleOrder)
class SaleOrderAdmin(admin.ModelAdmin):
    list_display = (
        "sale_number", "customer", "status", "sale_order_date", "delivery_date",
        "total_base_amount", "total_tax_amount", "total_amount",
        "created_by", "created_on"
    )
    list_filter = ("status", "sale_order_date", "delivery_date")
    search_fields = ("customer__organisation_name", "sale_number")
    readonly_fields = ("sale_number", "total_base_amount", "total_tax_amount", "total_amount", "created_by", "created_on")
    inlines = [SaleOrderInLine]
    actions = ["confirm_orders", "cancel_orders", "reset_to_draft"]

    def save_model(self, request, obj, form, change):
        if not obj.pk and not obj.created_by_id:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)

    @admin.action(description="Confirm selected orders (Quotation -> Sale Order)")
    def confirm_orders(self, request, queryset):
        confirmed = 0
        for order in queryset:
            try:
                order.confirm()
                confirmed += 1
            except Exception as e:
                self.message_user(request, f"{order.sale_number}:{e}", level="error")
        if confirmed:
            self.message_user(request, f"{confirmed} order(s) confirmed.")

    @admin.action(description="Cancel selected orders")
    def cancel_orders(self, request, queryset):
        count = 0
        for order in queryset:
            order.cancel()
            count += 1
        self.message_user(request, f"{count} order(s) cancelled.")

    @admin.action(description="Reset selected orders to Draft")
    def reset_to_draft(self, request, queryset):
        count = 0
        for order in queryset:
            order.reset_to_draft()
            count += 1
        self.message_user(request, f"{count} order(s) reset to draft.")

@admin.register(SaleOrderLine)
class SaleOrderLineAdmin(admin.ModelAdmin):
    list_display = ("sale_order", "product", "quantity", "unit", "rate", "tax", "price_subtotal", "price_total")
    list_filter = ("unit", "tax")
    search_fields = ("product__name", "sale_order__sale_number")
    readonly_fields = ("price_subtotal", "price_total")

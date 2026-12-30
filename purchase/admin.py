from django.contrib import admin

from .models import PurchaseOrder, PurchaseOrderLine, PurchaseRequest, PurchaseRequestLine


# Register your models here.
class PurchaseOrderLineInline(admin.TabularInline):
    model = PurchaseOrderLine
    extra = 1
    readonly_fields = ("price_subtotal", "price_total")


@admin.register(PurchaseOrder)
class PurchaseOrderAdmin(admin.ModelAdmin):
    list_display = (
        "purchase_number", "vendor", "vendor_reference", "status", "order_date", "delivery_date",
        "total_base_amount", "total_tax_amount", "total_amount", "created_by", "created_on",
    )
    list_filter = ("status", "order_date", "delivery_date")
    search_fields = ("vendor__organisation_name", "purchase_number", "vendor_reference")
    readonly_fields = ("purchase_number", "total_base_amount", "total_tax_amount", "total_amount", "created_by", "created_on")
    inlines = [PurchaseOrderLineInline]
    actions = ["confirm_orders", "cancel_orders", "reset_to_draft"]

    def save_model(self, request, obj, form, change):
        if not obj.pk and not obj.created_by_id:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)

    @admin.action(description="Confirm selected orders")
    def confirm_orders(self, request, queryset):
        confirmed = 0
        for order in queryset:
            try:
                order.confirm()
                confirmed += 1
            except Exception as e:
                self.message_user(request, f"{order.purchase_number}: {e}", level="error")
        if confirmed:
            self.message_user(request, f"{confirmed} order(s) confirmed.")

    @admin.action(description="Cancel selected orders")
    def cancel_orders(self, request, queryset):
        for order in queryset:
            order.cancel()
        self.message_user(request, f"{queryset.count()} order(s) cancelled.")

    @admin.action(description="Reset selected orders to Draft")
    def reset_to_draft(self, request, queryset):
        for order in queryset:
            order.reset_to_draft()
        self.message_user(request, f"{queryset.count()} order(s) reset to draft.")


@admin.register(PurchaseOrderLine)
class PurchaseOrderLineAdmin(admin.ModelAdmin):
    list_display = ("purchase_order", "product", "quantity", "unit", "rate", "tax", "price_subtotal", "price_total")
    list_filter = ("unit", "tax")
    search_fields = ("product__name", "purchase_order__purchase_number")
    readonly_fields = ("price_subtotal", "price_total")


class PurchaseRequestLineInline(admin.TabularInline):
    model = PurchaseRequestLine
    extra = 1
    readonly_fields = ("price_subtotal", "price_total", "purchase_order")


@admin.register(PurchaseRequest)
class PurchaseRequestAdmin(admin.ModelAdmin):
    list_display = ("request_number", "product", "quantity", "status", "created_by", "created_on")
    list_filter = ("status", "created_on")
    search_fields = ("request_number", "product__name")
    readonly_fields = ("request_number", "status", "created_by", "created_on")
    inlines = [PurchaseRequestLineInline]

    def save_model(self, request, obj, form, change):
        if not obj.pk and not obj.created_by_id:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        form.instance.recalculate_lines()

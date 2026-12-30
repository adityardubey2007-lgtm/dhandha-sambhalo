from django.db import models
from django.conf import settings
from django.core.exceptions import ValidationError

from contacts.models import Organisation, DeliveryAddress, InvoiceAddress
from products.models import Product, Unit, Tax

import uuid

# Create your models here.
class SaleOrder(models.Model):
    STATUS_CHOICES = [
        ("draft", "Quotation"),
        ("confirm", "Sale Order"),
        ("cancel", "Cancelled"),
    ]
    sale_number = models.CharField(max_length=20, blank=True, unique=True, editable=False)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="draft")
    customer = models.ForeignKey(Organisation, on_delete=models.PROTECT, related_name='sale_orders')
    delivery_address = models.ForeignKey(
        DeliveryAddress,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="sale_orders",
    )
    invoice_address = models.ForeignKey(
        InvoiceAddress,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="sale_orders",
    )
    quotation_date = models.DateField(null=True, blank=True)
    sale_order_date = models.DateField(null=True, blank=True)
    created_on = models.DateField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_sale_orders",
    )
    payment_terms = models.CharField(max_length=200, blank=True)
    delivery_terms = models.CharField(max_length=200, blank=True)
    delivery_date = models.DateField(null=True, blank=True)
    total_base_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0, editable=False)
    total_tax_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0, editable=False)
    total_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0, editable=False)

    class Meta:
        ordering = ["-created_on"]

    @property
    def is_editable(self):
        return self.status == "draft"

    def clean(self):
        super().clean()
        if not self.customer_id:
            return
        stored = {}
        if self.pk:
            stored = SaleOrder.objects.filter(pk=self.pk).values(
                "delivery_address_id", "invoice_address_id"
            ).first() or {}
        errors = {}
        # An address must belong to the order's customer. An address the order
        # already holds is left alone, so unrelated edits are never blocked.
        if (
            self.delivery_address_id
            and self.delivery_address_id != stored.get("delivery_address_id")
            and not self.customer.delivery_addresses.filter(pk=self.delivery_address_id).exists()
        ):
            errors["delivery_address"] = "This delivery address does not belong to the selected customer."
        if (
            self.invoice_address_id
            and self.invoice_address_id != stored.get("invoice_address_id")
            and not self.customer.invoice_addresses.filter(pk=self.invoice_address_id).exists()
        ):
            errors["invoice_address"] = "This invoice address does not belong to the selected customer."
        if errors:
            raise ValidationError(errors)

    def confirm(self):
        if self.status == "cancel":
            raise ValidationError("A cancelled order cannot be confirmed - create a new one instead.")
        if not self.lines.exists():
            raise ValidationError("Cannot confirm an order with no line items.")
        self.status = "confirm"
        self.save(update_fields=["status"])

    def cancel(self):
        self.status = "cancel"
        self.save(update_fields=["status"])

    def reset_to_draft(self):
        self.status = "draft"
        self.save(update_fields=["status"])

    def save(self, *args, **kwargs):
        if self.pk is None and not self.sale_number:
            self.sale_number = "TEMP"

        is_new = self.pk is None

        super().save(*args, **kwargs)

        if is_new:
            self.sale_number = f"SO-{self.pk:05d}"
            super().save(update_fields=["sale_number"])

    def recalculate_totals(self):
        aggregate = self.lines.aggregate(
            base=models.Sum("price_subtotal"),
            total=models.Sum("price_total")
        )
        base = aggregate["base"] or 0
        total = aggregate["total"] or 0
        SaleOrder.objects.filter(pk=self.pk).update(
            total_base_amount=base,
            total_tax_amount=total - base,
            total_amount=total
        )
        self.total_base_amount = base
        self.total_tax_amount = total - base
        self.total_amount = total

    def __str__(self):
        return f"{self.sale_number or 'SO-(unsaved)'} - {self.customer.display_name}"

class SaleOrderLine(models.Model):
    sale_order = models.ForeignKey(SaleOrder, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="sale_order_lines")
    description = models.TextField(blank=True)
    quantity = models.DecimalField(max_digits=10, decimal_places=2, default=1)
    unit = models.ForeignKey(Unit, on_delete=models.PROTECT, related_name="sale_order_lines")
    tax = models.ForeignKey(Tax, on_delete=models.PROTECT, related_name="sale_order_lines")
    rate = models.DecimalField(max_digits=10, decimal_places=2)
    price_subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=0, editable=False)
    price_total = models.DecimalField(max_digits=12, decimal_places=2, default=0, editable=False)

    class Meta:
        ordering = ["id"]

    def clean(self):
        if self.quantity is not None and self.quantity <= 0:
            raise ValidationError({"quantity": "Quantity must be greater than 0."})
        if self.rate is not None and self.rate < 0:
            raise ValidationError({"rate": "Rate cannot be negative."})
        if self.sale_order_id and not self.sale_order.is_editable:
            raise ValidationError("Cannot add or change line items once the order is confirmed or cancelled.")

    def save(self, *args, **kwargs):
        quantity = self.quantity or 0
        rate = self.rate or 0
        tax_rate = self.tax.rate if self.tax_id else 0

        self.price_subtotal = quantity * rate
        tax_amount = (self.price_subtotal * tax_rate) / 100
        self.price_total = self.price_subtotal + tax_amount
        super().save(*args, **kwargs)
        self.sale_order.recalculate_totals()

    def delete(self, *args, **kwargs):
        sale_order = self.sale_order
        super().delete(*args, **kwargs)
        sale_order.recalculate_totals()

    def __str__(self):
        return f"{self.sale_order}-{self.product.name}"

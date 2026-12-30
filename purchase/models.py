import uuid
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models,transaction

from contacts.models import Organisation, InvoiceAddress
from products.models import Product, ProductVariant, Unit, Tax

# Create your models here.
TWO_PLACES = Decimal("0.01")

def _money(value):
    return Decimal(value).quantize(TWO_PLACES)

def _temp_number():
    return f"temp-{uuid.uuid4().hex[:12]}"


class PurchaseOrder(models.Model):
    STATUS_CHOICES = [
        ("draft", "Draft"),
        ("confirm", "Confirmed"),
        ("cancel", "Cancelled"),
    ]

    purchase_number = models.CharField(max_length=20, blank=True, unique=True, editable=False)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="draft")
    vendor = models.ForeignKey(Organisation, on_delete=models.PROTECT, related_name="purchase_orders")
    vendor_reference = models.CharField(max_length=200, blank=True)
    bill_address = models.ForeignKey(InvoiceAddress, on_delete=models.SET_NULL, null=True, blank=True, related_name="purchase_orders")
    order_date = models.DateField(null=True, blank=True)
    delivery_date = models.DateField(null=True, blank=True)
    payment_terms = models.CharField(max_length=200, blank=True)
    delivery_terms = models.CharField(max_length=200, blank=True)
    created_on = models.DateField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_purchase_orders",
    )
    total_base_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0, editable=False)
    total_tax_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0, editable=False)
    total_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0, editable=False)

    class Meta:
        ordering = ["-created_on", "-id"]

    @property
    def is_editable(self):
        return self.status in ["draft"]

    def clean(self):
        super().clean()
        if not (self.vendor_id and self.bill_address_id):
            return
        stored = None
        if self.pk:
            stored = PurchaseOrder.objects.filter(pk=self.pk).values_list("bill_address_id", flat=True).first()
        # The bill address must be one of the vendor's invoice addresses. An address the
        # order already holds is left alone so unrelated edits are never blocked.
        if (
            self.bill_address_id != stored
            and not self.vendor.invoice_addresses.filter(pk=self.bill_address_id).exists()
        ):
            raise ValidationError({"bill_address": "This bill address does not belong to the selected vendor."})

    def confirm(self):
        if self.status == "cancel":
            raise ValidationError("A cancelled order cannot be confirmed - reset it to draft first.")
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
        is_new = self.pk is None
        if is_new and not self.purchase_number:
            self.purchase_number = _temp_number()
        super().save(*args, **kwargs)
        if is_new:
            self.purchase_number = f"PO-{self.pk:05d}"
            super().save(update_fields=["purchase_number"])

    def recalculate_totals(self):
        aggregate = self.lines.aggregate(
            base=models.Sum("price_subtotal"),
            total=models.Sum("price_total"),
        )
        base = aggregate["base"] or 0
        total = aggregate["total"] or 0
        PurchaseOrder.objects.filter(pk=self.pk).update(
            total_base_amount=base,
            total_tax_amount=total - base,
            total_amount=total,
        )
        self.total_base_amount = base
        self.total_tax_amount = total - base
        self.total_amount = total

    def __str__(self):
        return f"{self.purchase_number or 'PO-(unsaved)'} - {self.vendor.display_name}"


class PurchaseOrderLine(models.Model):
    purchase_order = models.ForeignKey(PurchaseOrder, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="purchase_order_lines")
    description = models.TextField(blank=True)
    quantity = models.DecimalField(max_digits=10, decimal_places=2, default=1)
    unit = models.ForeignKey(Unit, on_delete=models.PROTECT, related_name="purchase_order_lines")
    tax = models.ForeignKey(Tax, on_delete=models.PROTECT, related_name="purchase_order_lines")
    rate = models.DecimalField(max_digits=10, decimal_places=2)
    price_subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=0, editable=False)
    price_total = models.DecimalField(max_digits=12, decimal_places=2, default=0, editable=False)
    # set when the line was created by confirming a purchase request line
    purchase_request = models.ForeignKey(
        "PurchaseRequest",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="order_lines",
    )

    class Meta:
        ordering = ["id"]

    def clean(self):
        if self.quantity is not None and self.quantity <= 0:
            raise ValidationError({"quantity": "Quantity must be greater than 0."})
        if self.rate is not None and self.rate < 0:
            raise ValidationError({"rate": "Rate cannot be negative."})
        if self.purchase_order_id and not self.purchase_order.is_editable:
            raise ValidationError("Cannot add or change line items once the order is confirmed or cancelled.")

    def save(self, *args, **kwargs):
        quantity = self.quantity or 0
        rate = self.rate or 0
        tax_rate = self.tax.rate if self.tax_id else 0
        self.price_subtotal = _money(quantity * rate)
        self.price_total = _money(self.price_subtotal + (self.price_subtotal * tax_rate) / 100)
        super().save(*args, **kwargs)
        self.purchase_order.recalculate_totals()

    def delete(self, *args, **kwargs):
        purchase_order = self.purchase_order
        super().delete(*args, **kwargs)
        purchase_order.recalculate_totals()

    def __str__(self):
        return f"{self.purchase_order}-{self.product.name}"

class PurchaseRequest(models.Model):
    STATUS_CHOICES = [
        ("draft", "Draft"),
        ("confirm", "Confirmed"),
    ]
    request_number = models.CharField(max_length=20, blank=True, unique=True, editable=False)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="draft")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="purchase_requests")
    quantity = models.DecimalField(max_digits=10, decimal_places=2, default=1)
    created_on = models.DateField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_purchase_requests",
    )

    class Meta:
        ordering = ["-created_on", "-id"]

    @property
    def is_editable(self):
        return self.status == "draft"

    def clean(self):
        if self.quantity is not None and self.quantity <= 0:
            raise ValidationError({"quantity": "Quantity must be greater than 0."})

    def save(self, *args, **kwargs):
        is_new = self.pk is None
        if is_new and not self.request_number:
            self.request_number = _temp_number()
        super().save(*args, **kwargs)
        if is_new:
            self.request_number = f"PR-{self.pk:05d}"
            super().save(update_fields=["request_number"])

    def recalculate_lines(self):
        """The quotes' prices depend on the requested quantity - refresh them."""
        for line in self.lines.all():
            line.save()

    def __str__(self):
        return f"{self.request_number or 'PR-(unsaved)'} - {self.product.name}"


class PurchaseRequestLine(models.Model):
    """One vendor's quote for the requested product. Confirming a quote turns it
    into a line on a purchase order and locks the whole request."""

    purchase_request = models.ForeignKey(PurchaseRequest, on_delete=models.CASCADE, related_name="lines")
    vendor = models.ForeignKey(Organisation, on_delete=models.PROTECT, related_name="purchase_request_lines")
    delivery_date = models.DateField(null=True, blank=True)
    delivery_terms = models.CharField(max_length=200, blank=True)
    payment_terms = models.CharField(max_length=200, blank=True)
    rate = models.DecimalField(max_digits=10, decimal_places=2)
    tax = models.ForeignKey(Tax, on_delete=models.PROTECT, related_name="purchase_request_lines")
    price_subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=0, editable=False)
    price_total = models.DecimalField(max_digits=12, decimal_places=2, default=0, editable=False)
    # the purchase order this quote was confirmed into
    purchase_order = models.ForeignKey(
        PurchaseOrder,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        editable=False,
        related_name="request_lines",
    )

    class Meta:
        ordering = ["id"]

    @property
    def is_confirmed(self):
        return self.purchase_order_id is not None

    def clean(self):
        if self.rate is not None and self.rate < 0:
            raise ValidationError({"rate": "Rate cannot be negative."})
        if self.purchase_request_id and not self.purchase_request.is_editable and not self.is_confirmed:
            raise ValidationError("Cannot add or change quotes once the purchase request is confirmed.")

    def save(self, *args, **kwargs):
        quantity = self.purchase_request.quantity or 0
        rate = self.rate or 0
        tax_rate = self.tax.rate if self.tax_id else 0
        self.price_subtotal = _money(quantity * rate)
        self.price_total = _money(self.price_subtotal + (self.price_subtotal * tax_rate) / 100)
        super().save(*args, **kwargs)

    def confirm(self, user=None):
        """Turn this quote into a purchase order line.

        If the vendor already has a purchase order in draft, the product, quantity,
        rate and tax are added to it as a new line; otherwise a new purchase order is
        created for the vendor. Either way the request becomes confirmed, which locks
        every other quote on it.

        Returns (purchase_order, created) where `created` says if a new order was made.
        """
        with transaction.atomic():
            request = PurchaseRequest.objects.select_for_update().select_related("product").get(
                pk=self.purchase_request_id
            )
            if request.status != "draft":
                raise ValidationError("This purchase request is already confirmed.")
            if not request.product.unit_id:
                raise ValidationError("The product has no unit set - set one before confirming.")

            order = (
                PurchaseOrder.objects.select_for_update()
                .filter(vendor_id=self.vendor_id, status="draft")
                .order_by("-id")
                .first()
            )
            created = order is None
            if created:
                order = PurchaseOrder.objects.create(
                    vendor_id=self.vendor_id,
                    created_by=user,
                    delivery_date=self.delivery_date,
                    delivery_terms=self.delivery_terms,
                    payment_terms=self.payment_terms,
                )

            PurchaseOrderLine.objects.create(
                purchase_order=order,
                product=request.product,
                quantity=request.quantity,
                unit_id=request.product.unit_id,
                tax_id=self.tax_id,
                rate=self.rate,
                purchase_request=request,
            )

            self.purchase_order = order
            self.save(update_fields=["purchase_order"])
            request.status = "confirm"
            request.save(update_fields=["status"])
            return order, created

    def __str__(self):
        return f"{self.purchase_request} - {self.vendor.display_name}"


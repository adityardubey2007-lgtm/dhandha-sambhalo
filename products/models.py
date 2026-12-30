from django.db import models
from django.core.exceptions import ValidationError


# Create your models here.
class ProductCategory(models.Model):
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)

    class Meta:
        verbose_name_plural = "Product Categories"
        ordering = ["name"]

    def __str__(self):
        return self.name

class Unit(models.Model):
    """A unit of measurement a product can be sold in - e.g. Pieces, Kilogram."""

    name = models.CharField(max_length=50, unique=True)
    short_code = models.CharField(max_length=10, unique=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.short_code})"


class Tax(models.Model):
    """A tax slab a product can be assigned - e.g. GST 18%."""

    name = models.CharField(max_length=50, unique=True)
    rate = models.DecimalField(max_digits=5, decimal_places=2)

    class Meta:
        ordering = ["rate"]

    def clean(self):
        if self.rate is not None and self.rate < 0:
            raise ValidationError({"rate": "Tax rate cannot be negative."})

    def __str__(self):
        return f"{self.name} ({self.rate}%)"


class Product(models.Model):

    PRODUCT_TYPE_CHOICES = [
        ("goods", "Goods"),
        ("service", "Service"),
        ("combo", "Combo"),
    ]

    name = models.CharField(max_length=200)
    sku = models.CharField(max_length=50, unique=True, blank=True, null=True)
    hsn_code = models.CharField(max_length=10, blank=True)
    category = models.ForeignKey(
        ProductCategory,
        on_delete=models.PROTECT,
        related_name="products",
    )
    # category = models.CharField(max_length=100, blank=True)
    product_type = models.CharField(max_length=20, choices=PRODUCT_TYPE_CHOICES, default="goods")

    unit = models.ForeignKey(
        Unit,
        on_delete=models.PROTECT,
        related_name="products",
    )
    tax = models.ForeignKey(
        Tax,
        on_delete=models.PROTECT,
        related_name="products",
    )

    description = models.TextField(blank=True)
    image = models.ImageField(upload_to="products/", blank=True, null=True)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    stock_quantity = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_on = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def clean(self):
        if self.price is not None and self.price < 0:
            raise ValidationError({"price": "Price cannot be negative."})

    @property
    def price_with_tax(self):
        tax_amount = (self.price * self.tax.rate) / 100
        return self.price + tax_amount

    @property
    def has_variants(self):
        return self.variants.exists()

    @property
    def combo_items_total(self):
        if self.product_type != "combo":
            return None
        total = 0
        for item in self.combo_items.select_related("item_product__tax"):
            total += item.item_product.price_with_tax * item.quantity
        return total

    def save(self, *args, **kwargs):
        # Normalize "" -> None so the unique constraint on sku behaves as
        # "unique when provided" instead of "only one product can ever skip it"
        # (same reasoning as gstin/pan/cin/llpin on Organisation).
        # SET stock_quantity to 0 for services since they don't have stock.
        if self.sku == "":
            self.sku = None
        if self.product_type == "service":
            self.stock_quantity = 0
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name

class ComboItem(models.Model):
    combo_product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="combo_items",
        limit_choices_to={"product_type": "combo"},
    )
    item_product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="combo_item_of",
        limit_choices_to=models.Q(product_type="combo")
    )
    quantity = models.PositiveIntegerField(default=1)

    class Meta:
        unique_together = ("combo_product", "item_product")
        ordering = ["id"]

    def clean(self):
        if self.combo_product_id and self.combo_product.product_type != "combo":
            raise ValidationError({"combo_product": "Combo items can only be added to combo products."})
        if self.item_product_id and self.item_product.product_type == "combo":
            raise ValidationError({"item_product": "Combo items cannot be other combo products."})
        if self.combo_product_id and self.item_product_id and self.combo_product_id == self.item_product_id:
            raise ValidationError({"item_product": "A combo product cannot include itself as an item."})

    @property
    def line_total(self):
        return self.item_product.price_with_tax * self.quantity

    def __str__(self):
        return f"{self.combo_product.name} - {self.item_product.name} x {self.quantity}"

class Variant(models.Model):
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="variants",
    )
    name = models.CharField(max_length=100)

    class Meta:
        unique_together = ("product", "name")
        ordering = ["id"]

    def clean(self):
        if self.product_id and self.product.product_type == "service":
            raise ValidationError({"product": "Variants cannot be added to service products."})
        if self.product_id and self.product.product_type == "combo":
            raise ValidationError({"product": "Variants cannot be added to combo products."})

    def __str__(self):
        return f"{self.product.name} - {self.name}"

class VariantValue(models.Model):
    variant = models.ForeignKey(
        Variant,
        on_delete=models.CASCADE,
        related_name="values",
    )
    value = models.CharField(max_length=100)

    class Meta:
        unique_together = ("variant", "value")
        ordering = ["id"]

    def __str__(self):
        return f"{self.variant.name}: {self.value}"

class ProductVariant(models.Model):
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="product_variants",
    )
    variant_values = models.ManyToManyField(
        VariantValue,
        related_name="product_variants",
    )
    sku = models.CharField(max_length=50, unique=True, blank=True, null=True)
    price = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True,
        help_text="Leave blank to use the base product's price.",
    )
    stock_quantity = models.PositiveIntegerField(default=0)
    image = models.ImageField(upload_to="product_variants/", blank=True, null=True)
    is_active = models.BooleanField(default=True)
    created_on = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]

    def clean(self):
        if self.price is not None and self.price < 0:
            raise ValidationError({"price": "Price cannot be negative."})

    @property
    def effective_price(self):
        return self.price if self.price is not None else self.product.price

    def display_name(self):
        if not self.pk:
            return self.product.name
        values = " ".join(v.value for v in self.variant_values.select_related("variant").order_by("variant__id"))
        return f"{self.product.name} {values}".strip()

    def save(self, *args, **kwargs):
        # Normalize "" -> None so the unique constraint on sku behaves as
        # "unique when provided" instead of "only one product can ever skip it"
        # (same reasoning as gstin/pan/cin/llpin on Organisation).
        if self.sku == "":
            self.sku = None
        super().save(*args, **kwargs)

    def __str__(self):
       return self.display_name

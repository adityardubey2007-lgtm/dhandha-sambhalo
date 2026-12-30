import datetime
import uuid

from decimal import Decimal
from django.apps import apps
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import Sum

from masters.models import Country, State
from products.models import Product, Unit
from contacts.models import Organisation

# Create your models here.

# The location that every new warehouse gets automatically

SALE_APP_LABEL = "sale"
PURCHASE_APP_LABEL = "purchase"

MAIN_LOCATION_NAME = "Stock"
MAIN_LOCATION_SHORT_CODE = "ST"


def _check_short_code(value):
    value = (value or "").strip()
    if "/" in value:
        raise ValidationError("A short code cannot contain '/'.")


class Warehouse(models.Model):
    name = models.CharField(max_length=150)
    short_code = models.CharField(max_length=20, unique=True)
    location = models.CharField(max_length=255, blank=True)
    city = models.CharField(max_length=100)
    zip_code = models.CharField(max_length=10)
    state = models.ForeignKey(State, on_delete=models.PROTECT, related_name="warehouses")
    country = models.ForeignKey(Country, on_delete=models.PROTECT, related_name="warehouses")
    created_on = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._original_short_code = self.short_code

    def clean(self):
        super().clean()
        try:
            _check_short_code(self.short_code)
        except ValidationError as e:
            raise ValidationError({"short_code": e.messages})

    @property
    def main_location(self):
        """The warehouse's own top-level location (WH / ST)."""
        return self.locations.filter(parent_location__isnull=True).first()

    def save(self, *args, **kwargs):
        self.short_code = (self.short_code or "").strip()
        is_new = self._state.adding
        with transaction.atomic():
            super().save(*args, **kwargs)
            if is_new:
                # every warehouse starts with one fixed location: "<warehouse code> / ST"
                Location.objects.create(
                    warehouse=self,
                    name=MAIN_LOCATION_NAME,
                    short_code=MAIN_LOCATION_SHORT_CODE,
                )
            elif self.short_code != self._original_short_code:
                # the warehouse code is the first part of every location's display name
                for root in self.locations.filter(parent_location__isnull=True):
                    root.save()
        self._original_short_code = self.short_code

    def __str__(self):
        return f"{self.name} ({self.short_code})"


class Location(models.Model):
    """A place inside a warehouse. Locations form a tree: each one sits under a parent
    location, and the display name is the parent's display name + this short code,
    e.g. WH / ST  ->  WH / ST / A  ->  WH / ST / A / 101."""

    name = models.CharField(max_length=100)
    short_code = models.CharField(max_length=20)
    parent_location = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="children",
    )
    # worked out from the parent chain (the warehouse's main location sets it directly)
    warehouse = models.ForeignKey(
        Warehouse,
        on_delete=models.CASCADE,
        editable=False,
        related_name="locations",
    )
    display_name = models.CharField(max_length=255, unique=True, editable=False)

    class Meta:
        ordering = ["display_name"]

    # ---- tree helpers ----------------------------------------------------

    def descendant_ids(self):
        """ids of every location below this one."""
        found, frontier = [], [self.pk] if self.pk else []
        while frontier:
            children = list(
                Location.objects.filter(parent_location_id__in=frontier).values_list("pk", flat=True)
            )
            found.extend(children)
            frontier = children
        return found

    @classmethod
    def parent_choices(cls, location=None):
        """Locations that can be picked as a parent: all of them, except the location
        itself and everything under it (which would make a loop)."""
        queryset = cls.objects.select_related("warehouse")
        if location is not None and location.pk:
            queryset = queryset.exclude(pk__in=[location.pk] + location.descendant_ids())
        return queryset.order_by("display_name")

    @property
    def is_main_location(self):
        return self.parent_location_id is None

    def _build_display_name(self):
        if self.parent_location_id:
            return f"{self.parent_location.display_name} / {self.short_code}"
        return f"{self.warehouse.short_code} / {self.short_code}"

    # ---- validation ------------------------------------------------------

    def clean(self):
        super().clean()
        errors = {}

        try:
            _check_short_code(self.short_code)
        except ValidationError as e:
            errors["short_code"] = e.messages

        stored_parent = None
        if self.pk:
            stored_parent = Location.objects.filter(pk=self.pk).values_list("parent_location_id", flat=True).first()

        if self.parent_location_id:
            if self.pk and self.parent_location_id in [self.pk] + self.descendant_ids():
                errors["parent_location"] = "A location cannot be placed under itself or under one of its own sub-locations."
            elif self.pk and stored_parent is None:
                errors["parent_location"] = "A warehouse's main location cannot be moved under another location."
        elif not self.pk and not self.warehouse_id:
            errors["parent_location"] = "Select a parent location."

        if not errors and (self.short_code or "").strip():
            if self.parent_location_id or self.warehouse_id:
                same_path = Location.objects.filter(display_name=self._build_display_name())
                if self.pk:
                    same_path = same_path.exclude(pk=self.pk)
                if same_path.exists():
                    errors["short_code"] = "A location with this short code already exists under that parent."

        if errors:
            raise ValidationError(errors)

    # ---- saving ----------------------------------------------------------

    def save(self, *args, **kwargs):
        self.short_code = (self.short_code or "").strip()
        if self.parent_location_id:
            self.warehouse = self.parent_location.warehouse
        self.display_name = self._build_display_name()
        with transaction.atomic():
            super().save(*args, **kwargs)
            # a changed short code / parent changes every display name underneath
            for child in self.children.all():
                child.save()

    def __str__(self):
        return self.display_name


class Stock(models.Model):
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="stock")
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="stock")
    quantity = models.DecimalField(max_digits=20, decimal_places=4,default=0)
    unit = models.ForeignKey(Unit, on_delete=models.PROTECT, related_name="stocks")

    class Meta:
        ordering = ["location__display_name","product__name"]
        verbose_name = "Stock"
        verbose_name_plural = "Stock"
        constraints = [
            models.UniqueConstraint(
                fields=["product", "location", "unit"],
                name="inventory_stock_one_row_per_location_product_uom"
            )
        ]

    def clean(self):
        super().clean()
        errors = {}
        if self.quantity is not None and self.quantity < 0:
            errors["quantity"] = "Quantity cannot be negative."
        if not self.unit_id and self.product_id and not self.product.unit_id:
            errors["unit"] = "Product has no unit of measure, please select a unit."
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        if self.product_id and not self.unit_id:
            self.unit_id = self.product.unit_id
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.product.name} - {self.location.display_name} - {self.quantity} {self.unit.short_code}"

def _plain(value):
    """120.5000 -> '120.5', 10.0000 -> '10'"""
    return format(Decimal(value).normalize(), "f")

def done_quantity(field, order_line, exclude_move=None):
    rows = StockMoveLine.objects.filter(**{field: order_line}, stock_move__status="done")
    if exclude_move is not None:
        rows = rows.exclude(stock_move=exclude_move)
    return rows.aggregate(total=Sum("quantity"))["total"] or Decimal("0")

def planned_quantity(field, order_line, exclude_move=None):
    rows = StockMoveLine.objects.filter(**{field: order_line}, stock_move__status="draft")
    if exclude_move is not None:
        rows = rows.exclude(stock_move=exclude_move)
    return rows.aggregate(total=Sum("demand"))["total"] or Decimal("0")

def delivered_quantity(sale_order_line, exclude_move=None):
    """How much of a sale order line has already gone out in validated deliveries."""
    rows = StockMoveLine.objects.filter(sale_order_line=sale_order_line, stock_move__status="done")
    if exclude_move is not None:
        rows = rows.exclude(stock_move=exclude_move)
    return rows.aggregate(total=Sum("quantity"))["total"] or Decimal("0")

def reserved_quantity(sale_order_line, exclude_move=None):
    rows = StockMoveLine.objects.filter(sale_order_line=sale_order_line, stock_move__status="draft")
    if exclude_move is not None:
        rows = rows.exclude(stock_move=exclude_move)
    return rows.aggregate(total=Sum("demand"))["total"] or Decimal("0")

class StockMove(models.Model):

    MOVE_TYPE_CHOICES = [
        ("outward", "Outward"),
        ("outward_return", "Outward Return"),
        ("inward", "Inward"),
        ("inward_return", "Inward Return"),
        ("internal", "Internal"),
        ("internal_return", "Internal Return"),
        ("dropship", "Dropship"),
        ("dropship_return", "Dropship Return"),
    ]

    STATUS_CHOICES = [
        ("draft", "Draft"),
        ("done", "Done"),
        ("cancel", "Cancelled"),
    ]

    reference = models.CharField(max_length=20, blank=True, unique=True, editable=False)
    move_type = models.CharField(max_length=20, choices=MOVE_TYPE_CHOICES, default="outward")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="draft")
    contact = models.ForeignKey(Organisation, on_delete=models.PROTECT, null=True, blank=True, related_name="stock_moves")
    sale_order = models.ForeignKey(f"{SALE_APP_LABEL}.SaleOrder", on_delete=models.PROTECT, null=True, blank=True, related_name="stock_moves")
    purchase_order = models.ForeignKey(f"{PURCHASE_APP_LABEL}.PurchaseOrder", on_delete=models.PROTECT, null=True, blank=True, related_name="stock_moves")
    origin = models.CharField(max_length=100, blank=True)
    expected_date = models.DateField(null=True, blank=True)
    delivery_date = models.DateField(null=True, blank=True)
    backorder_of = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, editable=False, related_name="backorders")
    created_on = models.DateField(auto_now_add=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="created_stock_moves")

    class Meta:
        ordering = ["-id"]

    @property
    def is_editable(self):
        return self.status == "draft"

    def save(self, *args, **kwargs):
        is_new = self.pk is None
        if is_new and not self.reference:
            self.reference = f"TMP-{uuid.uuid4().hex[:12]}"
        super().save(*args, **kwargs)
        if is_new:
            self.reference = f"SM-{self.pk:05d}"
            super().save(update_fields=["reference"])

    @classmethod
    def create_from_sale_order(cls, sale_order, user=None):
        if sale_order.status != "confirm":
            raise ValidationError("Only a confirmed sale order can be delivered.")
        with transaction.atomic():
            todo = []
            for sol in sale_order.lines.select_related("product", "unit"):
                remaining = Decimal(sol.quantity) - done_quantity("sale_order_line", sol) - planned_quantity("sale_order_line", sol)
                # remaining = Decimal(sol.quantity) - delivered_quantity(sol) - reserved_quantity(sol)
                if remaining > 0:
                    todo.append((sol, remaining))
            if not todo:
                raise ValidationError("Nothing is left to deliver on this sale order.")

            move = cls.objects.create(
                move_type="outward",
                contact=sale_order.customer,
                sale_order=sale_order,
                origin=sale_order.sale_number,
                expected_date=sale_order.delivery_date,
                created_by=user,
            )
            for sol, remaining in todo:
                StockMoveLine.objects.create(
                    stock_move=move,
                    product=sol.product,
                    sale_order_line=sol,
                    unit=sol.unit,
                    demand=remaining,
                    quantity=0,
                )
        return move

    @classmethod
    def create_from_purchase_order(cls, purchase_order, user=None):
        if purchase_order.status != "confirm":
            raise ValidationError("Only a confirmed purchase order can be received.")
        with transaction.atomic():
            todo = []
            for pol in purchase_order.lines.select_related("product", "unit"):
                remaining = Decimal(pol.quantity) - done_quantity("purchase_order_line", pol) - planned_quantity("purchase_order_line", pol)
                if remaining > 0:
                    todo.append((pol, remaining))
            if not todo:
                raise ValidationError("Nothing is left to receive on this purchase order.")

            move = cls.objects.create(
                move_type="inward",
                contact=purchase_order.vendor,
                purchase_order=purchase_order,
                origin=purchase_order.purchase_number,
                expected_date=purchase_order.delivery_date,
                created_by=user,
            )
            for pol, remaining in todo:
                StockMoveLine.objects.create(
                    stock_move=move,
                    product=pol.product,
                    purchase_order_line=pol,
                    unit=pol.unit,
                    demand=remaining,
                    quantity=0,
                )
        return move

    @property
    def order_reference(self):
        return self.sale_order or self.purchase_order

    def check_validation(self):
        errors, short_lines = [], []
        if self.status != "draft":
            errors.append("This delivery is already done or cancelled.")
        if self.move_type not in ("outward", "inward"):
            errors.append("Only Outward and Inward moves can be validated for now.")
        inward = self.move_type == "inward"
        if inward and self.sale_order_id:
            errors.append("Inward deliveries cannot be linked to sale orders.")
        if not inward and self.purchase_order_id:
            errors.append("This move came from a purchase order, so it must stay Inward.")
        # if self.move_type != "outward":
        #     errors.append("Only Outward deliveries can be validated for now.")
        if self.sale_order_id and self.sale_order.status != "confirm":
            errors.append(f"Sale order {self.sale_order.sale_number} is not confirmed.")
        if self.purchase_order_id and self.purchase_order.status != "confirm":
            errors.append(f"Purchase order {self.purchase_order.purchase_number} is not confirmed.")

        source_field = "purchase_order_line" if inward else "sale_order_line"

        lines = list(self.lines.select_related("product", "unit", "sale_order_line").prefetch_related("locations"))
        if not lines:
            errors.append("This delivery has no lines.")
        total = Decimal("0")
        for line in lines:
            name = line.product.name
            if line.quantity > line.demand:
                errors.append(
                    f"{name}: quantity {_plain(line.quantity)} is greater than demand {_plain(line.demand)}."
                )
            order_line = getattr(line, source_field)
            if order_line is not None and line.quantity > 0:
                done = done_quantity(source_field, order_line, exclude_move=self)
                if done + line.quantity > order_line.quantity:
                    word = "received" if inward else "delivered"
                    errors.append(
                        f"{name}: {_plain(line.quantity)} would be more than the order quantity "
                        f"({_plain(order_line.quantity)} ordered, {_plain(done)} already {word})."
                    )
                if line.quantity > 0:
                    chosen = len(line.locations.all())
                    if chosen == 0:
                        errors.append(
                            f"{name}: select the location to put it in." if inward
                            else f"{name}: select at least one location to take it from."
                        )
                    elif inward and chosen > 1:
                        errors.append(f"{name}: select only one location to receive it into.")
            if line.quantity < line.demand:
                short_lines.append(line)
            total += line.quantity
        if lines and total == 0:
            errors.append("Enter the quantity to move for at least one product.")
        return errors, short_lines

    def validate(self, choice="close"):
        if choice not in ("close", "open"):
            raise ValueError("choice must be 'close' or 'open'")
        with transaction.atomic():
            move = StockMove.objects.select_for_update().get(pk=self.pk)
            errors, short_lines = move.check_validation()
            if errors:
                raise ValidationError(errors)
            for line in move.lines.prefetch_related("locations").select_related("product", "unit"):
                if line.quantity > 0:
                    if move.move_type == "inward":
                        line.put_into_stock()
                    else:
                        line.take_from_stock()
            backorder = move._create_backorder(short_lines) if (short_lines and choice == "open") else None
            move.status = "done"
            move.delivery_date = move.delivery_date or datetime.date.today()
            move.save(update_fields=["status", "delivery_date"])
        self.refresh_from_db()
        return backorder
        #             line.take_from_stock()
        #     backorder = move._create_backorder(short_lines) if (short_lines and choice == "open") else None
        #     move.status = "done"
        #     move.delivery_date = move.delivery_date or datetime.date.today()
        #     move.save(update_fields=["status", "delivery_date"])
        # self.refresh_from_db()
        # return backorder

    def _create_backorder(self, short_lines):
        backorder = StockMove.objects.create(
            move_type=self.move_type,
            contact=self.contact,
            sale_order=self.sale_order,
            purchase_order=self.purchase_order,
            origin=self.origin,
            expected_date=self.expected_date,
            backorder_of=self,
            created_by=self.created_by,
        )
        for line in short_lines:
            new_line = StockMoveLine.objects.create(
                stock_move=backorder,
                product=line.product,
                sale_order_line=line.sale_order_line,
                purchase_order_line=line.purchase_order_line,
                unit=line.unit,
                demand=line.demand - line.quantity,
                quantity=0,
            )
            new_line.locations.set(line.locations.all())
        return backorder

    def cancel(self):
        if self.status != "draft":
            raise ValidationError("Only a draft delivery can be cancelled.")
        self.status = "cancel"
        self.save(update_fields=["status"])

    def __str__(self):
        return self.reference or "SM-(unsaved)"

class StockMoveLine(models.Model):
    stock_move = models.ForeignKey(StockMove, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="stock_move_lines")
    sale_order_line = models.ForeignKey(f"{SALE_APP_LABEL}.SaleOrderLine", on_delete=models.PROTECT, null=True, blank=True, related_name="move_lines")
    purchase_order_line = models.ForeignKey(f"{PURCHASE_APP_LABEL}.PurchaseOrderLine", on_delete=models.PROTECT, null=True, blank=True, related_name="move_lines")
    unit = models.ForeignKey(Unit, on_delete=models.PROTECT, related_name="stock_move_lines")
    demand = models.DecimalField(max_digits=20, decimal_places=4, default=0)
    quantity = models.DecimalField(max_digits=20, decimal_places=4, default=0)
    locations = models.ManyToManyField(Location, blank=True, related_name="stock_move_lines")

    class Meta:
        ordering = ["id"]

    @property
    def remaining(self):
        return self.demand - self.quantity

    def clean(self):
        super().clean()
        if self.quantity is not None and self.quantity < 0:
            raise ValidationError({"quantity": "Quantity cannot be negative."})

    def take_from_stock(self):
        locations = list(self.locations.all())
        rows = list(
            Stock.objects.select_for_update()
            .filter(product=self.product, unit=self.unit, location__in=locations)
            .order_by("location__display_name")
        )
        available = sum((row.quantity for row in rows), Decimal("0"))
        if available < self.quantity:
            raise ValidationError(
                f"Not enough stock for {self.product.name}: {_plain(self.quantity)} {self.unit.short_code} needed, "
                f"only {_plain(available)} {self.unit.short_code} in the selected locations."
            )
        left = self.quantity
        for row in rows:
            take = min(row.quantity, left)
            if take > 0:
                row.quantity -= take
                row.save(update_fields=["quantity"])
                left -= take
            if left <= 0:
                break
    def put_into_stock(self):
        location = self.locations.get()
        row, created = Stock.objects.select_for_update().get_or_create(
            product=self.product,
            location=location,
            unit=self.unit,
            defaults={"quantity": self.quantity},
        )
        if not created:
            row.quantity += self.quantity
            row.save(update_fields=["quantity"])

    def __str__(self):
        return f"{self.stock_move} - {self.product.name}"

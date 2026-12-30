import itertools
from decimal import Decimal, InvalidOperation

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction, IntegrityError

from .models import Product, Unit, Tax, ProductCategory, Variant, VariantValue, ProductVariant, ComboItem


# Create your views here.
def is_manager(user):
    return user.is_authenticated and user.groups.filter(name="Manager").exists()

def can_manage_login(user):
    """Same rule as the contacts app: only a superuser or a Manager sees the
    'Users' / 'Create Manager' nav links."""
    return user.is_authenticated and (user.is_superuser or is_manager(user))

def _parse_price_and_stock(request, price_field="price", stock_field="stock_quantity", price_required=True):
    price_raw = request.POST.get(price_field, "")
    if not price_raw.strip():
        if price_required:
            return None, None, "Please enter a price."
        price = None
    else:
        try:
            price = Decimal(price_raw)
        except InvalidOperation:
            return None, None, "Please enter a valid price."
        if price < 0:
            return None, None, "Price cannot be negative."

    try:
        stock_quantity = int(request.POST.get("stock_field") or 0)
    except ValueError:
        return None, None, "Please enter a valid whole number for stock quantity."

    if stock_quantity < 0:
        return None, None, "Stock quantity cannot be negative."

    return price, stock_quantity, None

def _generate_product_variants(product):
    variants = list(product.variants.prefetch_related("values"))
    if not variants:
        return 0
    value_lists = [list(variant.values.all()) for variant in variants]
    if any(not values for values in value_lists):
        return 0

    existing_combinations = []
    for pv in product.product_variants.prefetch_related("variant_values"):
        existing_combinations.append(frozenset(pv.variant_values.values_list("id", flat=True)))

    created_count = 0
    for combo in itertools.product(*value_lists):
        combo_ids = frozenset(v.id for v in combo)
        if combo_ids in existing_combinations:
            continue
        pv = ProductVariant.objects.create(product=product)
        pv.variant_values.set(combo)
        existing_combinations.append(combo_ids)
        created_count += 1
    return created_count

@login_required(login_url="login")
def products_list_page(request):
    products = Product.objects.select_related("unit", "tax").all()
    return render(request, "products_list.html", {"products": products, "can_manage_login": can_manage_login(request.user)})

@login_required(login_url="login")
def products_create_page(request):
    units = Unit.objects.all()
    taxes = Tax.objects.all()
    categories = ProductCategory.objects.all()
    product_types = Product.PRODUCT_TYPE_CHOICES

    if request.method == "POST":
        unit_id = request.POST.get("unit")
        tax_id = request.POST.get("tax")
        category_id = request.POST.get("category")

        if not unit_id or not tax_id or not category_id:
            messages.error(request, "Please select a unit, a tax slab and a category.")
            return redirect("products_create")

        unit = get_object_or_404(Unit, pk=unit_id)
        tax = get_object_or_404(Tax, pk=tax_id)
        category = get_object_or_404(ProductCategory, pk=category_id)
        product_type = request.POST.get("product_type")

        if product_type not in dict(Product.PRODUCT_TYPE_CHOICES):
            messages.error(request, "Please select a valid product type.")
            return redirect("products_create")

        price, stock_quantity, error = _parse_price_and_stock(request)
        if error:
            messages.error(request, error)
            return redirect("products_create")

        sku = request.POST.get("sku") or None
        image = request.POST.get("image")

        try:
            with transaction.atomic():
                product = Product.objects.create(
                    name=request.POST.get("name"),
                    sku=sku,
                    hsn_code=request.POST.get("hsn_code"),
                    category=category,
                    unit=unit,
                    tax=tax,
                    description=request.POST.get("description"),
                    image=image,
                    price=price,
                    stock_quantity=stock_quantity,
                    is_active=request.POST.get("is_active") == "on",
                )
        except IntegrityError:
            messages.error(request, "That SKU is already used by another product.")
            return redirect("products_create")

        messages.success(request, f"Product '{product.name}' created successfully.")
        return redirect("products-detail-page", pk=product.pk)

    return render(request, "products_create.html", {"units": units, "taxes": taxes, "categories": categories, "product_types": product_types, "can_manage_login": can_manage_login(request.user)})

@login_required(login_url="login")
def products_detail_page(request, pk):
    product = get_object_or_404(Product, pk=pk)
    units = Unit.objects.all()
    taxes = Tax.objects.all()
    categories = ProductCategory.objects.all()
    product_types = Product.PRODUCT_TYPE_CHOICES

    if request.method == "POST":
        unit_id = request.POST.get("unit")
        tax_id = request.POST.get("tax")
        category_id = request.POST.get("category")

        if not unit_id or not tax_id or not category_id:
            messages.error(request, "Please select a unit, a tax slab and a category.")
            return redirect("products-detail-page", pk=product.pk)

        product_type = request.POST.get("product_type")
        if product_type not in dict(Product.PRODUCT_TYPE_CHOICES):
            messages.error(request, "Please select a valid product type.")
            return redirect("products-detail-page", pk=product.pk)

        price, stock_quantity, error = _parse_price_and_stock(request)
        if error:
            messages.error(request, error)
            return redirect("products-detail-page", pk=product.pk)

        product.name = request.POST.get("name")
        product.sku = request.POST.get("sku") or None
        product.hsn_code = request.POST.get("hsn_code")
        product.product_type = product_type
        product.category = get_object_or_404(ProductCategory, pk=category_id)
        product.unit = get_object_or_404(Unit, pk=unit_id)
        product.tax = get_object_or_404(Tax, pk=tax_id)
        product.description = request.POST.get("description")
        product.price = price
        product.stock_quantity = stock_quantity
        product.is_active = request.POST.get("is_active") == "on"

        image = request.FILES.get("image")
        if image:
            product.image = image

        try:
            with transaction.atomic():
                product.save()
        except IntegrityError:
            messages.error(request, "That SKU is already used by another product.")
            return redirect("products-detail-page", pk=product.pk)

        messages.success(request, "Product updated successfully.")
        return redirect("products-detail-page", pk=product.pk)

    return render(request, "products_detail.html", {
        "product": product,
        "units": units,
        "taxes": taxes,
        "categories": categories,
        "product_types": product_types,
        "variants": product.variants.prefetch_related("values"),
        "product_variants": product.product_variants.prefetch_related("variant_values"),
        "combo_items": product.combo_items.select_related("item_product").all() if product.product_type == "combo" else None,
        "can_manage_login": can_manage_login(request.user)})

# ---------------------------------------------------------------------------
# Variants: attribute types + values, and generating the actual combinations
# ---------------------------------------------------------------------------

@login_required(login_url="login")
def product_variant_add_page(request, product_pk):
    product = get_object_or_404(Product, pk=product_pk)

    if request.method == "POST":
        name = (request.POST.get("name") or "").strip()
        values_raw = request.POST.get("values") or ""
        values = [v.strip() for v in values_raw.split(",") if v.strip()]

        if not name or not values:
            messages.error(request, "Please enter a variant name (e.g. Color) and at least one value.")
            return redirect("product-variant-add", product_pk=product.pk)

        try:
            with transaction.atomic():
                variant, _ = Variant.objects.get_or_create(product=product, name=name)
                for value in values:
                    VariantValue.objects.get_or_create(variant=variant, value=value)
        except IntegrityError:
            messages.error(request, "Could not save this variant.")
            return redirect("product-variant-add", product_pk=product.pk)

        messages.success(request, f"Variant '{name}' added with {len(values)} value(s).")
        return redirect("products-detail-page", pk=product.pk)

    return render(request, "product_variant_add.html", {"product": product})

@login_required(login_url="login")
def product_variant_generate(request, product_pk):
    product = get_object_or_404(Product, pk=product_pk)

    if request.method != "POST":
        return redirect("products-detail-page", pk=product.pk)

    if not product.variants.exists():
        messages.error(request, "Add at least one variant (e.g. Model, Color) before generating combinations.")
        return redirect("products-detail-page", pk=product.pk)

    created_count = _generate_product_variants(product)
    if created_count:
        messages.success(request, f"{created_count} product variant(s) generated.")
    else:
        messages.info(request, "No new combinations to generate - they may already exist.")

    return redirect("products-detail-page", pk=product.pk)

@login_required(login_url="login")
def product_variant_detail_page(request, pk):
    product_variant = get_object_or_404(ProductVariant, pk=pk)

    if request.method == "POST":
        price, stock_quantity, error = _parse_price_and_stock(request, price_required=False)
        if error:
            messages.error(request, error)
            return redirect("product-variant-detail-page", pk=product_variant.pk)

        product_variant.sku = request.POST.get("sku") or None
        product_variant.price = price
        product_variant.stock_quantity = stock_quantity
        product_variant.is_active = request.POST.get("is_active") == "on"

        image = request.FILES.get("image")
        if image:
            product_variant.image = image

        try:
            with transaction.atomic():
                product_variant.save()
        except IntegrityError:
            messages.error(request, "That SKU is already used by another product variant.")
            return redirect("product-variant-detail-page", pk=product_variant.pk)

        messages.success(request, "Product variant updated successfully.")
        return redirect("product-variant-detail-page", pk=product_variant.pk)

    return render(request, "product_variant_detail.html", {
        "product_variant": product_variant,
        "can_manage_login": can_manage_login(request.user),
    })

# ---------------------------------------------------------------------------
# Combo Items
# ---------------------------------------------------------------------------

@login_required(login_url="login")
def combo_item_add_page(request, combo_pk):
    combo_product = get_object_or_404(Product, pk=combo_pk)
    if combo_product.product_type != "combo":
        messages.error(request, "This product is not a combo product.")
        return redirect("products-detail-page", pk=combo_product.pk)
    available_products = Product.objects.exclude(product_type="combo").exclude(pk=combo_product.pk).filter(is_active=True)
    if request.method == "POST":
        item_product_id = request.POST.get("item_product")
        if not item_product_id:
            messages.error(request, "Please select a product to add to the combo.")
            return redirect("combo-item-add", combo_pk=combo_product.pk)
        item_product = get_object_or_404(Product, pk=item_product_id)
        if item_product.product_type == "combo":
            messages.error(request, "Cannot add a combo product to another combo.")
            return redirect("combo-item-add", combo_pk=combo_product.pk)
        if item_product.pk == combo_product.pk:
            messages.error(request, "Cannot add the combo product itself as an item.")
            return redirect("combo-item-add", combo_pk=combo_product.pk)

        try:
            quantity = int(request.POST.get("quantity", 1))
            if quantity < 1:
                raise ValueError
        except ValueError:
            messages.error(request, "Quantity must be a positive integer.")
            return redirect("combo-item-add", combo_pk=combo_product.pk)

        try:
            with transaction.atomic():
                combo_item, created = ComboItem.objects.get_or_create(
                    combo_product=combo_product,
                    item_product=item_product,
                    defaults={"quantity": quantity}
                )
                if not created:
                    combo_item.quantity = quantity
                    combo_item.save()
        except IntegrityError:
            messages.error(request, "Could not add this product to the combo.")
            return redirect("combo-item-add", combo_pk=combo_product.pk)

        messages.success(request, f"Product '{item_product.name}' added to combo '{combo_product.name}' with quantity {quantity}.")
        return redirect("products-detail-page", pk=combo_product.pk)

    return render(request, "combo_item_add.html", {
        "combo_product": combo_product,
        "available_products": available_products,
        "can_manage_login": can_manage_login(request.user)
    })

@login_required(login_url="login")
def combo_item_remove(request, combo_pk, item_pk):
    combo_item = get_object_or_404(ComboItem, pk=item_pk)
    combo_product_pk = combo_item.combo_product.pk

    if request.method == "POST":
        combo_item.delete()
        messages.success(request, "Combo item removed successfully.")
    return redirect("products-detail-page", pk=combo_product_pk)

# ---------------------------------------------------------------------------
# Units
# ---------------------------------------------------------------------------

@login_required(login_url="login")
def unit_list_page(request):
    units = Unit.objects.all()
    return render(request, "unit_list.html", {"units": units, "can_manage_login": can_manage_login(request.user)})

@login_required(login_url="login")
def unit_create_page(request):
    if request.method == "POST":
        name = (request.POST.get("name") or "").strip()
        short_code = (request.POST.get("short_code") or "").strip()
        if not name or not short_code:
            messages.error(request, "Please enter a unit name and a short code.")
            return redirect("unit_create")

        try:
            with transaction.atomic():
                unit = Unit.objects.create(name=name, short_code=short_code)
        except IntegrityError:
            messages.error(request, "A unit with that name or a short code already exists.")
            return redirect("unit_create")

        messages.success(request, f"Unit '{unit.name}' created successfully.")
        return redirect("unit-list")

    return render(request, "unit_create.html", {"can_manage_login": can_manage_login(request.user)})

@login_required(login_url="login")
def unit_detail_page(request, pk):
    unit = get_object_or_404(Unit, pk=pk)

    if request.method == "POST":
        name = (request.POST.get("name") or "").strip()
        short_code = (request.POST.get("short_code") or "").strip()
        if not name or not short_code:
            messages.error(request, "Please enter a unit name and a short code.")
            return redirect("unit_detail", pk=unit.pk)

        unit.name = name
        unit.short_code = short_code

        try:
            with transaction.atomic():
                unit.save()
        except IntegrityError:
            messages.error(request, "A unit with that name or a short code already exists.")
            return redirect("unit_detail", pk=unit.pk)

        messages.success(request, f"Unit '{unit.name}' updated successfully.")
        return redirect("unit_list")

    return render(request, "unit_detail.html", {"unit": unit, "can_manage_login": can_manage_login(request.user)})

# ---------------------------------------------------------------------------
# TAX Slabs
# ---------------------------------------------------------------------------
@login_required(login_url="login")
def tax_list_page(request):
    taxes = Tax.objects.all()
    return render(request, "tax_list.html", {"taxes": taxes, "can_manage_login": can_manage_login(request.user)})

@login_required(login_url="login")
def tax_create_page(request):
    if request.method == "POST":
        name = (request.POST.get("name") or "").strip()
        rate_raw = request.POST.get("rate", "")

        if not name or not rate_raw:
            messages.error(request, "Please enter a tax name and a rate.")
            return redirect("tax_create")

        try:
            rate = Decimal(rate_raw)
        except InvalidOperation:
            messages.error(request, "Please enter a valid tax rate.")
            return redirect("tax_create")

        if rate < 0:
            messages.error(request, "Tax rate cannot be negative.")
            return redirect("tax_create")

        try:
            with transaction.atomic():
                tax = Tax.objects.create(name=name, rate=rate)
        except IntegrityError:
            messages.error(request, "A tax with that name already exists.")
            return redirect("tax_create")

        messages.success(request, f"Tax '{tax.name}' created successfully.")
        return redirect("tax-list")
    return render(request, "tax_create.html", {"can_manage_login": can_manage_login(request.user)})

@login_required(login_url="login")
def tax_detail_page(request, pk):
    tax = get_object_or_404(Tax, pk=pk)

    if request.method == "POST":
        name = (request.POST.get("name") or "").strip()
        rate_raw = request.POST.get("rate", "")

        if not name or not rate_raw:
            messages.error(request, "Please enter a tax name and a rate.")
            return redirect("tax-detail-page", pk=tax.pk)

        try:
            rate = Decimal(rate_raw)
        except InvalidOperation:
            messages.error(request, "Please enter a valid tax rate.")
            return redirect("tax-detail-page", pk=tax.pk)

        if rate < 0:
            messages.error(request, "Tax rate cannot be negative.")
            return redirect("tax-detail-page", pk=tax.pk)

        tax.name = name
        tax.rate = rate

        try:
            with transaction.atomic():
                tax.save()
        except IntegrityError:
            messages.error(request, "A tax with that name already exists.")
            return redirect("tax-detail-page", pk=tax.pk)

        messages.success(request, f"Tax '{tax.name}' updated successfully.")
        return redirect("tax-detail-page", pk=tax.pk)

    return render(request, "tax_detail.html", {"tax": tax, "can_manage_login": can_manage_login(request.user)})

# ---------------------------------------------------------------------------
# Product Category
# ---------------------------------------------------------------------------
@login_required(login_url="login")
def category_list_page(request):
    categories = ProductCategory.objects.all()
    return render(request, "category_list.html", {"categories": categories, "can_manage_login": can_manage_login(request.user)})

@login_required(login_url="login")
def category_create_page(request):
    if request.method == "POST":
        name = (request.POST.get("name") or "").strip()
        if not name:
            messages.error(request, "Please enter a category name.")
            return redirect("category_create")

        try:
            with transaction.atomic():
                category = ProductCategory.objects.create(name=name, description=request.POST.get("description", ""))
        except IntegrityError:
            messages.error(request, "A category with that name already exists.")
            return redirect("category_create")

        messages.success(request, f"Category '{category.name}' created successfully.")
        return redirect("category-list")
    return render(request, "category_create.html", {"can_manage_login": can_manage_login(request.user)})

@login_required(login_url="login")
def category_detail_page(request, pk):
    category = get_object_or_404(ProductCategory, pk=pk)

    if request.method == "POST":
        name = (request.POST.get("name") or "").strip()
        if not name:
            messages.error(request, "Please enter a category name.")
            return redirect("category_detail", pk=category.pk)

        category.name = name
        category.description = request.POST.get("description", "")

        try:
            with transaction.atomic():
                category.save()
        except IntegrityError:
            messages.error(request, "A category with that name already exists.")
            return redirect("category_detail", pk=category.pk)

        messages.success(request, f"Category '{category.name}' updated successfully.")
        return redirect("category_list")

    return render(request, "category_detail.html", {"category": category, "can_manage_login": can_manage_login(request.user)})

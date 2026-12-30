import json
import datetime

from decimal import Decimal, InvalidOperation

from django.apps import apps
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from masters.models import Country, State
from products.models import Product, Unit
from .models import Location, Warehouse, Stock, StockMove, StockMoveLine, _plain, SALE_APP_LABEL, PURCHASE_APP_LABEL

# Create your views here.

def _can_manage_login(user):
    return user.is_authenticated and (user.is_superuser or user.groups.filter(name="Manager").exists())

def _deny(request, redirect_name):
    messages.error(request, "You don't have permission to change warehouses or locations.")
    return redirect(redirect_name)

def _stock_error_text(exc):
    if hasattr(exc, "message_dict"):
        return " ".join(
            message
            for errors in exc.message_dict.values()
            for message in errors
        )
    return " ".join(exc.messages)

def _stock_form_data(stock=None):
    return {
        "id": stock.pk if stock else "",
        "product": str(stock.product_id) if stock else "",
        "location": str(stock.location_id) if stock else "",
        "quantity": str(stock.quantity) if stock else "0",
        "unit": str(stock.unit_id) if stock else "",
    }

def _error_text(exc):
    if hasattr(exc, "message_dict"):
        return " ".join(" ".join(v) for v in exc.message_dict.values())
    return " ".join(exc.messages)


# ---------------------------------------------------------------------------
# Warehouses
# ---------------------------------------------------------------------------

@login_required(login_url="login")
def warehouses_list_page(request):
    warehouses = (
        Warehouse.objects.select_related("state", "country")
        .annotate(location_count=Count("locations"))
        .order_by("name")
    )
    return render(request, "warehouses_list.html", {
        "warehouses": warehouses,
        "can_manage": _can_manage_login(request.user),
        "can_manage_login": _can_manage_login(request.user),
    })


@login_required(login_url="login")
def warehouse_form_page(request, pk=None):
    """Create (pk is None) or edit a warehouse."""
    if not _can_manage_login(request.user):
        return _deny(request, "warehouses-list")

    warehouse = get_object_or_404(Warehouse.objects.select_related("state", "country"), pk=pk) if pk else None
    form = {
        "name": warehouse.name if warehouse else "",
        "short_code": warehouse.short_code if warehouse else "",
        "location": warehouse.location if warehouse else "",
        "city": warehouse.city if warehouse else "",
        "zip_code": warehouse.zip_code if warehouse else "",
        "state": str(warehouse.state_id) if warehouse else "",
        "country": str(warehouse.country_id) if warehouse else "",
    }

    if request.method == "POST":
        form = {k: request.POST.get(k, "").strip() for k in form}
        error = None
        if not all(form[k] for k in ("name", "short_code", "city", "zip_code", "state", "country")):
            error = "Name, short code, city, ZIP, state and country are all required."
        elif not State.objects.filter(pk=form["state"] if form["state"].isdigit() else 0).exists() or \
                not Country.objects.filter(pk=form["country"] if form["country"].isdigit() else 0).exists():
            error = "Please select a valid state and country."

        if not error:
            target = warehouse or Warehouse()
            target.name = form["name"]
            target.short_code = form["short_code"]
            target.location = form["location"]
            target.city = form["city"]
            target.zip_code = form["zip_code"]
            target.state_id = form["state"]
            target.country_id = form["country"]
            try:
                target.full_clean()
                with transaction.atomic():
                    target.save()
            except ValidationError as e:
                error = _error_text(e)
            except IntegrityError:
                error = "Could not save: that short code is already used by another warehouse."
            else:
                if warehouse is None:
                    messages.success(
                        request,
                        f"Warehouse '{target.name}' created with its main location {target.main_location.display_name}.",
                    )
                else:
                    messages.success(request, f"Warehouse '{target.name}' updated.")
                return redirect("warehouses-list")
        messages.error(request, error)

    return render(request, "warehouse_form.html", {
        "warehouse": warehouse,
        "form": form,
        "states": State.objects.order_by("name"),
        "countries": Country.objects.order_by("name"),
        "can_manage_login": _can_manage_login(request.user),
    })


# ---------------------------------------------------------------------------
# Locations
# ---------------------------------------------------------------------------

@login_required(login_url="login")
def locations_list_page(request):
    locations = Location.objects.select_related("warehouse", "parent_location")
    selected_warehouse = request.GET.get("warehouse", "")
    if selected_warehouse.isdigit():
        locations = locations.filter(warehouse_id=selected_warehouse)
    return render(request, "locations_list.html", {
        "locations": locations,
        "warehouses": Warehouse.objects.order_by("name"),
        "selected_warehouse": selected_warehouse,
        "can_manage": _can_manage_login(request.user),
        "can_manage_login": _can_manage_login(request.user),
    })


@login_required(login_url="login")
def location_form_page(request, pk=None):
    """Create (pk is None) or edit a location."""
    if not _can_manage_login(request.user):
        return _deny(request, "locations-list")

    location = get_object_or_404(Location.objects.select_related("warehouse", "parent_location"), pk=pk) if pk else None
    form = {
        "name": location.name if location else "",
        "short_code": location.short_code if location else "",
        "parent_location": str(location.parent_location_id or "") if location else request.GET.get("parent", ""),
    }

    if request.method == "POST":
        form = {
            "name": request.POST.get("name", "").strip(),
            "short_code": request.POST.get("short_code", "").strip(),
            "parent_location": request.POST.get("parent_location", "") if not (location and location.is_main_location) else "",
        }
        error = None
        if not form["name"] or not form["short_code"]:
            error = "Name and short code are both required."
        elif form["parent_location"] and not Location.parent_choices(location).filter(
            pk=form["parent_location"] if form["parent_location"].isdigit() else 0
        ).exists():
            error = "Please select a valid parent location (a location cannot be its own parent)."
        elif not form["parent_location"] and not (location and location.is_main_location):
            error = "Please select a parent location."

        if not error:
            target = location or Location()
            target.name = form["name"]
            target.short_code = form["short_code"]
            if not (location and location.is_main_location):
                target.parent_location_id = form["parent_location"] or None
            try:
                target.full_clean(exclude=["display_name", "warehouse"])
                with transaction.atomic():
                    target.save()
            except ValidationError as e:
                error = _error_text(e)
            except IntegrityError:
                error = "Could not save: a location with this path already exists."
            else:
                messages.success(request, f"Location '{target.display_name}' saved.")
                return redirect("locations-list")
        messages.error(request, error)

    return render(request, "location_form.html", {
        "location": location,
        "form": form,
        "parents": Location.parent_choices(location),
        "can_manage_login": _can_manage_login(request.user),
    })

def _save_stock_data(data):
    stock_id = data.get("id")

    if stock_id:
        if not str(stock_id).isdigit():
            raise ValueError("Invalid stock ID.")

        stock = Stock.objects.select_for_update().get(pk=stock_id)
    else:
        stock = Stock()

    product_id = str(data.get("product", "")).strip()
    location_id = str(data.get("location", "")).strip()
    unit_id = str(data.get("unit", "")).strip()
    quantity_value = str(data.get("quantity", "")).strip()

    if not product_id.isdigit():
        raise ValueError("Please select a valid product.")

    if not location_id.isdigit():
        raise ValueError("Please select a valid location.")

    if not unit_id.isdigit():
        raise ValueError("Please select a valid unit.")

    try:
        product = Product.objects.get(pk=product_id)
        location = Location.objects.get(pk=location_id)
        unit = Unit.objects.get(pk=unit_id)
    except (Product.DoesNotExist, Location.DoesNotExist, Unit.DoesNotExist):
        raise ValueError("Selected product, location or unit does not exist.")

    try:
        quantity = Decimal(quantity_value)
    except (InvalidOperation, ValueError):
        raise ValueError("Please enter a valid quantity.")

    if not quantity.is_finite() or quantity < 0:
        raise ValueError("Quantity cannot be negative.")

    stock.product = product
    stock.location = location
    stock.unit = unit
    stock.quantity = quantity

    stock.full_clean()
    stock.save()

    return stock

def _plain_number(value):
    return format(Decimal(value).normalize(), "f")

@login_required(login_url="login")
def stock_list_page(request):
    stocks = Stock.objects.select_related(
        "product", "location", "unit"
    ).order_by(
        "location__display_name",
        "product__name",
    )

    if request.method == "GET":
        return render(request, "stock_list.html", {
            "stocks": stocks,
            "products": Product.objects.order_by("name"),
            "locations": Location.objects.order_by("display_name"),
            "units": Unit.objects.order_by("name"),
            "can_manage_login": _can_manage_login(request.user),
        })

    if not _can_manage_login(request.user):
        messages.error(request, "You don't have permission to change stock.")
        return redirect("stock-list")

    action = request.POST.get("action", "").strip()
    reason = request.POST.get("reason", "").strip()

    if action not in ("apply", "apply_all", "delete"):
        messages.error(request, "Invalid stock action.")
        return redirect("stock-list")

    if not reason:
        messages.error(request, "Reason is required.")
        return redirect("stock-list")

    try:
        payload = json.loads(request.POST.get("payload", "{}"))
    except (json.JSONDecodeError, TypeError):
        messages.error(request, "Invalid stock data.")
        return redirect("stock-list")

    try:
        if action == "apply":
            if not isinstance(payload, dict):
                raise ValueError("Invalid stock row.")

            with transaction.atomic():
                stock = _save_stock_data(payload)

            messages.success(
                request,
                f"Stock for '{stock.product.name}' applied successfully."
            )

        elif action == "apply_all":
            if not isinstance(payload, list) or not payload:
                raise ValueError("No changed stock rows were submitted.")

            if any(not isinstance(row, dict) for row in payload):
                raise ValueError("Invalid stock row data.")

            with transaction.atomic():
                saved_count = 0

                for row in payload:
                    _save_stock_data(row)
                    saved_count += 1

            messages.success(
                request,
                f"{saved_count} stock row(s) applied successfully."
            )

        elif action == "delete":
            if not isinstance(payload, dict):
                raise ValueError("Invalid stock record.")

            stock_id = str(payload.get("id", ""))

            if not stock_id.isdigit():
                raise ValueError("Invalid stock ID.")

            with transaction.atomic():
                stock = Stock.objects.select_for_update().get(pk=stock_id)
                product_name = stock.product.name
                stock.delete()

            messages.success(
                request,
                f"Stock for '{product_name}' deleted successfully."
            )

    except Stock.DoesNotExist:
        messages.error(request, "Stock record was not found.")

    except (ValueError, ValidationError, IntegrityError) as exc:
        if isinstance(exc, ValidationError):
            error = _stock_error_text(exc)
        else:
            error = str(exc) or "Unable to save stock."

        messages.error(request, error)

    return redirect("stock-list")

@login_required(login_url="login")
def stock_moves_list_page(request):
    moves = StockMove.objects.select_related("contact", "sale_order")
    selected_status = request.GET.get("status", "")
    selected_type = request.GET.get("move_type", "")
    if selected_status in dict(StockMove.STATUS_CHOICES):
        moves = moves.filter(status=selected_status)
    if selected_type in dict(StockMove.MOVE_TYPE_CHOICES):
        moves = moves.filter(move_type=selected_type)
    return render(request, "stock_moves_list.html", {
        "moves": moves,
        "status_choices": StockMove.STATUS_CHOICES,
        "type_choices": StockMove.MOVE_TYPE_CHOICES,
        "selected_status": selected_status,
        "selected_type": selected_type,
        "can_manage_login": _can_manage_login(request.user),
    })

@require_POST
@login_required(login_url="login")
def stock_move_create_from_sale_order(request, sale_order_pk):
    """The "Create Delivery" button on a sale order."""
    sale_order = get_object_or_404(apps.get_model(SALE_APP_LABEL, "SaleOrder"), pk=sale_order_pk)
    try:
        move = StockMove.create_from_sale_order(sale_order, user=request.user)
    except ValidationError as e:
        open_move = sale_order.stock_moves.filter(status="draft").first()
        if open_move:
            messages.error(
                request,
                f"{_error_text(e)} Delivery {open_move.reference} is already open for this order - finish it first.",
            )
            return redirect("stock-move-detail-page", pk=open_move.pk)
        messages.error(request, _error_text(e))
        return redirect("sale-order-detail-page", pk=sale_order.pk)
    messages.success(request, f"Delivery {move.reference} created from {sale_order.sale_number}.")
    return redirect("stock-move-detail-page", pk=move.pk)

@require_POST
@login_required(login_url="login")
def stock_move_create_from_purchase_order(request, purchase_order_pk):
    purchase_order = get_object_or_404(apps.get_model(PURCHASE_APP_LABEL, "PurchaseOrder"), pk=purchase_order_pk)
    try:
        move = StockMove.create_from_purchase_order(purchase_order, user=request.user)
    except ValidationError as e:
        open_move = purchase_order.stock_moves.filter(status="draft").first()
        if open_move:
            messages.error(
                request,
                f"{_error_text(e)} Receipt {open_move.reference} is already open for this order - finish it first.",
            )
            return redirect("stock-move-detail-page", pk=open_move.pk)
        messages.error(request, _error_text(e))
        return redirect("purchase-order-detail-page", pk=purchase_order.pk)
    messages.success(request, f"Receipt {move.reference} created from {purchase_order.purchase_number}.")
    return redirect("stock-move-detail-page", pk=move.pk)

def _save_move_form(request, move):
    """Save the delivery date, move type and each line's quantity and locations from the form.
    All or nothing. Returns an error message, or None when saved."""
    move_type = request.POST.get("move_type", move.move_type)
    if move_type not in dict(StockMove.MOVE_TYPE_CHOICES):
        return "Please select a valid move type."

    delivery_date = None
    raw_date = request.POST.get("delivery_date", "").strip()
    if raw_date:
        try:
            delivery_date = datetime.date.fromisoformat(raw_date)
        except ValueError:
            return "Please enter a valid delivery date."

    valid_locations = set(str(pk) for pk in Location.objects.values_list("pk", flat=True))
    parsed = []
    for line in move.lines.select_related("product"):
        name = line.product.name
        raw = request.POST.get(f"quantity_{line.pk}", "").strip() or "0"
        try:
            quantity = Decimal(raw)
            if not quantity.is_finite():
                raise InvalidOperation
        except InvalidOperation:
            return f"{name}: please enter a valid quantity."
        if quantity < 0:
            return f"{name}: quantity cannot be negative."
        if quantity.as_tuple().exponent < -4:
            return f"{name}: quantity can have at most 4 decimal places."
        if quantity > line.demand:
            return f"{name}: quantity {_plain(quantity)} is greater than demand {_plain(line.demand)}."
        location_ids = request.POST.getlist(f"locations_{line.pk}")
        if any(pk not in valid_locations for pk in location_ids):
            return f"{name}: please select valid locations."
        if move_type == "inward" and len(location_ids) > 1:
            return f"{name}: a receipt goes into one location - please select only one."
        parsed.append((line, quantity, location_ids))

    with transaction.atomic():
        move.move_type = move_type
        move.delivery_date = delivery_date
        move.save(update_fields=["move_type", "delivery_date"])
        for line, quantity, location_ids in parsed:
            line.quantity = quantity
            line.save(update_fields=["quantity"])
            line.locations.set(location_ids)
    return None

def _move_lines_for_form(move):
    """The move's lines, each with the locations that hold stock of its product (and unit)."""
    lines = list(move.lines.select_related("product", "unit", "sale_order_line", "purchase_order_line").prefetch_related("locations"))
    inward = move.move_type == "inward"
    all_locations = list(Location.objects.order_by("display_name")) if inward else []
    for line in lines:
        selected = {loc.pk: loc for loc in line.locations.all()}
        stocked = Stock.objects.filter(
            product=line.product, unit=line.unit, quantity__gt=0
        ).select_related("location").order_by("location__display_name")
        if inward:
            on_hand = {s.location_id: _plain(s.quantity) for s in stocked}
            options = [
                {"pk": loc.pk, "name": loc.display_name, "available": on_hand.get(loc.pk, "0")}
                for loc in all_locations
            ]
        else:
            options = [
                {"pk": s.location_id, "name": s.location.display_name, "available": _plain(s.quantity)}
                for s in stocked
            ]
            listed = {o["pk"] for o in options}
            for pk, loc in selected.items():
                if pk not in listed:
                    options.append({"pk": pk, "name": loc.display_name, "available": "0"})
        line.location_options = options
        line.selected_ids = set(selected)
        line.selected_id = next(iter(selected), None)
        line.demand_text = _plain(line.demand)
        line.quantity_text = _plain(line.quantity)
    return lines

@login_required(login_url="login")
def stock_move_detail_page(request, pk):
    move = get_object_or_404(
        StockMove.objects.select_related("contact", "sale_order", "backorder_of"), pk=pk
    )

    if request.method == "POST":
        action = request.POST.get("action", "save")
        detail = redirect("stock-move-detail-page", pk=move.pk)

        if not move.is_editable:
            messages.error(request, "This delivery is already done or cancelled and can no longer be changed.")
            return detail

        if action == "cancel":
            move.cancel()
            messages.success(request, f"Delivery {move.reference} cancelled.")
            return detail

        if action == "discard":
            messages.info(request, "Delivery not validated.")
            return detail

        if action in ("save", "validate"):
            error = _save_move_form(request, move)
            if error:
                messages.error(request, error)
                return detail
            if action == "save":
                messages.success(request, "Delivery saved.")
                return detail

        # validate / close / open
        errors, short_lines = move.check_validation()
        if errors:
            for text in errors:
                messages.error(request, text)
            return detail

        if action == "validate" and short_lines:
            # some products are delivered in part - ask what to do with the rest
            return render(request, "stock_move_choice.html", {
                "move": move,
                "short_lines": [
                    {
                        "product": line.product.name,
                        "unit": line.unit.short_code,
                        "demand": _plain(line.demand),
                        "quantity": _plain(line.quantity),
                        "remaining": _plain(line.remaining),
                    }
                    for line in short_lines
                ],
                "can_manage_login": _can_manage_login(request.user),
            })

        try:
            backorder = move.validate(choice="open" if action == "open" else "close")
        except ValidationError as e:
            messages.error(request, _error_text(e))
            return detail
        if backorder:
            messages.success(
                request,
                f"Delivery {move.reference} validated. Backorder {backorder.reference} created for the remaining quantity.",
            )
        else:
            messages.success(request, f"Delivery {move.reference} validated - the stock has been updated.")
        return detail

    return render(request, "stock_move_detail.html", {
        "move": move,
        "lines": _move_lines_for_form(move),
        "move_types": StockMove.MOVE_TYPE_CHOICES,
        "can_manage_login": _can_manage_login(request.user),
    })

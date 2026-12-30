from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.shortcuts import render, redirect, get_object_or_404
from django.views.decorators.http import require_POST

from contacts.models import Organisation
from products.models import Product, Unit, Tax
from .models import PurchaseOrder, PurchaseOrderLine, PurchaseRequestLine, PurchaseRequest
# Create your views here.
def _can_manage_login(user):
    return user.is_authenticated and (user.is_superuser or user.groups.filter(name="Manager").exists())

def _validation_error_text(exc):
    if hasattr(exc, "message_dict"):
        return " ".join(
            f"{k}: {', '.join(v)}" for k, n in exc.message_dict.items()
        )
    if hasattr(exc, "messages"):
        return " ".join(exc.messages)
    return str(exc)

def _decimal(value, default, allow_zero):
    try:
        number = Decimal((value or "").strip() or default)
    except InvalidOperation:
        return None
    if not number.is_finite():
        return None
    if number < 0 or (not allow_zero and number == 0):
        return None
    return number

def _bill_address_map():
    organisations = Organisation.objects.prefetch_related("invoice_addresses")
    return {
        str(org.pk):[
            {"id":a.pk, "text":" ".join(str(a).split())}
            for a in sorted(org.invoice_addresses.all(), key=lambda a: a.pk)
        ]
        for org in organisations
    }

def _resolve_bill_address(vendor, request):
    address_id = request.POST.get("bill_address","")
    if not address_id:
        return None, None
    address = vendor.invoice_addresses.filter(pk=address_id).first() if address_id.isdigit() else None
    if address is None:
        return None, "The selected bill address does not belong to this vendor."
    return address, None

@login_required(login_url="login")
def purchase_requests_list_page(request):
    requests_ = PurchaseRequest.objects.select_related("product").all()
    return render(request, "purchase_requests_list.html", {
        "purchase_requests": requests_,
        "can_manage_login": _can_manage_login(request.user),
    })

@login_required(login_url="login")
def purchase_request_create_page(request):
    products = Product.objects.all()

    if request.method == "POST":
        product_id = request.POST.get("product")
        if not product_id:
            messages.error(request, "Please select a product.")
            return redirect("purchase-request-create")
        product = get_object_or_404(Product, pk=product_id)
        quantity = _decimal(request.POST.get("quantity"), "1", allow_zero=False)
        if quantity is None:
            messages.error(request, "Please enter a valid quantity greater than 0.")
            return redirect("purchase-request-create")

        purchase_request = PurchaseRequest.objects.create(
            product=product, quantity=quantity, created_by=request.user
        )
        messages.success(request, f"{purchase_request.request_number} created. Now add vendor quotes.")
        return redirect("purchase-request-detail-page", pk=purchase_request.pk)

    return render(request, "purchase_request_create.html", {
        "products": products,
        "can_manage_login": _can_manage_login(request.user),
    })

@login_required(login_url="login")
def purchase_request_detail_page(request, pk):
    purchase_request = get_object_or_404(PurchaseRequest.objects.select_related("product__unit"),pk=pk)
    products = Product.objects.all()

    if request.method == "POST":
        if not purchase_request.is_editable:
            messages.error(request, "This purchase request is not editable.")
            return redirect("purchase-request-detail-page", pk=purchase_request.pk)
        product_id = request.POST.get("product")
        if not product_id:
            messages.error(request, "Product is required.")
            return redirect("purchase-request-detail-page", pk=purchase_request.pk)
        quantity = _decimal(request.POST.get("quantity"), default=1, allow_zero=False)
        if quantity is None:
            messages.error(request, "Quantity must be a positive number.")
            return redirect("purchase-request-detail-page", pk=purchase_request.pk)

        purchase_request.product = get_object_or_404(Product, pk=product_id)
        purchase_request.quantity = quantity
        purchase_request.save()
        purchase_request.recalculate_lines()
        messages.success(request, "Purchase request updated successfully.")
        return redirect("purchase-request-detail-page", pk=purchase_request.pk)
    return render(request, "purchase_request_detail.html", {
        "purchase_request": purchase_request,
        "products": products,
        "lines": purchase_request.lines.select_related("vendor","tax","purchase_order"),
        "can_manage_login": _can_manage_login(request.user),
    })

def _read_quote_form(request):
    vendor_id = request.POST.get("vendor")
    tax_id = request.POST.get("tax")
    if not vendor_id:
        return None, "Vendor is required."
    if not tax_id:
        return None, "Tax is required."
    rate = _decimal(request.POST.get("rate"), default=0, allow_zero=True)
    if rate is None:
        return None, "Rate must be a non-negative number."
    return {
        "vendor":get_object_or_404(Organisation, pk=vendor_id),
        "tax":get_object_or_404(Tax, pk=tax_id),
        "rate":rate,
        "delivery_date":request.POST.get("delivery_date") or None,
        "delivery_terms":request.POST.get("delivery_terms",""),
        "payment_terms":request.POST.get("payment_terms","")
    }, None


@login_required(login_url="login")
def purchase_request_line_add_page(request, purchase_request_pk):
    purchase_request = get_object_or_404(PurchaseRequest, pk=purchase_request_pk)
    if not purchase_request.is_editable:
        messages.error(request, "This purchase request is confirmed - quotes can no longer be added.")
        return redirect("purchase-request-detail-page", pk=purchase_request.pk)

    if request.method == "POST":
        values, error = _read_quote_form(request)
        if error:
            messages.error(request, error)
            return redirect("purchase-request-line-add", purchase_request_pk=purchase_request.pk)
        PurchaseRequestLine.objects.create(purchase_request=purchase_request, **values)
        messages.success(request, f"Quote from {values['vendor'].display_name} added.")
        return redirect("purchase-request-detail-page", pk=purchase_request.pk)

    return render(request, "purchase_request_line_form.html", {
        "purchase_request": purchase_request,
        "line": None,
        "vendors": Organisation.objects.all(),
        "taxes": Tax.objects.all(),
        "can_manage_login": _can_manage_login(request.user),
    })

@login_required(login_url="login")
def purchase_request_line_detail_page(request, pk):
    line = get_object_or_404(PurchaseRequestLine.objects.select_related("purchase_request"), pk=pk)
    purchase_request = line.purchase_request
    if not purchase_request.is_editable:
        messages.error(request, "This purchase request is confirmed - quotes can no longer be changed.")
        return redirect("purchase-request-detail-page", pk=purchase_request.pk)

    if request.method == "POST":
        values, error = _read_quote_form(request)
        if error:
            messages.error(request, error)
            return redirect("purchase-request-line-detail-page", pk=line.pk)
        for field, value in values.items():
            setattr(line, field, value)
        line.save()
        messages.success(request, "Quote updated.")
        return redirect("purchase-request-detail-page", pk=purchase_request.pk)

    return render(request, "purchase_request_line_form.html", {
        "purchase_request": purchase_request,
        "line": line,
        "vendors": Organisation.objects.all(),
        "taxes": Tax.objects.all(),
        "can_manage_login": _can_manage_login(request.user),
    })

@require_POST
@login_required(login_url="login")
def purchase_request_line_remove(request, pk):
    line = get_object_or_404(PurchaseRequestLine.objects.select_related("purchase_request"), pk=pk)
    purchase_request = line.purchase_request
    if not purchase_request.is_editable:
        messages.error(request, "This purchase request is confirmed - quotes can no longer be removed.")
    else:
        line.delete()
        messages.success(request, "Quote removed.")
    return redirect("purchase-request-detail-page", pk=purchase_request.pk)

@require_POST
@login_required(login_url="login")
def purchase_request_line_confirm(request, pk):
    """Confirm one vendor quote: add it to the vendor's draft purchase order (or start a
    new one), then lock the request."""
    line = get_object_or_404(PurchaseRequestLine, pk=pk)
    try:
        order, created = line.confirm(user=request.user)
    except ValidationError as e:
        messages.error(request, _validation_error_text(e))
    else:
        if created:
            messages.success(request, f"Quote confirmed - new purchase order {order.purchase_number} created.")
        else:
            messages.success(
                request,
                f"Quote confirmed - added to the existing draft purchase order {order.purchase_number}.",
            )
    return redirect("purchase-request-detail-page", pk=line.purchase_request_id)

@login_required(login_url="login")
def purchase_orders_list_page(request):
    purchase_orders = PurchaseOrder.objects.select_related("vendor").all()
    return render(request, "purchase_orders_list.html", {
        "purchase_orders": purchase_orders,
        "can_manage_login": _can_manage_login(request.user),
    })

@login_required(login_url="login")
def purchase_order_create_page(request):
    vendors = Organisation.objects.all()

    if request.method == "POST":
        vendor_id = request.POST.get("vendor")
        if not vendor_id:
            messages.error(request, "Please select a vendor.")
            return redirect("purchase-order-create")
        vendor = get_object_or_404(Organisation, pk=vendor_id)
        bill_address, address_error = _resolve_bill_address(vendor, request)
        if address_error:
            messages.error(request, address_error)
            return redirect("purchase-order-create")

        purchase_order = PurchaseOrder.objects.create(
            vendor=vendor,
            vendor_reference=request.POST.get("vendor_reference", ""),
            bill_address=bill_address,
            created_by=request.user,
            order_date=request.POST.get("order_date") or None,
            delivery_date=request.POST.get("delivery_date") or None,
            payment_terms=request.POST.get("payment_terms", ""),
            delivery_terms=request.POST.get("delivery_terms", ""),
        )
        messages.success(request, f"{purchase_order.purchase_number} created as a Draft. Now add line items.")
        return redirect("purchase-order-detail-page", pk=purchase_order.pk)

    return render(request, "purchase_order_create.html", {
        "vendors": vendors,
        "bill_address_map": _bill_address_map(),
        "can_manage_login": _can_manage_login(request.user),
    })

@login_required(login_url="login")
def purchase_order_detail_page(request, pk):
    purchase_order = get_object_or_404(PurchaseOrder.objects.select_related("vendor", "bill_address"), pk=pk)
    vendors = Organisation.objects.all()

    if request.method == "POST":
        if not purchase_order.is_editable:
            messages.error(request, "This order is confirmed or cancelled and can no longer be edited.")
            return redirect("purchase-order-detail-page", pk=purchase_order.pk)
        vendor_id = request.POST.get("vendor")
        if not vendor_id:
            messages.error(request, "Please select a vendor.")
            return redirect("purchase-order-detail-page", pk=purchase_order.pk)
        vendor = get_object_or_404(Organisation, pk=vendor_id)
        bill_address, address_error = _resolve_bill_address(vendor, request)
        if address_error:
            messages.error(request, address_error)
            return redirect("purchase-order-detail-page", pk=purchase_order.pk)

        purchase_order.vendor = vendor
        purchase_order.bill_address = bill_address
        purchase_order.vendor_reference = request.POST.get("vendor_reference", "")
        purchase_order.order_date = request.POST.get("order_date") or None
        purchase_order.delivery_date = request.POST.get("delivery_date") or None
        purchase_order.payment_terms = request.POST.get("payment_terms", "")
        purchase_order.delivery_terms = request.POST.get("delivery_terms", "")
        purchase_order.save()
        messages.success(request, "Purchase order updated successfully.")
        return redirect("purchase-order-detail-page", pk=purchase_order.pk)

    return render(request, "purchase_order_detail.html", {
        "purchase_order": purchase_order,
        "vendors": vendors,
        "bill_address_map": _bill_address_map(),
        "lines": purchase_order.lines.select_related("product", "unit", "tax", "purchase_request"),
        "can_manage_login": _can_manage_login(request.user),
    })

@require_POST
@login_required(login_url="login")
def purchase_order_confirm(request, pk):
    purchase_order = get_object_or_404(PurchaseOrder, pk=pk)
    try:
        purchase_order.confirm()
        messages.success(request, f"{purchase_order.purchase_number} confirmed.")
    except ValidationError as e:
        messages.error(request, _validation_error_text(e))
    return redirect("purchase-order-detail-page", pk=purchase_order.pk)

@require_POST
@login_required(login_url="login")
def purchase_order_cancel(request, pk):
    purchase_order = get_object_or_404(PurchaseOrder, pk=pk)
    purchase_order.cancel()
    messages.success(request, f"{purchase_order.purchase_number} cancelled.")
    return redirect("purchase-order-detail-page", pk=purchase_order.pk)

@require_POST
@login_required(login_url="login")
def purchase_order_reset_to_draft(request, pk):
    purchase_order = get_object_or_404(PurchaseOrder, pk=pk)
    purchase_order.reset_to_draft()
    messages.success(request, f"{purchase_order.purchase_number} reset to Draft.")
    return redirect("purchase-order-detail-page", pk=purchase_order.pk)

def _read_order_line_form(request):
    """Validate the order-line form. Returns (values, error)."""
    product_id = request.POST.get("product")
    unit_id = request.POST.get("unit")
    tax_id = request.POST.get("tax")
    if not product_id:
        return None, "Please select a product."
    if not unit_id:
        return None, "Please select a unit."
    if not tax_id:
        return None, "Please select a tax slab."
    quantity = _decimal(request.POST.get("quantity"), "1", allow_zero=False)
    if quantity is None:
        return None, "Please enter a valid quantity greater than 0."
    rate = _decimal(request.POST.get("rate"), "0", allow_zero=True)
    if rate is None:
        return None, "Please enter a valid rate."
    return {
        "product": get_object_or_404(Product, pk=product_id),
        "unit": get_object_or_404(Unit, pk=unit_id),
        "tax": get_object_or_404(Tax, pk=tax_id),
        "quantity": quantity,
        "rate": rate,
        "description": request.POST.get("description", ""),
    }, None

@login_required(login_url="login")
def purchase_order_line_add_page(request, purchase_order_pk):
    purchase_order = get_object_or_404(PurchaseOrder, pk=purchase_order_pk)
    if not purchase_order.is_editable:
        messages.error(request, "This order is confirmed or cancelled - line items can no longer be updated.")
        return redirect("purchase-order-detail-page", pk=purchase_order.pk)

    if request.method == "POST":
        values, error = _read_order_line_form(request)
        if error:
            messages.error(request, error)
            return redirect("purchase-order-line-add", purchase_order_pk=purchase_order.pk)
        PurchaseOrderLine.objects.create(purchase_order=purchase_order, **values)
        messages.success(request, f"{values['product'].name} added to {purchase_order.purchase_number}.")
        return redirect("purchase-order-detail-page", pk=purchase_order.pk)

    return render(request, "purchase_order_line_form.html", {
        "purchase_order": purchase_order,
        "line": None,
        "products": Product.objects.select_related("unit", "tax").all(),
        "units": Unit.objects.all(),
        "taxes": Tax.objects.all(),
        "can_manage_login": _can_manage_login(request.user),
    })

@login_required(login_url="login")
def purchase_order_line_detail_page(request, pk):
    line = get_object_or_404(PurchaseOrderLine.objects.select_related("purchase_order"), pk=pk)
    purchase_order = line.purchase_order
    if not purchase_order.is_editable:
        messages.error(request, "This order is confirmed or cancelled - line items can no longer be changed.")
        return redirect("purchase-order-detail-page", pk=purchase_order.pk)

    if request.method == "POST":
        values, error = _read_order_line_form(request)
        if error:
            messages.error(request, error)
            return redirect("purchase-order-line-detail-page", pk=line.pk)
        for field, value in values.items():
            setattr(line, field, value)
        line.save()
        messages.success(request, "Line item updated.")
        return redirect("purchase-order-detail-page", pk=purchase_order.pk)

    return render(request, "purchase_order_line_form.html", {
        "purchase_order": purchase_order,
        "line": line,
        "products": Product.objects.select_related("unit", "tax").all(),
        "units": Unit.objects.all(),
        "taxes": Tax.objects.all(),
        "can_manage_login": _can_manage_login(request.user),
    })

@require_POST
@login_required(login_url="login")
def purchase_order_line_remove(request, pk):
    line = get_object_or_404(PurchaseOrderLine.objects.select_related("purchase_order"), pk=pk)
    purchase_order = line.purchase_order
    if not purchase_order.is_editable:
        messages.error(request, "This order is confirmed or cancelled - line items can no longer be removed.")
    else:
        line.delete()
        messages.success(request, "Line item removed.")
    return redirect("purchase-order-detail-page", pk=purchase_order.pk)



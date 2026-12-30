from decimal import Decimal, InvalidOperation
from xml.sax.saxutils import escape

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import render, redirect, get_object_or_404
from django.conf import settings
from django.core.exceptions import ValidationError
from django.http import HttpResponse
from django.template.loader import render_to_string
# from weasyprint import HTML
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

from .models import SaleOrderLine, SaleOrder
from contacts.models import Organisation
from products.models import Product, Unit, Tax

# Create your views here.
def _can_manage_login(user):
    return user.is_authenticated and (user.is_superuser or user.groups.filter(name="Manager").exists())

def _validation_error_text(exc):
    if hasattr(exc, "message_dict"):
        return " ".join(f"{k}:{', '.join(v)}" for k, v in exc.message_dict.items())
    if hasattr(exc, "messages"):
        return " ".join(exc.messages)
    return str(exc)

def _address_map():
    """{customer id: {"delivery": [...], "invoice": [...]}} for the address dropdowns.
    Handed to the page as JSON so the dropdowns can refill when the customer changes."""
    def options(addresses):
        return [
            {"id": a.pk, "text": " ".join(str(a).split())}
            for a in sorted(addresses, key=lambda a: a.pk)
        ]

    organisations = Organisation.objects.prefetch_related("delivery_addresses", "invoice_addresses")
    return {
        str(org.pk): {
            "delivery": options(org.delivery_addresses.all()),
            "invoice": options(org.invoice_addresses.all()),
        }
        for org in organisations
    }

def _resolve_addresses(customer, request):
    """Read the chosen delivery/invoice address and make sure each one belongs to
    the customer. Both are optional. Returns (delivery, invoice, error)."""
    delivery = invoice = None

    delivery_id = request.POST.get("delivery_address", "")
    if delivery_id:
        if delivery_id.isdigit():
            delivery = customer.delivery_addresses.filter(pk=delivery_id).first()
        if delivery is None:
            return None, None, "The selected delivery address does not belong to this customer."

    invoice_id = request.POST.get("invoice_address", "")
    if invoice_id:
        if invoice_id.isdigit():
            invoice = customer.invoice_addresses.filter(pk=invoice_id).first()
        if invoice is None:
            return None, None, "The selected invoice address does not belong to this customer."

    return delivery, invoice, None

@login_required(login_url="login")
def sale_orders_list_page(request):
    sale_orders = SaleOrder.objects.select_related("customer").all()
    return render(request, "sale_orders_list.html", {
        "sale_orders": sale_orders,
        "can_manage_login": _can_manage_login(request.user),
    })

@login_required(login_url="login")
def sale_order_create_page(request):
    customers = Organisation.objects.all()

    if request.method == "POST":
        customer_id = request.POST.get("customer")
        if not customer_id:
            messages.error(request, "please select a customer.")
            return redirect("sale-order-create")
        customer = get_object_or_404(Organisation, pk=customer_id)
        delivery_address, invoice_address, address_error = _resolve_addresses(customer, request)
        if address_error:
            messages.error(request, address_error)
            return redirect("sale-order-create")
        sale_order = SaleOrder.objects.create(
            customer=customer,
            delivery_address=delivery_address,
            invoice_address=invoice_address,
            created_by=request.user,
            quotation_date=request.POST.get("quotation_date") or None,
            sale_order_date=request.POST.get("sale_order_date") or None,
            delivery_date=request.POST.get("delivery_date") or None,
            payment_terms=request.POST.get("payment_terms", ""),
            delivery_terms=request.POST.get("delivery_terms", ""),
        )

        messages.success(request,f"{sale_order.sale_number} created as a Quotation. Now add Line items.")
        return redirect("sale-order-detail-page", pk=sale_order.pk)
    return render(request, "sale_order_create.html",{
        "customers": customers,
        "address_map": _address_map(),
        "can_manage_login": _can_manage_login(request.user)
    })

@login_required(login_url="login")
def sale_order_detail_page(request,pk):
    sale_order = get_object_or_404(SaleOrder, pk=pk)
    customers = Organisation.objects.all()

    if request.method == "POST":
        if not sale_order.is_editable:
            messages.error(request,"This order is confirmed or cancelled and can longer be edited.")
            return redirect("sale-order-detail-page", pk=sale_order.pk)
        customer_id = request.POST.get("customer")
        if not customer_id:
            messages.error(request,"Please select a customer.")
            return redirect("sale-order-detail-page",pk=sale_order.pk)
        delivery_address, invoice_address, address_error = _resolve_addresses(customer, request)
        if address_error:
            messages.error(request, address_error)
            return redirect("sale-order-detail-page", pk=sale_order.pk)
        sale_order.customer = get_object_or_404(Organisation, pk=customer_id)
        sale_order.delivery_address = delivery_address
        sale_order.invoice_address = invoice_address
        sale_order.quotation_date = request.POST.get("quotation_date") or None
        sale_order.sale_order_date = request.POST.get("sale_order_date") or None
        sale_order.delivery_date = request.POST.get("delivery_date") or None
        sale_order.payment_terms = request.POST.get("payment_terms","")
        sale_order.delivery_terms = request.POST.get("delivery_terms","")
        sale_order.save()

        messages.success(request,"Sale Order updated successfully")
        return redirect("sale-order-detail-page",pk=sale_order.pk)

    return render(request,"sale_order_detail.html",{
        "sale_order": sale_order,
        "customers": customers,
        "address_map": _address_map(),
        "lines": sale_order.lines.select_related("product","unit","tax"),
        "can_manage_login": _can_manage_login(request.user),
    })

@login_required(login_url="login")
def sale_order_confirm(request,pk):
    sale_order = get_object_or_404(SaleOrder,pk=pk)
    if request.method == "POST":
        try:
            sale_order.confirm()
            messages.success(request,f"{sale_order.sale_number} confirmed as Sale Order.")
        except ValueError as e:
            messages.error(request,_validation_error_text(e))
    return redirect("sale-order-detail-page", pk=sale_order.pk)

@login_required(login_url="login")
def sale_order_cancel(request,pk):
    sale_order = get_object_or_404(SaleOrder,pk=pk)
    if request.method == "POST":
        sale_order.cancel()
        messages.success(request,f"{sale_order.sale_number} cancelled.")
    return redirect("sale-order-detail-page",pk=sale_order.pk)

@login_required(login_url="login")
def sale_order_reset_to_draft(request,pk):
    sale_order = get_object_or_404(SaleOrder,pk=pk)
    if request.method == "POST":
        sale_order.reset_to_draft()
        messages.success(request,f"{sale_order.sale_number} reset to Quotation")
    return redirect("sale-order-detail-page",pk=sale_order.pk)

@login_required(login_url="login")
def sale_order_line_add_page(request,sale_order_pk):
    sale_order = get_object_or_404(SaleOrder, pk=sale_order_pk)
    if not sale_order.is_editable:
        messages.error(request,f"This order is either confirmed or cancelled - line items can no longer be updated.")
        return redirect("sale-order-detail-page",pk=sale_order.pk)

    products = Product.objects.select_related("unit","tax").all()
    units = Unit.objects.all()
    taxes = Tax.objects.all()

    if request.method == "POST":
        product_id = request.POST.get("product")
        unit_id = request.POST.get("unit")
        tax_id = request.POST.get("tax")

        if not product_id:
            messages.error(request, "Please select a product.")
            return redirect("sale-order-line-add", sale_order_pk=sale_order.pk)

        if not unit_id:
            messages.error(request, "Please select a unit.")
            return redirect("sale-order-line-add", sale_order_pk=sale_order.pk)

        if not tax_id:
            messages.error(request, "Please select a tax slab.")
            return redirect("sale-order-line-add", sale_order_pk=sale_order.pk)

        product = get_object_or_404(Product,pk=product_id)
        unit = get_object_or_404(Unit,pk=unit_id)
        tax = get_object_or_404(Tax,pk=tax_id)

        try:
            quantity = Decimal(request.POST.get("quantity") or "1")
            if quantity <= 0:
                raise InvalidOperation
        except InvalidOperation:
            messages.error(request, "Please enter a valid quantity.")
            return redirect("sale-order-line-add",sale_order_pk=sale_order.pk)

        try:
            rate = Decimal(request.POST.get("rate") or "0")
            if rate < 0:
                raise InvalidOperation
        except InvalidOperation:
            messages.error(request, "Please enter a valid rate.")
            return redirect("sale-order-line-add",sale_order_pk=sale_order.pk)

        SaleOrderLine.objects.create(
            sale_order=sale_order,
            product=product,
            description=request.POST.get("description", ""),
            quantity=quantity,
            unit=unit,
            tax=tax,
            rate=rate,
        )
        messages.success(request, f"{product.name} added to {sale_order.sale_number}.")
        return redirect("sale-order-detail-page", pk=sale_order.pk)

    return render(request, "sale_order_line_add.html", {
        "sale_order": sale_order,
        "products": products,
        "units": units,
        "taxes": taxes,
        "can_manage_login": _can_manage_login(request.user),
    })

@login_required(login_url="login")
def sale_order_line_detail_page(request, pk):
    line = get_object_or_404(SaleOrderLine, pk=pk)
    sale_order = line.sale_order
    units = Unit.objects.all()
    taxes = Tax.objects.all()

    if not sale_order.is_editable:
        messages.error(request, "This order is confirmed or cancelled - line items can no longer be changed.")
        return redirect("sale-order-detail-page", pk=sale_order.pk)

    if request.method == "POST":
        unit_id = request.POST.get("unit")
        tax_id = request.POST.get("tax")

        if not tax_id:
                messages.error(request, "Please select a tax slab.")
                return redirect("sale-order-line-detail-page", pk=line.pk)

        if not unit_id:
                messages.error(request, "Please select a unit.")
                return redirect("sale-order-line-detail-page", pk=line.pk)

        try:
            quantity = Decimal(request.POST.get("quantity") or "1")
            if quantity <=0:
                raise InvalidOperation
        except InvalidOperation:
            messages.error(request, "Please enter a valid quantity greater than 0.")
            return redirect("sale-order-line-detail-page", pk=line.pk)

        try:
            rate = Decimal(request.POST.get("rate") or "0")
            if rate < 0:
                raise InvalidOperation
        except InvalidOperation:
            messages.error(request, "Please enter a valid rate.")
            return redirect("sale-order-line-detail-page", pk=line.pk)

        line.description = request.POST.get("description", "")
        line.quantity = quantity
        line.unit = get_object_or_404(Unit, pk=unit_id)
        line.tax = get_object_or_404(Tax, pk=tax_id)
        line.rate = rate
        line.save()

        messages.success(request, "Line item updated.")
        return redirect("sale-order-detail-page", pk=sale_order.pk)

    return render(request, "sale_order_line_detail.html", {
        "line": line,
        "sale_order": sale_order,
        "units": units,
        "taxes": taxes,
        "can_manage_login": _can_manage_login(request.user),
    })

@login_required(login_url="login")
def sale_order_line_remove(request, pk):
    line = get_object_or_404(SaleOrderLine, pk=pk)
    sale_order_pk = line.sale_order.pk

    if request.method == "POST":
        if not line.sale_order.is_editable:
            messages.error(request, "This order is confirmed or cancelled - line items can no longer be removed.")
        else:
            line.delete()
            messages.success(request, "Line item removed.")

    return redirect("sale-order-detail-page", pk=sale_order_pk)

# @login_required(login_url="login")
# def sale_order_quotation_pdf(request, pk):
#     sale_order = get_object_or_404(SaleOrder.objects.select_related("customer", "created_by"), pk=pk)
#     lines = sale_order.lines.select_related("product","unit","tax")
#     # html_string = render_to_string("quotation_pdf.html",{
#     #     "sale_order": sale_order,
#     #     "lines": lines,
#     # })
#     #
#     # pdf_file = HTML(string=html_string, base_url=request.build_absolute_uri("/")).write_pdf()
#     # response = HttpResponse(pdf_file, content_type="application/pdf")
#     response = HttpResponse(content_type="application/pdf")
#     response["Content-Disposition"] = f"inline; filename='{sale_order.sale_number}-Quotation.pdf'"
#     doc = SimpleDocTemplate(response, pagesize=A4, rightMargin=15 * mm, leftMargin=15 * mm, topMargin=15 * mm, bottomMargin=15 * mm)
#     styles = getSampleStyleSheet()
#     company_style = ParagraphStyle("CompanyStyle", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=15, leading=18, alignment=TA_LEFT)
#     normal_style = ParagraphStyle("NormalStyle", parent=styles["Normal"], fontName="Helvetica", fontSize=9, leading=12)
#     bold_style = ParagraphStyle("BoldStyle", parent=normal_style, fontName="Helvetica-Bold")
#     title_style = ParagraphStyle("TitleStyle", parent=styles["Heading1"], fontName="Helvetica-Bold", fontSize=9, alignment=TA_CENTER, spaceAfter=5)
#     right_style = ParagraphStyle("RightStyle", parent=normal_style, alignment=TA_RIGHT)
#     story = []
#     company_details = [
#         [
#             Paragraph(
#                 "<b>Shivam Construction</b><br/>"
#                 "C/301, Shalini Complex, Opp. Garden City,"
#                 "Deepak Hospital Road, Mira Road East, 401107."
#                 "Thane, Maharashtra, India."
#                 "Phone: +91-8291212213"
#                 "E-mail: shivhisatyah@gmail.com"
#                 "GSTIN: 27BQWPT9385G1ZV",
#                 company_style
#             )
#         ]
#     ]
#     company_table = Table(
#         company_details,
#         colWidths=[180 * mm],
#     )
#
#     company_table.setStyle(
#         TableStyle(
#             [
#                 ("BOX", (0, 0), (-1, -1), 1, colors.black),
#                 ("LEFTPADDING", (0, 0), (-1, -1), 8),
#                 ("RIGHTPADDING", (0, 0), (-1, -1), 8),
#                 ("TOPPADDING", (0, 0), (-1, -1), 8),
#                 ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
#             ]
#         )
#     )
#
#     story.append(company_table)
#     story.append(Spacer(1, 8 * mm))
#
#     story.append(Paragraph("QUOTATION", title_style))
#     story.append(Spacer(1, 4 * mm))
#
#     quotation_info = [
#         [
#             Paragraph("<b>Quotation No.</b>", normal_style),
#             Paragraph(
#                 str(sale_order.sale_number or "-"),
#                 normal_style,
#             ),
#             Paragraph("<b>Quotation Date</b>", normal_style),
#             Paragraph(
#                 str(sale_order.quotation_date or "-"),
#                 normal_style,
#             ),
#         ],
#         [
#             Paragraph("<b>Delivery Date</b>", normal_style),
#             Paragraph(
#                 str(sale_order.delivery_date or "-"),
#                 normal_style,
#             ),
#             Paragraph("<b>Status</b>", normal_style),
#             Paragraph(
#                 sale_order.get_status_display(),
#                 normal_style,
#             ),
#         ],
#     ]
#
#     quotation_table = Table(quotation_info, colWidths=[35 * mm, 55 * mm, 35 * mm, 55 * mm])
#
#     quotation_table.setStyle(
#         TableStyle(
#             [
#                 ("GRID", (0, 0), (-1, -1), 0.6, colors.black),
#                 ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#EDEDED")),
#                 ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#EDEDED")),
#                 ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
#                 ("LEFTPADDING", (0, 0), (-1, -1), 6),
#                 ("RIGHTPADDING", (0, 0), (-1, -1), 6),
#                 ("TOPPADDING", (0, 0), (-1, -1), 6),
#                 ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
#             ]
#         )
#     )
#
#     story.append(quotation_table)
#     story.append(Spacer(1, 8 * mm))
#
#     customer = sale_order.customer
#     customer_details = [
#         [
#             Paragraph(
#                 "<b>CUSTOMER DETAILS</b>",
#                 bold_style,
#             ),
#             "",
#         ],
#         [
#             Paragraph("<b>Customer Name</b>", normal_style),
#             Paragraph(
#                 str(customer.organisation_name or "-"),
#                 normal_style,
#             ),
#         ],
#         [
#             Paragraph("<b>Address</b>", normal_style),
#             Paragraph(
#                 str(customer.address or "-"),
#                 normal_style,
#             ),
#         ],
#         [
#             Paragraph("<b>Email</b>", normal_style),
#             Paragraph(
#                 str(customer.email or "-"),
#                 normal_style,
#             ),
#         ],
#         [
#             Paragraph("<b>Phone</b>", normal_style),
#             Paragraph(
#                 str(customer.phone or "-"),
#                 normal_style,
#             ),
#         ],
#         [
#             Paragraph("<b>GSTIN</b>", normal_style),
#             Paragraph(
#                 str(customer.gstin or "-"),
#                 normal_style,
#             ),
#         ],
#     ]
#
#     customer_table = Table(customer_details, colWidths=[45 * mm, 135 * mm])
#
#     customer_table.setStyle(
#         TableStyle(
#             [
#                 ("SPAN", (0, 0), (1, 0)),
#                 ("GRID", (0, 0), (-1, -1), 0.6, colors.black),
#                 ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EDEDED")),
#                 ("BACKGROUND", (0, 1), (0, -1), colors.HexColor("#F7F7F7")),
#                 ("VALIGN", (0, 0), (-1, -1), "TOP"),
#                 ("LEFTPADDING", (0, 0), (-1, -1), 6),
#                 ("RIGHTPADDING", (0, 0), (-1, -1), 6),
#                 ("TOPPADDING", (0, 0), (-1, -1), 6),
#                 ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
#             ]
#         )
#     )
#
#     story.append(customer_table)
#     story.append(Spacer(1, 8 * mm))
#
#     story.append(
#         Paragraph(
#             "Dear Sir/Madam,<br/><br/>"
#             "We are pleased to submit our quotation for the following "
#             "products/services.",
#             normal_style,
#         )
#     )
#
#     story.append(Spacer(1, 6 * mm))
#
#     product_data = [
#         [
#             Paragraph("<b>No.</b>", normal_style),
#             Paragraph("<b>Product / Description</b>", normal_style),
#             Paragraph("<b>Qty</b>", normal_style),
#             Paragraph("<b>Unit</b>", normal_style),
#             Paragraph("<b>Rate</b>", normal_style),
#             Paragraph("<b>Tax</b>", normal_style),
#             Paragraph("<b>Amount</b>", normal_style),
#         ]
#     ]
#
#     for index, line in enumerate(lines, start=1):
#
#         description = line.description or ""
#
#         product_text = (
#             f"<b>{line.product.name}</b>"
#         )
#
#         if description:
#             product_text += f"<br/>{description}"
#
#         product_data.append(
#             [
#                 Paragraph(str(index), normal_style),
#                 Paragraph(product_text, normal_style),
#                 Paragraph(str(line.quantity), right_style),
#                 Paragraph(
#                     str(line.unit.short_code),
#                     normal_style,
#                 ),
#                 Paragraph(
#                     f"₹ {line.rate:,.2f}",
#                     right_style,
#                 ),
#                 Paragraph(
#                     f"{line.tax.rate:.2f}%",
#                     right_style,
#                 ),
#                 Paragraph(
#                     f"₹ {line.price_total:,.2f}",
#                     right_style,
#                 ),
#             ]
#         )
#
#     product_table = Table(
#         product_data,
#         colWidths=[
#             10 * mm,
#             60 * mm,
#             17 * mm,
#             18 * mm,
#             25 * mm,
#             20 * mm,
#             30 * mm,
#         ],
#         repeatRows=1,
#     )
#
#     product_table.setStyle(
#         TableStyle(
#             [
#                 ("GRID", (0, 0), (-1, -1), 0.6, colors.black),
#                 (
#                     "BACKGROUND",
#                     (0, 0),
#                     (-1, 0),
#                     colors.HexColor("#1F4E78"),
#                 ),
#                 (
#                     "TEXTCOLOR",
#                     (0, 0),
#                     (-1, 0),
#                     colors.white,
#                 ),
#                 ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
#                 ("ALIGN", (0, 0), (0, -1), "CENTER"),
#                 ("ALIGN", (2, 1), (-1, -1), "RIGHT"),
#                 ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
#                 ("LEFTPADDING", (0, 0), (-1, -1), 5),
#                 ("RIGHTPADDING", (0, 0), (-1, -1), 5),
#                 ("TOPPADDING", (0, 0), (-1, -1), 6),
#                 ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
#             ]
#         )
#     )
#
#     story.append(product_table)
#     story.append(Spacer(1, 8 * mm))
#
#     totals_data = [
#         [
#             "",
#             Paragraph("<b>Subtotal</b>", normal_style),
#             Paragraph(
#                 f"₹ {sale_order.total_base_amount:,.2f}",
#                 right_style,
#             ),
#         ],
#         [
#             "",
#             Paragraph("<b>Total Tax</b>", normal_style),
#             Paragraph(
#                 f"₹ {sale_order.total_tax_amount:,.2f}",
#                 right_style,
#             ),
#         ],
#         [
#             "",
#             Paragraph("<b>GRAND TOTAL</b>", normal_style),
#             Paragraph(
#                 f"<b>₹ {sale_order.total_amount:,.2f}</b>",
#                 right_style,
#             ),
#         ],
#     ]
#
#     totals_table = Table(
#         totals_data,
#         colWidths=[
#             100 * mm,
#             40 * mm,
#             40 * mm,
#         ],
#     )
#
#     totals_table.setStyle(
#         TableStyle(
#             [
#                 ("GRID", (1, 0), (-1, -1), 0.6, colors.black),
#                 (
#                     "BACKGROUND",
#                     (1, 2),
#                     (-1, 2),
#                     colors.HexColor("#EDEDED"),
#                 ),
#                 ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
#                 ("LEFTPADDING", (0, 0), (-1, -1), 6),
#                 ("RIGHTPADDING", (0, 0), (-1, -1), 6),
#                 ("TOPPADDING", (0, 0), (-1, -1), 6),
#                 ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
#             ]
#         )
#     )
#
#     story.append(totals_table)
#     story.append(Spacer(1, 8 * mm))
#
#     terms_data = [
#         [
#             Paragraph(
#                 "<b>TERMS & CONDITIONS</b>",
#                 bold_style,
#             ),
#             "",
#         ],
#         [
#             Paragraph("<b>Payment Terms</b>", normal_style),
#             Paragraph(
#                 sale_order.payment_terms or "-",
#                 normal_style,
#             ),
#         ],
#         [
#             Paragraph("<b>Delivery Terms</b>", normal_style),
#             Paragraph(
#                 sale_order.delivery_terms or "-",
#                 normal_style,
#             ),
#         ],
#     ]
#
#     terms_table = Table(
#         terms_data,
#         colWidths=[
#             45 * mm,
#             135 * mm,
#         ],
#     )
#
#     terms_table.setStyle(
#         TableStyle(
#             [
#                 ("SPAN", (0, 0), (1, 0)),
#                 ("GRID", (0, 0), (-1, -1), 0.6, colors.black),
#                 ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EDEDED")),
#                 ("BACKGROUND", (0, 1), (0, -1), colors.HexColor("#F7F7F7")),
#                 ("VALIGN", (0, 0), (-1, -1), "TOP"),
#                 ("LEFTPADDING", (0, 0), (-1, -1), 6),
#                 ("RIGHTPADDING", (0, 0), (-1, -1), 6),
#                 ("TOPPADDING", (0, 0), (-1, -1), 6),
#                 ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
#             ]
#         )
#     )
#
#     story.append(terms_table)
#     story.append(Spacer(1, 15 * mm))
#
#     signature_data = [
#         [
#             Paragraph(
#                 "<b>For YOUR COMPANY NAME</b>",
#                 normal_style,
#             ),
#             "",
#         ],
#         [
#             "",
#             "",
#         ],
#         [
#             Paragraph(
#                 "__________________________<br/>"
#                 "Authorized Signatory",
#                 normal_style,
#             ),
#             "",
#         ],
#     ]
#
#     signature_table = Table(
#         signature_data,
#         colWidths=[
#             90 * mm,
#             90 * mm,
#         ])
#
#     signature_table.setStyle(
#         TableStyle(
#             [
#                 ("VALIGN", (0, 0), (-1, -1), "TOP"),
#                 ("LEFTPADDING", (0, 0), (-1, -1), 0),
#                 ("RIGHTPADDING", (0, 0), (-1, -1), 0),
#                 ("TOPPADDING", (0, 0), (-1, -1), 3),
#                 ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
#             ]
#         )
#     )
#
#     story.append(signature_table)
#
#     story.append(Spacer(1, 10 * mm))
#
#     story.append(
#         Paragraph(
#             "<b>Thank you for your business.</b>",
#             ParagraphStyle(
#                 "FooterStyle",
#                 parent=normal_style,
#                 alignment=TA_CENTER,
#             ),
#         )
#     )
#
#     doc.build(story)
#     return response

@login_required(login_url="login")
def sale_order_quotation_pdf(request, pk):
    sale_order = get_object_or_404(
        SaleOrder.objects.select_related(
            "customer",
            "delivery_address",
            "invoice_address",
            "created_by",
        ).prefetch_related(
            "lines__product",
            "lines__unit",
            "lines__tax",
        ),
        pk=pk,
    )

    # --------------------------------------------------
    # PDF RESPONSE
    # --------------------------------------------------

    title_map = {
        "draft": "QUOTATION",
        "confirm": "SALE ORDER",
        "cancel": "CANCELLED",
    }

    document_title = title_map.get(
        sale_order.status,
        sale_order.get_status_display().upper(),
    )

    filename = (
        f"{sale_order.sale_number or 'sale-order-' + str(sale_order.pk)}.pdf"
    )

    response = HttpResponse(content_type="application/pdf")
    response["Content-Disposition"] = f'inline; filename="{filename}"'

    doc = SimpleDocTemplate(
        response,
        pagesize=A4,
        rightMargin=15 * mm,
        leftMargin=15 * mm,
        topMargin=14 * mm,
        bottomMargin=15 * mm,
        title=f"{document_title} - {sale_order.sale_number}",
    )

    # --------------------------------------------------
    # STYLES
    # --------------------------------------------------

    styles = getSampleStyleSheet()

    normal = ParagraphStyle(
        "QuoteNormal",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8,
        leading=11,
        textColor=colors.HexColor("#263445"),
        wordWrap="CJK",
    )

    small = ParagraphStyle(
        "QuoteSmall",
        parent=normal,
        fontSize=7,
        leading=9,
    )

    section_heading = ParagraphStyle(
        "QuoteSectionHeading",
        parent=normal,
        fontName="Helvetica-Bold",
        fontSize=9,
        leading=12,
        textColor=colors.HexColor("#1F4E78"),
        spaceAfter=5,
    )

    title_style = ParagraphStyle(
        "QuoteTitle",
        parent=normal,
        fontName="Helvetica-Bold",
        fontSize=17,
        leading=21,
        alignment=TA_CENTER,
        textColor=colors.white,
    )

    table_header = ParagraphStyle(
        "QuoteTableHeader",
        parent=small,
        fontName="Helvetica-Bold",
        textColor=colors.white,
        alignment=TA_CENTER,
    )

    right = ParagraphStyle(
        "QuoteRight",
        parent=normal,
        alignment=TA_RIGHT,
    )

    right_bold = ParagraphStyle(
        "QuoteRightBold",
        parent=right,
        fontName="Helvetica-Bold",
    )

    # Escape database values before inserting them into ReportLab markup.
    def safe(value, default="-"):
        if value is None or str(value).strip() == "":
            return default
        return escape(str(value))

    def money(value):
        return f"{Decimal(value or 0):,.2f}"

    def related_name(value):
        if value is None:
            return ""
        return getattr(value, "name", str(value))

    story = []

    customer = sale_order.customer
    delivery = sale_order.delivery_address

    # --------------------------------------------------
    # COMPANY DETAILS
    # Update these fallback values with your real details.
    # You may also define COMPANY_NAME etc. in settings.py.
    # --------------------------------------------------

    company_name = getattr(
        settings, "COMPANY_NAME", "Shivam Construction"
    )
    company_address = getattr(settings, "COMPANY_ADDRESS", "C/301, Shalini Complex, Near Seven Square Academy, Opp Garden City")
    company_city = getattr(settings, "COMPANY_CITY", "Mumbai")
    company_zip = getattr(settings, "COMPANY_ZIP", "400101")
    company_state = getattr(settings, "COMPANY_STATE", "Maharashtra")
    company_country = getattr(settings, "COMPANY_COUNTRY", "India")
    company_phone = getattr(settings, "COMPANY_PHONE", "8291212213")
    company_email = getattr(settings, "COMPANY_EMAIL", "st.1303786@gmail.com")
    company_gstin = getattr(settings, "COMPANY_GSTIN", "25BQWPT9385G1JZ0")

    company_lines = [
        f"<b>{safe(company_name)}</b>",
    ]

    if company_address:
        company_lines.append(safe(company_address))
    if company_city:
        company_lines.append(safe(company_city))
    if company_zip:
        company_lines.append(safe(company_zip))
    if company_state:
        company_lines.append(safe(company_state))
    if company_country:
        company_lines.append(safe(company_country))
    if company_phone:
        company_lines.append(f"Phone: {safe(company_phone)}")
    if company_email:
        company_lines.append(f"Email: {safe(company_email)}")
    if company_gstin:
        company_lines.append(f"GSTIN: {safe(company_gstin)}")

    company_content = [
        Paragraph("FROM", section_heading),
        Paragraph("<br/>".join(company_lines), normal),
    ]

    # --------------------------------------------------
    # CUSTOMER DETAILS
    # --------------------------------------------------

    customer_name = (
        getattr(customer, "organisation_name", None)
        or getattr(customer, "display_name", None)
        or str(customer)
    )

    customer_lines = [
        f"<b>{safe(customer_name)}</b>",
    ]

    for label, field in (
        ("Address", "address"),
        ("City", "city"),
        ("Pincode", "pincode"),
        ("Email", "email"),
        ("Phone", "phone"),
        ("GSTIN", "gstin"),
    ):
        value = getattr(customer, field, None)
        if value:
            customer_lines.append(f"{label}: {safe(value)}")

    customer_content = [
        Paragraph("TO — CUSTOMER", section_heading),
        Paragraph("<br/>".join(customer_lines), normal),
    ]

    # --------------------------------------------------
    # DELIVERY ADDRESS
    # Only the delivery address selected on this order.
    # --------------------------------------------------

    if delivery:
        delivery_lines = []

        address_text = getattr(delivery, "address", None)
        city = getattr(delivery, "city", None)
        pincode = getattr(delivery, "pincode", None)
        state = getattr(delivery, "state", None)
        country = getattr(delivery, "country", None)

        if address_text:
            delivery_lines.append(safe(address_text))

        city_line = " ".join(
            str(value).strip()
            for value in (city, pincode)
            if value
        )
        if city_line:
            delivery_lines.append(safe(city_line))

        state_country = ", ".join(
            str(value).strip()
            for value in (
                related_name(state),
                related_name(country),
            )
            if value
        )
        if state_country:
            delivery_lines.append(safe(state_country))

        delivery_text = "<br/>".join(delivery_lines) or "-"
    else:
        delivery_text = "No delivery address selected."

    delivery_content = [
        Paragraph("DELIVERY ADDRESS", section_heading),
        Paragraph(delivery_text, normal),
    ]

    # Right column: customer on top, delivery address below.
    right_panel = Table(
        [
            [customer_content],
            [delivery_content],
        ],
        colWidths=[85 * mm],
    )

    right_panel.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#C7D0DA")),
        ("LINEBELOW", (0, 0), (-1, 0), 0.6, colors.HexColor("#C7D0DA")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))

    # --------------------------------------------------
    # TOP TITLE: QUOTATION / SALE ORDER / CANCELLED
    # --------------------------------------------------

    title_table = Table(
        [[Paragraph(safe(document_title), title_style)]],
        colWidths=[180 * mm],
    )

    title_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#1F4E78")),
        ("BOX", (0, 0), (-1, -1), 0.8, colors.HexColor("#1F4E78")),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 10),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
    ]))

    # One row: FROM on left; TO and DELIVERY ADDRESS on right.
    address_sections = Table(
        [[company_content, right_panel]],
        colWidths=[85 * mm, 85 * mm],
    )

    address_sections.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#C7D0DA")),
        ("LINEBEFORE", (1, 0), (1, 0), 0.6, colors.HexColor("#C7D0DA")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (0, 0), 7),
        ("RIGHTPADDING", (0, 0), (0, 0), 7),
        ("TOPPADDING", (0, 0), (0, 0), 7),
        ("BOTTOMPADDING", (0, 0), (0, 0), 7),
        ("LEFTPADDING", (1, 0), (1, 0), 0),
        ("RIGHTPADDING", (1, 0), (1, 0), 0),
        ("TOPPADDING", (1, 0), (1, 0), 0),
        ("BOTTOMPADDING", (1, 0), (1, 0), 0),
    ]))

    # --------------------------------------------------
    # DOCUMENT DETAILS
    # --------------------------------------------------

    metadata_rows = [
        [
            Paragraph("<b>Document No.</b>", normal),
            Paragraph(safe(sale_order.sale_number), normal),
            Paragraph("<b>Quotation Date</b>", normal),
            Paragraph(safe(sale_order.quotation_date), normal),
        ],
        [
            Paragraph("<b>Order Date</b>", normal),
            Paragraph(safe(sale_order.sale_order_date), normal),
            Paragraph("<b>Delivery Date</b>", normal),
            Paragraph(safe(sale_order.delivery_date), normal),
        ],
        [
            Paragraph("<b>Status</b>", normal),
            Paragraph(safe(sale_order.get_status_display()), normal),
            Paragraph("<b>Created On</b>", normal),
            Paragraph(safe(sale_order.created_on), normal),
        ],
    ]

    metadata_table = Table(
        metadata_rows,
        colWidths=[27 * mm, 63 * mm, 27 * mm, 63 * mm],
    )

    metadata_table.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.45, colors.HexColor("#C7D0DA")),
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F0F3F7")),
        ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#F0F3F7")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))

    story.extend([
        title_table,
        Spacer(1, 5 * mm),
        address_sections,
        Spacer(1, 4 * mm),
        metadata_table,
        Spacer(1, 6 * mm),
    ])

    # --------------------------------------------------
    # PRODUCT TABLE
    # --------------------------------------------------

    product_rows = [[
        Paragraph("S.No.", table_header),
        Paragraph("Product", table_header),
        Paragraph("Description", table_header),
        Paragraph("Qty", table_header),
        Paragraph("Unit", table_header),
        Paragraph("Rate", table_header),
        Paragraph("Tax", table_header),
        Paragraph("Amount", table_header),
    ]]

    lines = list(sale_order.lines.all())

    for index, line in enumerate(lines, start=1):
        product_name = getattr(line.product, "name", str(line.product))
        unit_name = (
            getattr(line.unit, "short_code", None)
            or getattr(line.unit, "name", str(line.unit))
        )
        tax_name = (
            getattr(line.tax, "name", None)
            or f"{getattr(line.tax, 'rate', 0)}%"
        )

        product_rows.append([
            Paragraph(str(index), small),
            Paragraph(safe(product_name), small),
            Paragraph(safe(line.description, ""), small),
            Paragraph(money(line.quantity), right),
            Paragraph(safe(unit_name), small),
            Paragraph(money(line.rate), right),
            Paragraph(safe(tax_name), small),
            Paragraph(money(line.price_total), right),
        ])

    product_table = Table(
        product_rows,
        colWidths=[
            12 * mm,
            34 * mm,
            39 * mm,
            15 * mm,
            16 * mm,
            21 * mm,
            17 * mm,
            26 * mm,
        ],
        repeatRows=1,
    )

    product_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F4E78")),
        ("GRID", (0, 0), (-1, -1), 0.45, colors.HexColor("#C7D0DA")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ALIGN", (0, 0), (0, -1), "CENTER"),
        ("ALIGN", (3, 1), (3, -1), "RIGHT"),
        ("ALIGN", (5, 1), (5, -1), "RIGHT"),
        ("ALIGN", (7, 1), (7, -1), "RIGHT"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))

    story.append(Paragraph("ORDER LINES", section_heading))
    story.append(product_table)
    story.append(Spacer(1, 4 * mm))

    # --------------------------------------------------
    # TOTALS
    # --------------------------------------------------

    totals_rows = [
        [
            Paragraph("Subtotal", normal),
            Paragraph(money(sale_order.total_base_amount), right),
        ],
        [
            Paragraph("Tax", normal),
            Paragraph(money(sale_order.total_tax_amount), right),
        ],
        [
            Paragraph("<b>Grand Total</b>", normal),
            Paragraph(
                f"<b>{money(sale_order.total_amount)}</b>",
                right_bold,
            ),
        ],
    ]

    totals_table = Table(
        totals_rows,
        colWidths=[38 * mm, 38 * mm],
        hAlign="RIGHT",
    )

    totals_table.setStyle(TableStyle([
        ("LINEABOVE", (0, 2), (-1, 2), 0.8, colors.HexColor("#1F4E78")),
        ("BACKGROUND", (0, 2), (-1, 2), colors.HexColor("#F0F3F7")),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))

    story.append(totals_table)
    story.append(Spacer(1, 6 * mm))

    # --------------------------------------------------
    # TERMS AND CONDITIONS
    # --------------------------------------------------

    story.append(Paragraph("TERMS &amp; CONDITIONS", section_heading))

    terms_rows = [
        [
            Paragraph("<b>Payment Terms</b>", normal),
            Paragraph(safe(sale_order.payment_terms, "Not specified"), normal),
        ],
        [
            Paragraph("<b>Delivery Terms</b>", normal),
            Paragraph(safe(sale_order.delivery_terms, "Not specified"), normal),
        ],
    ]

    terms_table = Table(
        terms_rows,
        colWidths=[35 * mm, 145 * mm],
    )

    terms_table.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.45, colors.HexColor("#C7D0DA")),
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F0F3F7")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))

    story.append(terms_table)
    story.append(Spacer(1, 12 * mm))

    # --------------------------------------------------
    # SIGNATURES
    # --------------------------------------------------

    signature_rows = [
        [
            Paragraph("<b>Customer Signature</b>", normal),
            Paragraph(f"<b>For {safe(company_name)}</b>", right),
        ],
        [
            Paragraph("<br/><br/><br/>________________________", normal),
            Paragraph("<br/><br/><br/>________________________", right),
        ],
        [
            Paragraph("Name / Date", small),
            Paragraph("Authorised Signatory", right),
        ],
    ]

    signature_table = Table(
        signature_rows,
        colWidths=[90 * mm, 90 * mm],
    )

    signature_table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))

    story.append(signature_table)

    # Generate the PDF.
    doc.build(story)

    return response




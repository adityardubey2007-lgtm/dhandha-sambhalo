from django.urls import path
from .views import (
    sale_orders_list_page, sale_order_create_page, sale_order_detail_page,
    sale_order_confirm, sale_order_cancel, sale_order_reset_to_draft,
    sale_order_line_add_page, sale_order_line_detail_page, sale_order_line_remove,
    sale_order_quotation_pdf
)

urlpatterns = [
    path("", sale_orders_list_page, name="sale-orders-list"),
    path("create/", sale_order_create_page, name="sale-order-create"),
    path("<int:pk>/", sale_order_detail_page, name="sale-order-detail-page"),

    path("<int:pk>/confirm/", sale_order_confirm, name="sale-order-confirm"),
    path("<int:pk>/cancel/", sale_order_cancel, name="sale-order-cancel"),
    path("<int:pk>/reset-to-draft/", sale_order_reset_to_draft, name="sale-order-reset-to-draft"),
    path("<int:pk>/quotation-pdf/", sale_order_quotation_pdf, name="sale-order-quotation-pdf"),

    path("<int:sale_order_pk>/lines/add/", sale_order_line_add_page, name="sale-order-line-add"),
    path("lines/<int:pk>/", sale_order_line_detail_page, name="sale-order-line-detail-page"),
    path("lines/<int:pk>/remove/", sale_order_line_remove, name="sale-order-line-remove"),
]

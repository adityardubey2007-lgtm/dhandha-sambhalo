from django.urls import path

from . import views

urlpatterns = [
    # ---- Purchase requests
    path("requests/", views.purchase_requests_list_page, name="purchase-requests-list"),
    path("requests/create/", views.purchase_request_create_page, name="purchase-request-create"),
    path("requests/<int:pk>/", views.purchase_request_detail_page, name="purchase-request-detail-page"),
    path("requests/<int:purchase_request_pk>/lines/add/", views.purchase_request_line_add_page, name="purchase-request-line-add"),
    path("requests/lines/<int:pk>/", views.purchase_request_line_detail_page, name="purchase-request-line-detail-page"),
    path("requests/lines/<int:pk>/remove/", views.purchase_request_line_remove, name="purchase-request-line-remove"),
    path("requests/lines/<int:pk>/confirm/", views.purchase_request_line_confirm, name="purchase-request-line-confirm"),

    # ---- Purchase orders
    path("orders/", views.purchase_orders_list_page, name="purchase-orders-list"),
    path("orders/create/", views.purchase_order_create_page, name="purchase-order-create"),
    path("orders/<int:pk>/", views.purchase_order_detail_page, name="purchase-order-detail-page"),
    path("orders/<int:pk>/confirm/", views.purchase_order_confirm, name="purchase-order-confirm"),
    path("orders/<int:pk>/cancel/", views.purchase_order_cancel, name="purchase-order-cancel"),
    path("orders/<int:pk>/reset-to-draft/", views.purchase_order_reset_to_draft, name="purchase-order-reset-to-draft"),
    path("orders/<int:purchase_order_pk>/lines/add/", views.purchase_order_line_add_page, name="purchase-order-line-add"),
    path("orders/lines/<int:pk>/", views.purchase_order_line_detail_page, name="purchase-order-line-detail-page"),
    path("orders/lines/<int:pk>/remove/", views.purchase_order_line_remove, name="purchase-order-line-remove"),
]

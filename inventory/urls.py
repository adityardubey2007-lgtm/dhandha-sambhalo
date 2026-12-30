from django.urls import path

from . import views

urlpatterns = [
    # Warehouses
    path("warehouses/", views.warehouses_list_page, name="warehouses-list"),
    path("warehouses/create/", views.warehouse_form_page, name="warehouse-create"),
    path("warehouses/<int:pk>/", views.warehouse_form_page, name="warehouse-detail-page"),

    # Locations
    path("locations/", views.locations_list_page, name="locations-list"),
    path("locations/create/", views.location_form_page, name="location-create"),
    path("locations/<int:pk>/", views.location_form_page, name="location-detail-page"),

    # Stock
    path("stock/", views.stock_list_page, name="stock-list"),

    path("moves/", views.stock_moves_list_page, name="stock-moves-list"),
    path("moves/from-sale-order/<int:sale_order_pk>/", views.stock_move_create_from_sale_order, name="stock-move-create-from-sale-order"),
    path("moves/from-purchase-order/<int:purchase_order_pk>/", views.stock_move_create_from_purchase_order, name="stock-move-create-from-purchase-order"),
    path("moves/<int:pk>/", views.stock_move_detail_page, name="stock-move-detail-page"),

]

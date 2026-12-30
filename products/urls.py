from django.urls import path
from .views import products_list_page, products_create_page, products_detail_page, product_variant_add_page, product_variant_generate, product_variant_detail_page, category_list_page, category_detail_page, category_create_page, unit_list_page, unit_detail_page, unit_create_page, tax_list_page, tax_detail_page, tax_create_page, combo_item_add_page, combo_item_remove
urlpatterns = [
    path("", products_list_page, name="products-list"),
    path("create/", products_create_page, name="products_create"),
    path("categories/", category_list_page, name="category-list"),
    path("categories/create/", category_create_page, name="category_create"),
    path("categories/<int:pk>/", category_detail_page, name="category-detail-page"),
    path("units/", unit_list_page, name="unit-list"),
    path("units/create/", unit_create_page, name="unit_create"),
    path("units/<int:pk>/", unit_detail_page, name="unit-detail-page"),
    path("tax/", tax_list_page, name="tax-list"),
    path("tax/create/", tax_create_page, name="tax_create"),
    path("tax/<int:pk>/", tax_detail_page, name="tax-detail-page"),
    path("<int:pk>/", products_detail_page, name="products-detail-page"),
    path("<int:product_pk>/variants/add/", product_variant_add_page, name="product-variant-add"),
    path("<int:product_pk>/variants/generate/", product_variant_generate, name="product-variant-generate"),
    path("variants/<int:pk>/", product_variant_detail_page, name="product-variant-detail-page"),
    path("<int:combo_pk>/combo-items/add/", combo_item_add_page, name="combo-item-add"),
    path("combo-items/<int:pk>/remove/", combo_item_remove, name="combo-item-remove"),
]


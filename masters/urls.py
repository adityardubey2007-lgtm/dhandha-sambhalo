from django.urls import path

from . import views

urlpatterns = [
    # Countries
    path("countries/", views.countries_list_page, name="countries-list"),
    path("countries/create/", views.country_form_page, name="country-create"),
    path("countries/<int:pk>/", views.country_form_page, name="country-edit"),
    path("countries/<int:pk>/delete/", views.country_delete, name="country-delete"),

    # States
    path("states/", views.states_list_page, name="states-list"),
    path("states/create/", views.state_form_page, name="state-create"),
    path("states/<int:pk>/", views.state_form_page, name="state-edit"),
    path("states/<int:pk>/delete/", views.state_delete, name="state-delete"),
]

from django.urls import path, include
from .views import ContactsListCreateView, ContactsDetailView, ContactsUpdateView, ContactsDeleteView, contacts_list_page, contacts_create_page, contacts_detail_page, login_page, logout_page, manager_create_page, users_list_page, user_detail_page

urlpatterns = [
    path("", contacts_list_page, name="contacts-list"),
    path("login/", login_page, name="login"),
    path("logout/", logout_page, name="logout"),
    path("managers/create/", manager_create_page, name="manager-create-page"),
    path("users/", users_list_page, name="users-list"),
    path("users/<int:pk>/", user_detail_page, name="user-detail-page"),
    path("create/", contacts_create_page, name="contacts_create"),
    path("<int:pk>/", contacts_detail_page, name="contacts-detail-page"),
    path("api/create/", ContactsListCreateView.as_view(), name="contacts-list-create"),
    path("api/<int:pk>/", ContactsDetailView.as_view(), name="contacts-detail"),
    path("api/<int:pk>/update/", ContactsUpdateView.as_view(), name="contacts-update"),
    path("api/<int:pk>/delete/", ContactsDeleteView.as_view(), name="contacts-delete"),
]

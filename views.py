from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth import get_user_model, authenticate, login
from django.db import transaction, IntegrityError
from rest_framework import generics

from .models import Contacts, Person, Organisation
from .serializers import ContactsSerializer
User = get_user_model()
# Create your views here.
def contacts_detail_page(request, pk):
    contact = get_object_or_404(Contacts, pk=pk)
    person = None
    organisation = None
    if contact.contact_type == "person":
        person = Person.objects.filter(pk=contact.pk).first()
    elif contact.contact_type == "organisation":
        organisation = Organisation.objects.filter(pk=contact.pk).first()
    if request.method == "POST":
        if contact.contact_type =="person" and person:
            person.first_name = request.POST.get("first_name")
            person.last_name = request.POST.get("last_name")
            person.phone = request.POST.get("phone")
            person.address = request.POST.get("address")
            person.pincode = request.POST.get("pincode")
            person.date_of_birth = request.POST.get("date_of_birth") or None
            person.gender = request.POST.get("gender")
            person.nationality = request.POST.get("nationality")
            # person.is_user = request.POST.get("is_user") == "on"
            new_is_user = request.POST.get("is_user") == "on"

            if new_is_user:
                if person.user is None:
                    login = request.POST.get("login")
                    password = request.POST.get("password")
                    if not login or not password:
                        messages.error(request, "Login and password are required to create a user.")
                        return redirect("contacts-detail-page", pk=contact.pk)
                    if User.objects.filter(username=login).exists():
                        messages.error(request, "Login already exists. Please choose a different login.")
                        return redirect("contacts-detail-page", pk=contact.pk)
                    user = User.objects.create_user(username=login, password=password, email=person.email, first_name=person.first_name, last_name=person.last_name)
                    person.user = user
                else:
                    login = request.POST.get("login")
                    password = request.POST.get("password")
                    if login and login != person.user.username:
                        if User.objects.filter(username=login).exists():
                            messages.error(request, "Login already exists. Please choose a different login.")
                            return redirect("contacts-detail-page", pk=contact.pk)
                        person.user.username = login
                    if password:
                        person.user.set_password(password)
                person.user.email = person.email
                person.user.first_name = person.first_name
                person.user.last_name = person.last_name
                person.user.save()
            person.is_user = new_is_user
            try:
                with transaction.atomic():
                    person.save()
            except IntegrityError:
                messages.error(request, "Could not save: that phone is already used by another contact.")
        elif contact.contact_type == "organisation" and organisation:
            organisation.organisation_name = request.POST.get("organisation_name")
            organisation.phone = request.POST.get("phone")
            organisation.address = request.POST.get("address")
            organisation.pincode = request.POST.get("pincode")
            organisation.website = request.POST.get("website")
            if not organisation.gstin:
                gstin = request.POST.get("gstin")
                if gstin:
                    organisation.gstin = gstin
            if not organisation.pan_number:
                pan_number = request.POST.get("pan_number")
                if pan_number:
                    organisation.pan_number = pan_number
            if not organisation.cin:
                cin = request.POST.get("cin")
                if cin:
                    organisation.cin = cin
            if not organisation.llpin:
                llpin = request.POST.get("llpin")
                if llpin:
                    organisation.llpin = llpin
            if not organisation.incorporation_date:
                incorporation_date = request.POST.get("incorporation_date")
                if incorporation_date:
                    organisation.incorporation_date = incorporation_date
            organisation.is_user = False
            try:
                with transaction.atomic():
                    organisation.save()
            except IntegrityError:
                messages.error(request, "Could not save: that phone, GSTIN, PAN, CIN or LLPIN is already used by another contact.")

        return redirect("contacts-detail-page", pk=contact.pk)
    return render(request, "contacts_detail.html", {"contact": contact, "person": person, "organisation": organisation})

# def contacts_detail_page(request, pk):
#     contact = get_object_or_404(Contacts, pk=pk)
#     if request.method == "POST":
#         contact.first_name = request.POST.get("first_name")
#         contact.last_name = request.POST.get("last_name")
#         contact.email = request.POST.get("email")
#         contact.phone = request.POST.get("phone")
#         contact.address = request.POST.get("address")
#         contact.pincode = request.POST.get("pincode")
#         contact.contact_type = request.POST.get("contact_type")
#
#         contact.save()
#
#         return redirect("contacts-detail-page", pk=contact.pk)
#
#     return render(
#         request,
#         "contacts_detail.html",
#         {
#             "contact": contact
#         }
#     )

def contacts_list_page(request):
    contacts = Contacts.objects.all()

    return render(
        request,
        "contacts_list.html",
        {
            "contacts": contacts
        }
    )

@transaction.atomic
def contacts_create_page(request):
    if request.method == "POST":
        contact_type = request.POST.get("contact_type")
        if contact_type == "person":
            is_user = request.POST.get("is_user") == "on"
            try:
                with transaction.atomic():
                    person = Person.objects.create(
                        first_name=request.POST.get("first_name"),
                        last_name=request.POST.get("last_name"),
                        email=request.POST.get("email"),
                        phone=request.POST.get("phone"),
                        address=request.POST.get("address"),
                        pincode=request.POST.get("pincode"),
                        gender=request.POST.get("gender"),
                        date_of_birth=request.POST.get("date_of_birth") or None,
                        nationality=request.POST.get("nationality"),
                        identity_proof_type=request.POST.get("identity_proof_type"),
                        identity_proof_number=request.POST.get("identity_proof_number"),
                        address_proof_type=request.POST.get("address_proof_type"),
                        address_proof_number=request.POST.get("address_proof_number"),
                    )
            except IntegrityError:
                messages.error(request, "That email or phone is already used by another contact.")
                return redirect("contacts_create")
            if is_user:
                login = request.POST.get("login")
                password = request.POST.get("password")
                if not login or not password:
                   messages.error(request, "Login and password are required for user creation.")
                   return redirect("contacts_create")
                if User.objects.filter(username=login).exists():
                    messages.error(request, "This Login already exists. Please choose another Login.")
                    return redirect("contacts_create")
                user = User.objects.create_user(username=login, password=password, email=person.email, first_name=person.first_name, last_name=person.last_name)
                person.user = user
                person.is_user = True
                person.save()
            messages.success(request, f"Person '{person.display_name}' created successfully.")
            return redirect("contacts-list")
        elif contact_type == "organisation":
            try:
                with transaction.atomic():
                    organisation = Organisation.objects.create(
                        email=request.POST.get("email"),
                        phone=request.POST.get("phone"),
                        address=request.POST.get("address"),
                        pincode=request.POST.get("pincode"),
                        organisation_name=request.POST.get("organisation_name"),
                        gstin=request.POST.get("gstin"),
                        pan_number=request.POST.get("pan_number"),
                        cin=request.POST.get("cin"),
                        llpin=request.POST.get("llpin"),
                        website=request.POST.get("website"),
                        incorporation_date=request.POST.get("incorporation_date") or None,
                    )
            except IntegrityError:
                messages.error(request, "That email, phone, GSTIN, PAN, CIN or LLPIN is already used by another contact.")
                return redirect("contacts_create")
            messages.success(request, f"Organisation '{organisation.display_name}' created successfully.")
            return redirect("contacts-list")
    return render(request, "contacts_create.html")


class ContactsListCreateView(generics.ListCreateAPIView):
    queryset = Contacts.objects.all()
    serializer_class = ContactsSerializer

class ContactsDetailView(generics.RetrieveAPIView):
    queryset = Contacts.objects.all()
    serializer_class = ContactsSerializer

class ContactsUpdateView(generics.UpdateAPIView):
    queryset = Contacts.objects.all()
    serializer_class = ContactsSerializer

class ContactsDeleteView(generics.DestroyAPIView):
    queryset = Contacts.objects.all()
    serializer_class = ContactsSerializer

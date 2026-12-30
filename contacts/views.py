from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth import get_user_model, authenticate, login as auth_login, logout as auth_logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import Group
from django.db import transaction, IntegrityError
from rest_framework import generics

from masters.models import Country, State
from .models import Contacts, Person, Organisation, DeliveryAddress, InvoiceAddress
from .serializers import ContactsSerializer
User = get_user_model()


def is_manager(user):
    return user.is_authenticated and user.groups.filter(name="Manager").exists()


def can_manage_login(user):
    """Only a superuser or a Manager is allowed to turn a Person into a user
    (create/change their login). A plain logged-in User is not."""
    return user.is_authenticated and (user.is_superuser or is_manager(user))

def can_edit_target_user(actor, target):
    """Who is allowed to open/edit a given user's management page.
    - A superuser can manage anyone.
    - A Manager can only manage plain Users - never another Manager or a
      Superuser. This is what keeps 'only a superuser can create/control
      managers' true everywhere, not just on the creation page.
    """
    if not can_manage_login(actor):
        return False
    if actor.is_superuser:
        return True
    return not target.is_superuser and not is_manager(target)

def _location_context():
    """State/Country dropdown options used by the create and detail pages."""
    return {
        "states": State.objects.all().order_by("name"),
        "countries": Country.objects.all().order_by("name"),
    }

def _apply_location(contact, request):
    """Copy the posted state/country onto the contact (only if provided)."""
    state_id = request.POST.get("state")
    country_id = request.POST.get("country")
    if state_id:
        contact.state_id = state_id
    if country_id:
        contact.country_id = country_id

# ---------------------------------------------------------------------------
# Delivery / invoice addresses - managed ONLY from the organisation part of a
# contact (create form + organisation detail page). There is deliberately no
# separate view, url or admin page for creating or editing them.
# ---------------------------------------------------------------------------

ADDRESS_FIELDS = ("address", "pincode", "city", "state", "country")
ADDRESS_KINDS = {
    "delivery": (DeliveryAddress, "delivery_addresses"),
    "invoice": (InvoiceAddress, "invoice_addresses"),
}

def _parse_address_rows(request, prefix, label):
    """Read the repeated address rows posted by the organisation form.

    Returns (rows, error). Completely blank rows are ignored; a half-filled
    row or an invalid state/country returns an error message and nothing is
    saved.
    """
    columns = {f: request.POST.getlist(f"{prefix}_{f}") for f in ("id",) + ADDRESS_FIELDS}
    valid_states = {str(pk) for pk in State.objects.values_list("pk", flat=True)}
    valid_countries = {str(pk) for pk in Country.objects.values_list("pk", flat=True)}

    rows = []
    for i in range(len(columns["address"])):
        row = {f: (columns[f][i].strip() if i < len(columns[f]) else "") for f in columns}
        if not any(row[f] for f in ADDRESS_FIELDS):
            continue
        if not all(row[f] for f in ADDRESS_FIELDS):
            return rows, f"{label} {i + 1}: address, pincode, city, state and country are all required."
        if len(row["pincode"]) > 10 or len(row["city"]) > 100:
            return rows, f"{label} {i + 1}: pincode or city is too long."
        if row["state"] not in valid_states or row["country"] not in valid_countries:
            return rows, f"{label} {i + 1}: please select a valid state and country."
        rows.append(row)
    return rows, None

def _save_address_rows(organisation, kind, rows, prune=True):
    """Make the organisation's addresses of this kind match the posted rows:
    update rows that carry one of its own ids, create the rest, and remove
    any existing address that is no longer posted."""
    model, relation = ADDRESS_KINDS[kind]
    manager = getattr(organisation, relation)
    existing = {str(a.pk): a for a in manager.all()}
    kept = set()

    for row in rows:
        obj = existing.get(row["id"])
        is_new = obj is None
        if is_new:
            already_there = manager.filter(
                address=row["address"],
                pincode=row["pincode"],
                city=row["city"],
                state_id=row["state"],
                country_id=row["country"],
            ).exists()
            if already_there:
                continue
            obj = model()
        else:
            kept.add(row["id"])
        obj.address = row["address"]
        obj.pincode = row["pincode"]
        obj.city = row["city"]
        obj.state_id = row["state"]
        obj.country_id = row["country"]
        obj.save()
        if is_new:
            manager.add(obj)

    for pk, obj in existing.items():
        # if pk not in kept:
        #     manager.remove(obj)
        #     if not obj.organisations.exists():
        #         obj.delete()
        if prune and pk not in kept:
            manager.remove(obj)
            if not obj.organisations.exists():
                try:
                    obj.delete()
                except ProtectedError:
                    pass

def _parse_organisation_addresses(request):
    delivery, err = _parse_address_rows(request, "delivery", "Delivery address")
    if err:
        return None, None, err
    invoice, err = _parse_address_rows(request, "invoice", "Invoice address")
    return delivery, invoice, err

def _user_role(user):
    if user.is_superuser:
        return "Superuser"
    if is_manager(user):
        return "Manager"
    return "User"

# ---------------------------------------------------------------------------
# Auth: login / logout
# ---------------------------------------------------------------------------

@login_required(login_url="login")
def users_list_page(request):
    if not can_manage_login(request.user):
        messages.error(request, "You don't have permission to view users.")
        return redirect("contacts-list")

    users = []
    for u in User.objects.all().order_by("username"):
        users.append({
            "id": u.id,
            "username": u.username,
            "first_name": u.first_name,
            "last_name": u.last_name,
            "email": u.email,
            "role": _user_role(u),
            "is_active": u.is_active,
            "date_joined": u.date_joined,
            "person": getattr(u, "person_profile", None),
        })

    return render(request, "users_list.html", {
        "users": users,
        "can_manage_login": True,
    })

@login_required(login_url="login")
def user_detail_page(request, pk):
    target_user = get_object_or_404(User, pk=pk)
    if not can_manage_login(request.user):
        messages.error(request, "You don't have permission to view user details.")
        return redirect("contacts-list")

    if not can_edit_target_user(request.user, target_user):
        messages.error(request, "You don't have permission to edit this user.")
        return redirect("users-list")

    can_change_role = request.user.is_superuser and not target_user.is_superuser

    if request.method == 'POST':
        target_user.first_name = request.POST.get("first_name", "")
        target_user.last_name = request.POST.get("last_name", "")
        target_user.email = request.POST.get("email", "")
        target_user.is_active = request.POST.get("is_active") == "on"

        password = request.POST.get("password", "")
        if password:
            target_user.set_password(password)

        if can_change_role:
            manager_group, _ = Group.objects.get_or_create(name="Manager")
            if request.POST.get("is_manager") == "on":
                target_user.groups.add(manager_group)
            else:
                target_user.groups.remove(manager_group)

        try:
            with transaction.atomic():
                target_user.save()
        except IntegrityError:
            messages.error(request, "An error occurred while saving the user.")
            return redirect("user-detail-page", pk=target_user.pk)
        messages.success(request, "User details updated successfully.")
        return redirect("user-detail-page", pk=target_user.pk)
    return render(request, "user_detail.html", {
        "target_user": target_user,
        "can_change_role": can_change_role,
        "can_manage_login": True,
        "role": _user_role(target_user),
        "is_manager_flag": is_manager(target_user),
        "person": getattr(target_user, "person_profile", None)
    })

def login_page(request):
    if request.method == "POST":
        username = request.POST.get("username")
        password = request.POST.get("password")
        user = authenticate(request, username=username, password=password)
        if user is not None:
            auth_login(request, user)
            return redirect("contacts-list")
        messages.error(request, "Invalid username or password.")
        return redirect("login")
    return render(request, "login.html")

def logout_page(request):
    auth_logout(request)
    return redirect("login")

# ---------------------------------------------------------------------------
# Manager creation - superuser only
# ---------------------------------------------------------------------------

@login_required(login_url="login")
def manager_create_page(request):
    if not request.user.is_superuser:
        messages.error(request, "Only a superuser can create managers.")
        return redirect("contacts-list")

    if request.method == "POST":
        username = request.POST.get("username")
        password = request.POST.get("password")
        first_name = request.POST.get("first_name")
        last_name = request.POST.get("last_name")
        email = request.POST.get("email")

        if not username or not password:
            messages.error(request, "Username and password are required.")
            return redirect("manager-create-page")

        if User.objects.filter(username=username).exists():
            messages.error(request, "This username already exists. Please choose another.")
            return redirect("manager-create-page")

        manager_user = User.objects.create_user(
            username=username,
            password=password,
            email=email,
            first_name=first_name,
            last_name=last_name,
        )
        manager_group, _ = Group.objects.get_or_create(name="Manager")
        manager_user.groups.add(manager_group)
        manager_user.save()

        messages.success(request, f"Manager '{username}' created successfully.")
        return redirect("contacts-list")

    return render(request, "manager_create.html", {"can_manage_login": can_manage_login(request.user)})

# Create your views here.
@login_required(login_url="login")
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
            person.city = request.POST.get("city")
            _apply_location(person, request)
            person.date_of_birth = request.POST.get("date_of_birth") or None
            person.gender = request.POST.get("gender")
            person.nationality = request.POST.get("nationality")

            # Only a superuser/manager may create or change a login for this
            # person. A plain "User" never gets this field rendered in the
            # form at all, but we never trust that alone - the POST data is
            # ignored server-side too if the role doesn't allow it.
            if can_manage_login(request.user):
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
            # else: is_user/user are left exactly as they were - a plain
            # User has no way, via this form, to see or touch this field.

            try:
                with transaction.atomic():
                    person.save()
            except IntegrityError:
                messages.error(request, "Could not save: that phone is already used by another contact.")
        elif contact.contact_type == "organisation" and organisation:
            delivery_rows, invoice_rows, address_error = _parse_organisation_addresses(request)
            if address_error:
                messages.error(request, address_error)
                return redirect("contacts-detail-page", pk=contact.pk)
            organisation.organisation_name = request.POST.get("organisation_name")
            organisation.phone = request.POST.get("phone")
            organisation.address = request.POST.get("address")
            organisation.pincode = request.POST.get("pincode")
            organisation.city = request.POST.get("city")
            _apply_location(organisation, request)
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
                    _save_address_rows(organisation, "delivery", delivery_rows)
                    _save_address_rows(organisation, "invoice", invoice_rows)
            except IntegrityError:
                messages.error(request, "Could not save: that phone, GSTIN, PAN, CIN or LLPIN is already used by another contact.")

        return redirect("contacts-detail-page", pk=contact.pk)
    return render(request, "contacts_detail.html", {
        "contact": contact,
        "person": person,
        "organisation": organisation,
        "can_manage_login": can_manage_login(request.user),
        **_location_context(),
    })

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

@login_required(login_url="login")
def contacts_list_page(request):
    # contacts = Contacts.objects.all()
    contacts = Contacts.objects.select_related("state", "country")

    return render(
        request,
        "contacts_list.html",
        {
            "contacts": contacts,
            "can_manage_login": can_manage_login(request.user),
        }
    )

@login_required(login_url="login")
@transaction.atomic
def contacts_create_page(request):
    if request.method == "POST":
        contact_type = request.POST.get("contact_type")
        state_id = request.POST.get("state")
        country_id = request.POST.get("country")
        if contact_type in ("person", "organisation") and not (state_id and country_id):
            messages.error(request, "Please select both State and Country.")
            return redirect("contacts_create")
        if contact_type == "person":
            allowed_to_set_login = can_manage_login(request.user)
            is_user = allowed_to_set_login and (request.POST.get("is_user") == "on")
            # Only a superuser can ever mark a newly-created login as a
            # Manager - and only meaningful when a login is being created.
            make_manager = request.user.is_superuser and is_user and (request.POST.get("is_manager") == "on")
            try:
                with transaction.atomic():
                    person = Person.objects.create(
                        first_name=request.POST.get("first_name"),
                        last_name=request.POST.get("last_name"),
                        email=request.POST.get("email"),
                        phone=request.POST.get("phone"),
                        address=request.POST.get("address"),
                        pincode=request.POST.get("pincode"),
                        city=request.POST.get("city"),
                        state_id=state_id,
                        country_id=country_id,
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

                if make_manager:
                    manager_group, _ = Group.objects.get_or_create(name="Manager")
                    user.groups.add(manager_group)

            messages.success(request, f"Person '{person.display_name}' created successfully.")
            return redirect("contacts-list")
        elif contact_type == "organisation":
            delivery_rows, invoice_rows, address_error = _parse_organisation_addresses(request)
            if address_error:
                messages.error(request, address_error)
                return redirect("contacts_create")
            try:
                with transaction.atomic():
                    organisation = Organisation.objects.create(
                        email=request.POST.get("email"),
                        phone=request.POST.get("phone"),
                        address=request.POST.get("address"),
                        pincode=request.POST.get("pincode"),
                        city=request.POST.get("city"),
                        state_id=state_id,
                        country_id=country_id,
                        organisation_name=request.POST.get("organisation_name"),
                        gstin=request.POST.get("gstin"),
                        pan_number=request.POST.get("pan_number"),
                        cin=request.POST.get("cin"),
                        llpin=request.POST.get("llpin"),
                        website=request.POST.get("website"),
                        incorporation_date=request.POST.get("incorporation_date") or None,
                    )
                    _save_address_rows(organisation, "delivery", delivery_rows, prune=False)
                    _save_address_rows(organisation, "invoice", invoice_rows, prune=False)
                    # organisation.save()
            except IntegrityError:
                messages.error(request, "That email, phone, GSTIN, PAN, CIN or LLPIN is already used by another contact.")
                return redirect("contacts_create")
            messages.success(request, f"Organisation '{organisation.display_name}' created successfully.")
            return redirect("contacts-list")
        else:
            messages.error(request, "Please select a valid contact type (Person or Organisation).")
            return redirect("contacts_create")
    return render(request, "contacts_create.html", {"can_manage_login": can_manage_login(request.user), **_location_context()})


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

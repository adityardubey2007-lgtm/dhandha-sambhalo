from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.db.models import Count, ProtectedError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .models import Country, State

# Create your views here.

def can_manage_masters(user):
    """Everyone who is logged in can view countries/states; only a superuser
    or a Manager can create, edit or delete them."""
    return user.is_authenticated and (
        user.is_superuser or user.groups.filter(name="Manager").exists()
    )


def _deny(request, redirect_name):
    messages.error(request, "You don't have permission to change countries or states.")
    return redirect(redirect_name)


# ---------------------------------------------------------------------------
# Countries
# ---------------------------------------------------------------------------

@login_required(login_url="login")
def countries_list_page(request):
    countries = Country.objects.annotate(state_count=Count("states")).order_by("name")
    return render(request, "country_list.html", {
        "countries": countries,
        "can_manage": can_manage_masters(request.user),
    })


@login_required(login_url="login")
def country_form_page(request, pk=None):
    """Create (pk is None) or edit a country."""
    if not can_manage_masters(request.user):
        return _deny(request, "countries-list")

    country = get_object_or_404(Country, pk=pk) if pk else None
    form = {
        "name": country.name if country else "",
        "short_name": country.short_name if country else "",
    }

    if request.method == "POST":
        form = {
            "name": request.POST.get("name", "").strip(),
            "short_name": request.POST.get("short_name", "").strip(),
        }
        others = Country.objects.exclude(pk=country.pk) if country else Country.objects.all()
        error = None
        if not form["name"] or not form["short_name"]:
            error = "Name and short name are both required."
        elif others.filter(name__iexact=form["name"]).exists():
            error = "A country with this name already exists."
        elif others.filter(short_name__iexact=form["short_name"]).exists():
            error = "A country with this short name already exists."

        if not error:
            try:
                with transaction.atomic():
                    if country is None:
                        country = Country()
                    country.name = form["name"]
                    country.short_name = form["short_name"]
                    country.save()
            except IntegrityError:
                error = "Could not save: name or short name is already used."
            else:
                messages.success(request, f"Country '{country.name}' saved successfully.")
                return redirect("countries-list")
        messages.error(request, error)

    return render(request, "country_form.html", {"country": country, "form": form})


@require_POST
@login_required(login_url="login")
def country_delete(request, pk):
    if not can_manage_masters(request.user):
        return _deny(request, "countries-list")
    country = get_object_or_404(Country, pk=pk)
    try:
        with transaction.atomic():
            country.delete()
    except ProtectedError:
        messages.error(
            request,
            f"Cannot delete '{country.name}': it (or one of its states) is used by existing contacts.",
        )
    else:
        messages.success(request, f"Country '{country.name}' deleted (and its states).")
    return redirect("countries-list")


# ---------------------------------------------------------------------------
# States
# ---------------------------------------------------------------------------

@login_required(login_url="login")
def states_list_page(request):
    states = State.objects.select_related("country").order_by("country__name", "name")
    selected_country = request.GET.get("country", "")
    if selected_country.isdigit():
        states = states.filter(country_id=selected_country)
    return render(request, "state_list.html", {
        "states": states,
        "countries": Country.objects.order_by("name"),
        "selected_country": selected_country,
        "can_manage": can_manage_masters(request.user),
    })


@login_required(login_url="login")
def state_form_page(request, pk=None):
    """Create (pk is None) or edit a state."""
    if not can_manage_masters(request.user):
        return _deny(request, "states-list")

    state = get_object_or_404(State, pk=pk) if pk else None
    form = {
        "name": state.name if state else "",
        "short_name": state.short_name if state else "",
        "country": str(state.country_id) if state else request.GET.get("country", ""),
    }

    if request.method == "POST":
        form = {
            "name": request.POST.get("name", "").strip(),
            "short_name": request.POST.get("short_name", "").strip(),
            "country": request.POST.get("country", ""),
        }
        others = State.objects.exclude(pk=state.pk) if state else State.objects.all()
        error = None
        if not (form["name"] and form["short_name"] and form["country"]):
            error = "Name, short name and country are all required."
        elif not Country.objects.filter(pk=form["country"] or 0).exists():
            error = "Please select a valid country."
        elif others.filter(name__iexact=form["name"]).exists():
            error = "A state with this name already exists."
        elif others.filter(short_name__iexact=form["short_name"]).exists():
            error = "A state with this short name already exists."

        if not error:
            try:
                with transaction.atomic():
                    if state is None:
                        state = State()
                    state.name = form["name"]
                    state.short_name = form["short_name"]
                    state.country_id = form["country"]
                    state.save()
            except IntegrityError:
                error = "Could not save: name or short name is already used."
            else:
                messages.success(request, f"State '{state.name}' saved successfully.")
                return redirect("states-list")
        messages.error(request, error)

    return render(request, "state_form.html", {
        "state": state,
        "form": form,
        "countries": Country.objects.order_by("name"),
    })


@require_POST
@login_required(login_url="login")
def state_delete(request, pk):
    if not can_manage_masters(request.user):
        return _deny(request, "states-list")
    state = get_object_or_404(State, pk=pk)
    try:
        with transaction.atomic():
            state.delete()
    except ProtectedError:
        messages.error(request, f"Cannot delete '{state.name}': it is used by existing contacts.")
    else:
        messages.success(request, f"State '{state.name}' deleted.")
    return redirect("states-list")

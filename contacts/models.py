from django.db import models, transaction
from django.core.exceptions import ValidationError
from django.conf import settings

from masters.models import Country, State

# Create your models here.
class Contacts(models.Model):
    CONTACT_TYPE_CHOICES = [
        ("person", "Person"),
        ("organisation", "Organisation"),
    ]

    name = models.CharField(max_length=200, blank=True, editable=False)

    email = models.EmailField(unique=True)
    phone = models.CharField(max_length=20, unique=True)
    address = models.TextField(blank=True)
    city = models.CharField(max_length=100, blank=True, default="Unknown")
    state = models.ForeignKey(State, on_delete=models.PROTECT, related_name='State', default=False)
    country = models.ForeignKey(Country, on_delete=models.PROTECT, related_name='Country', default=False)
    pincode = models.CharField(max_length=10, blank=True)
    created_on = models.DateTimeField(auto_now_add=True)
    is_user = models.BooleanField(default=False)
    contact_type = models.CharField(max_length=50, choices=CONTACT_TYPE_CHOICES, blank=True)

    def clean(self):
        if self.contact_type == "organisation" and self.is_user:
            raise ValidationError({
                "is_user": "An organisation cannot be a user."
            })

    @property
    def display_name(self):
        return self.name or "Contact"

    def __str__(self):
        return self.display_name


class Person(Contacts):

    GENDER_CHOICES = [
        ("male", "Male"),
        ("female", "Female"),
        ("other", "Other"),
        ("prefer_not_to_say", "Prefer not to say"),
    ]

    first_name = models.CharField(max_length=100, default="Unknown")
    last_name = models.CharField(max_length=100, default="tiwari")

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="person_profile"
    )
    gender = models.CharField(max_length=30, choices=GENDER_CHOICES, blank=True)
    date_of_birth = models.DateField(null=True, blank=True)
    nationality = models.CharField(max_length=100, default="Indian", blank=True)
    identity_proof_type = models.CharField(max_length=100, blank=True)
    identity_proof_number = models.CharField(max_length=100, blank=True)
    address_proof_type = models.CharField(max_length=100, blank=True)
    address_proof_number = models.CharField(max_length=100, blank=True)

    def clean(self):
        super().clean()
        if self.is_user and self.user_id is None:
            raise ValidationError({
                "is_user": "is_user can only be True when a linked login (user) exists."
            })

    def save(self, *args, **kwargs):
        self.contact_type = "person"
        self.name = f"{self.first_name} {self.last_name}".strip()
        super().save(*args, **kwargs)

class DeliveryAddress(models.Model):
    address = models.TextField()
    pincode = models.CharField(max_length=10)
    city = models.CharField(max_length=100)
    state = models.ForeignKey(State, on_delete=models.PROTECT, related_name="+")
    country = models.ForeignKey(Country, on_delete=models.PROTECT, related_name="+")

    class Meta:
        verbose_name_plural = "Delivery addresses"

    def __str__(self):
        return f"{self.address[:40]}, {self.city} - {self.pincode}"


class InvoiceAddress(models.Model):
    address = models.TextField()
    pincode = models.CharField(max_length=10)
    city = models.CharField(max_length=100)
    state = models.ForeignKey(State, on_delete=models.PROTECT, related_name="+")
    country = models.ForeignKey(Country, on_delete=models.PROTECT, related_name="+")

    class Meta:
        verbose_name_plural = "Invoice addresses"

    def __str__(self):
        return f"{self.address[:40]}, {self.city} - {self.pincode}"


class Organisation(Contacts):

    organisation_name = models.CharField(max_length=200)
    gstin = models.CharField(max_length=15, unique=True, null=True, blank=True)
    pan_number = models.CharField(max_length=10, unique=True, null=True, blank=True)
    cin = models.CharField(max_length=21, unique=True, null=True, blank=True)
    llpin = models.CharField(max_length=7, unique=True, null=True, blank=True)
    website = models.URLField(blank=True)
    incorporation_date = models.DateField(null=True, blank=True)
    delivery_addresses = models.ManyToManyField(
        DeliveryAddress, blank=True, related_name="organisations"
    )
    invoice_addresses = models.ManyToManyField(
        InvoiceAddress, blank=True, related_name="organisations"
    )

    def save(self, *args, **kwargs):
        is_new = self._state.adding
        self.contact_type = "organisation"
        self.is_user = False
        self.name = self.organisation_name
        for field in ("gstin", "pan_number", "cin", "llpin"):
            if getattr(self, field) == "":
                setattr(self, field, None)
        with transaction.atomic():
            super().save(*args, **kwargs)
            if is_new:
                self._create_default_addresses()

    def _create_default_addresses(self):
        """When an organisation is first created, its own address also becomes
        its first delivery address and its first invoice address. This runs
        only once (on creation), so later edits to the organisation's address
        never touch or re-create these addresses."""
        address = (self.address or "").strip()
        pincode = (self.pincode or "").strip()
        city = (self.city or "").strip()
        if not (address and pincode and city and self.state_id and self.country_id):
            return  # incomplete address - nothing sensible to copy

        values = {
            "address": address,
            "pincode": pincode,
            "city": city,
            "state_id": self.state_id,
            "country_id": self.country_id,
        }
        self.delivery_addresses.add(DeliveryAddress.objects.create(**values))
        self.invoice_addresses.add(InvoiceAddress.objects.create(**values))


    # def save(self, *args, **kwargs):
    #     self.contact_type = "organisation"
    #     self.is_user = False
    #     self.name = self.organisation_name
    #     for field in ("gstin", "pan_number", "cin", "llpin"):
    #         if getattr(self, field) == "":
    #             setattr(self, field, None)
    #     super().save(*args, **kwargs)

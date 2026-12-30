from django.contrib import admin
from .models import Contacts, Person, Organisation

# Register your models here.
admin.site.register(Contacts)
admin.site.register(Person)
admin.site.register(Organisation)

from rest_framework import serializers
from .models import Contacts


class ContactsSerializer(serializers.ModelSerializer):
    class Meta:
        model = Contacts
        fields = [
            "id",
            "display_name",
            "first_name",
            "last_name",
            "email",
            "phone",
            "address",
            "pincode",
            "city",
            "created_on",
            "is_user",
            "contact_type",
        ]
        read_only_fields = ["id", "display_name", "created_on"]

from django.db import models

# Create your models here.
class Country(models.Model):
    name = models.CharField(unique=True)
    short_name = models.CharField(unique=True)

    def __str__(self):
        return self.name

class State(models.Model):
    name = models.CharField(unique=True)
    short_name = models.CharField(unique=True)
    country = models.ForeignKey(Country, on_delete=models.CASCADE, related_name="states")

    def __str__(self):
        return self.name

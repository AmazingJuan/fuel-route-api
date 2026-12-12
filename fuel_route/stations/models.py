from django.db import models
from django.db.models import Q

from fuel_route.core.models import TimeStampedModel


class GeocodeSource(models.TextChoices):
    GAZETTEER = "gazetteer", "US Census Gazetteer"
    NOMINATIM = "nominatim", "OpenStreetMap Nominatim (one-off batch)"


class Station(TimeStampedModel):
    """A truck stop with its current retail diesel price.

    Coordinates are the centroid of the station's city: the source file only
    has highway-exit addresses, so city-level precision is the honest best.
    """

    opis_id = models.PositiveIntegerField("OPIS truckstop ID", unique=True)
    name = models.CharField(max_length=255)
    address = models.CharField(max_length=255, blank=True)
    city = models.CharField(max_length=128)
    state = models.CharField(max_length=2)
    rack_id = models.PositiveIntegerField("OPIS rack ID", null=True, blank=True)
    retail_price = models.DecimalField("retail price (USD/gal)", max_digits=10, decimal_places=8)
    latitude = models.FloatField()
    longitude = models.FloatField()
    geocode_source = models.CharField(max_length=16, choices=GeocodeSource.choices)

    class Meta:
        ordering = ["state", "city", "name"]
        indexes = [models.Index(fields=["state", "city"], name="station_state_city_idx")]
        constraints = [
            models.CheckConstraint(condition=Q(retail_price__gt=0), name="station_price_positive"),
            models.CheckConstraint(
                condition=Q(latitude__gte=-90, latitude__lte=90)
                & Q(longitude__gte=-180, longitude__lte=180),
                name="station_coordinates_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.city}, {self.state})"

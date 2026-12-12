from typing import Any

from django.conf import settings
from rest_framework import serializers


class FuelPlanRequestSerializer(serializers.Serializer[dict[str, Any]]):
    start = serializers.CharField(
        max_length=200, help_text="'City, ST', 'City, State' or 'lat,lng' inside the USA."
    )
    finish = serializers.CharField(max_length=200, help_text="Same formats as start.")
    corridor_miles = serializers.FloatField(
        required=False,
        min_value=0.5,
        max_value=50,
        help_text="Max distance from the route for a station to be considered (default 10).",
    )
    initial_fuel_miles = serializers.FloatField(
        required=False,
        default=0.0,
        min_value=0,
        help_text="Range already in the tank at the start. 0 = starts empty (default).",
    )

    def validate_initial_fuel_miles(self, value: float) -> float:
        range_miles = settings.FUEL_ROUTE["VEHICLE_RANGE_MILES"]
        if value > range_miles:
            raise serializers.ValidationError(
                f"Must be at most the vehicle range ({range_miles:g})."
            )
        return value

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if attrs["start"].strip().casefold() == attrs["finish"].strip().casefold():
            raise serializers.ValidationError({"finish": "Must differ from start."})
        return attrs


class LocationSerializer(serializers.Serializer[Any]):
    query = serializers.CharField()
    # DRF pops declared fields off the class, so shadowing Field.label is safe.
    label = serializers.CharField(help_text="The place the query resolved to.")  # type: ignore[assignment]
    lat = serializers.FloatField()
    lng = serializers.FloatField()


class VehicleSerializer(serializers.Serializer[Any]):
    range_miles = serializers.FloatField()
    mpg = serializers.FloatField()
    tank_gallons = serializers.FloatField()


class FuelStopSerializer(serializers.Serializer[Any]):
    order = serializers.IntegerField()
    opis_id = serializers.IntegerField(help_text="OPIS truckstop ID from the price file.")
    name = serializers.CharField()
    address = serializers.CharField()
    city = serializers.CharField()
    state = serializers.CharField()
    lat = serializers.FloatField()
    lng = serializers.FloatField()
    mile_marker = serializers.FloatField(help_text="Miles from the start along the route.")
    offset_miles = serializers.FloatField(help_text="Distance from the route (city centroid).")
    price_per_gallon = serializers.DecimalField(max_digits=8, decimal_places=3)
    gallons = serializers.DecimalField(max_digits=10, decimal_places=3)
    cost = serializers.DecimalField(max_digits=12, decimal_places=2)


class MapSerializer(serializers.Serializer[Any]):
    html_url = serializers.CharField(help_text="Leaflet map of the plan (served from cache).")
    geojson = serializers.JSONField(help_text="FeatureCollection: route, start/finish, stops.")


class MetaSerializer(serializers.Serializer[Any]):
    routing_provider = serializers.CharField()
    external_calls = serializers.IntegerField(help_text="Routing API calls made by this request.")
    cache_hit = serializers.BooleanField()
    elapsed_ms = serializers.FloatField()


class FuelPlanSerializer(serializers.Serializer[Any]):
    start = LocationSerializer()
    finish = LocationSerializer()
    distance_miles = serializers.FloatField()
    duration_hours = serializers.FloatField()
    vehicle = VehicleSerializer()
    corridor_miles = serializers.FloatField()
    initial_fuel_miles = serializers.FloatField()
    stations_considered = serializers.IntegerField()
    fuel_stops = FuelStopSerializer(many=True)
    total_gallons = serializers.DecimalField(max_digits=12, decimal_places=3)
    total_cost = serializers.DecimalField(max_digits=12, decimal_places=2)
    warnings = serializers.ListField(child=serializers.CharField())
    map = MapSerializer()
    meta = MetaSerializer()

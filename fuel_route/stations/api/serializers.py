from typing import Any

from rest_framework import serializers

from fuel_route.stations.models import Station


class StationSerializer(serializers.ModelSerializer[Station]):
    class Meta:
        model = Station
        # Expose the public OPIS ID, never the sequential primary key (Two Scoops 28.28).
        fields = [
            "opis_id",
            "name",
            "address",
            "city",
            "state",
            "retail_price",
            "latitude",
            "longitude",
        ]
        read_only_fields = fields


class StationFilterSerializer(serializers.Serializer[dict[str, Any]]):
    state = serializers.RegexField(r"^[A-Za-z]{2}$", required=False)
    ordering = serializers.ChoiceField(choices=["price", "-price", "name"], required=False)

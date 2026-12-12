"""Thin API views: validate input, call the service, serialize the output."""

from typing import Any
from urllib.parse import urlencode

from django.urls import reverse
from drf_spectacular.utils import OpenApiExample, extend_schema
from rest_framework import status
from rest_framework.exceptions import APIException
from rest_framework.renderers import TemplateHTMLRenderer
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from fuel_route.routing.geojson import plan_to_feature_collection
from fuel_route.routing.services import FuelRoutePlan, plan_fuel_route

from .serializers import FuelPlanRequestSerializer, FuelPlanSerializer

PLAN_ERRORS = {
    400: {"description": "Invalid input, unknown place or location outside the USA."},
    422: {"description": "No drivable route, or a stretch longer than the vehicle range."},
    429: {"description": "Too many requests."},
    502: {"description": "The routing provider failed."},
    504: {"description": "The routing provider timed out."},
}


def _plan_from(data: dict[str, Any]) -> FuelRoutePlan:
    return plan_fuel_route(
        start=data["start"],
        finish=data["finish"],
        corridor_miles=data.get("corridor_miles"),
        initial_fuel_miles=data["initial_fuel_miles"],
    )


REQUEST_FIELDS = ("start", "finish", "corridor_miles", "initial_fuel_miles")
PLAN_FIELDS = (
    "start",
    "finish",
    "distance_miles",
    "duration_hours",
    "vehicle",
    "corridor_miles",
    "initial_fuel_miles",
    "stations_considered",
    "fuel_stops",
    "total_gallons",
    "total_cost",
    "warnings",
    "meta",
)


def _map_query(data: dict[str, Any]) -> str:
    return urlencode({key: data[key] for key in REQUEST_FIELDS if key in data})


class FuelPlanView(APIView):
    """Cheapest fuel stops between two US locations, with the route as GeoJSON."""

    @extend_schema(
        parameters=[FuelPlanRequestSerializer],
        responses={200: FuelPlanSerializer, **PLAN_ERRORS},
        summary="Plan fuel stops (query parameters)",
    )
    def get(self, request: Request) -> Response:
        return self._respond(request, request.query_params)

    @extend_schema(
        request=FuelPlanRequestSerializer,
        responses={200: FuelPlanSerializer, **PLAN_ERRORS},
        summary="Plan fuel stops (JSON body)",
        examples=[
            OpenApiExample(
                "Chicago to Los Angeles",
                value={"start": "Chicago, IL", "finish": "Los Angeles, CA"},
                request_only=True,
            )
        ],
    )
    def post(self, request: Request) -> Response:
        return self._respond(request, request.data)

    def _respond(self, request: Request, raw: Any) -> Response:
        params = FuelPlanRequestSerializer(data=raw)
        params.is_valid(raise_exception=True)
        plan = _plan_from(params.validated_data)
        map_url = f"{reverse('api:fuel_plan_map')}?{_map_query(params.validated_data)}"
        payload = {
            **{name: getattr(plan, name) for name in PLAN_FIELDS},
            "map": {
                "html_url": request.build_absolute_uri(map_url),
                "geojson": plan_to_feature_collection(plan),
            },
        }
        return Response(FuelPlanSerializer(payload).data)


class FuelPlanMapView(APIView):
    """The same plan drawn on an OpenStreetMap/Leaflet page (for humans)."""

    renderer_classes = [TemplateHTMLRenderer]
    template_name = "routing/map.html"

    @extend_schema(
        parameters=[FuelPlanRequestSerializer],
        responses={(200, "text/html"): str},
        summary="Plan fuel stops as an HTML map",
    )
    def get(self, request: Request) -> Response:
        params = FuelPlanRequestSerializer(data=request.query_params)
        if not params.is_valid():
            return Response(
                {"error": "Invalid parameters.", "details": params.errors},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            plan = _plan_from(params.validated_data)
        except APIException as exc:
            return Response({"error": str(exc.detail)}, status=exc.status_code)
        response = Response({"plan": plan, "geojson": plan_to_feature_collection(plan)})
        # OpenStreetMap tiles require a Referer: send the origin only, never the path.
        response["Referrer-Policy"] = "strict-origin-when-cross-origin"
        return response

from django.db.models import QuerySet
from drf_spectacular.utils import extend_schema
from rest_framework.generics import ListAPIView

from fuel_route.stations.models import Station

from .serializers import StationFilterSerializer, StationSerializer

ORDERING = {"price": ["retail_price", "id"], "-price": ["-retail_price", "id"], "name": ["name"]}


@extend_schema(parameters=[StationFilterSerializer], summary="List fuel stations")
class StationListView(ListAPIView):  # type: ignore[type-arg]
    """Paginated truck stops from the price file, optionally filtered by state."""

    serializer_class = StationSerializer

    def get_queryset(self) -> QuerySet[Station]:
        filters = StationFilterSerializer(data=self.request.query_params)
        filters.is_valid(raise_exception=True)
        queryset = Station.objects.all()
        if state := filters.validated_data.get("state"):
            queryset = queryset.filter(state=state.upper())
        if ordering := filters.validated_data.get("ordering"):
            queryset = queryset.order_by(*ORDERING[ordering])
        return queryset

"""Project-wide API v1 URLConf (Two Scoops 17.3.5).

Each app keeps its API code in ``<app>/api/``; this module only wires them
together under one namespace and one version prefix.
"""

from django.urls import include, path

from fuel_route.core.api import views as core_views

app_name = "api"

urlpatterns = [
    path("health/", core_views.HealthView.as_view(), name="health"),
    path("", include("fuel_route.routing.api.urls")),
    path("", include("fuel_route.stations.api.urls")),
]

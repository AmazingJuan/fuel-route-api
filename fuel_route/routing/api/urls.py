from django.urls import path

from . import views

urlpatterns = [
    path("routes/fuel-plan/", views.FuelPlanView.as_view(), name="fuel_plan"),
    path("routes/map/", views.FuelPlanMapView.as_view(), name="fuel_plan_map"),
]

from django.urls import path

from . import views

urlpatterns = [
    path("stations/", views.StationListView.as_view(), name="station_list"),
]

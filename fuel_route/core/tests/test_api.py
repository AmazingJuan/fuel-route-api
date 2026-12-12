from unittest import mock

import pytest
from django.db import connection
from django.urls import reverse


@pytest.mark.django_db
def test_health_ok(api_client):
    response = api_client.get(reverse("api:health"))
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


@pytest.mark.django_db
def test_health_reports_database_outage(api_client):
    with mock.patch.object(connection, "cursor", side_effect=Exception("down")):
        response = api_client.get(reverse("api:health"))
    assert response.status_code == 503
    assert response.json()["database"] == "unavailable"


@pytest.mark.django_db
def test_openapi_schema_and_docs_are_served(client):
    schema = client.get(reverse("schema"))
    assert schema.status_code == 200
    assert b"/api/v1/routes/fuel-plan/" in schema.content
    assert client.get(reverse("swagger_ui")).status_code == 200


def test_unknown_api_route_is_404_problem(api_client):
    response = api_client.get("/api/v1/nope/")
    assert response.status_code == 404

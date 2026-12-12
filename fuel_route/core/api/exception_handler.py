"""Consistent error bodies in the spirit of RFC 9457 (problem details)."""

from typing import Any

from rest_framework import exceptions
from rest_framework.response import Response
from rest_framework.views import exception_handler

PROBLEM_CONTENT_TYPE = "application/problem+json"


def problem_details_handler(exc: Exception, context: dict[str, Any]) -> Response | None:
    response = exception_handler(exc, context)
    if response is None:
        # Unhandled errors bubble up so Django logs them and returns a 500.
        return None

    code = "error"
    if isinstance(exc, exceptions.APIException):
        codes = exc.get_codes()
        code = codes if isinstance(codes, str) else getattr(exc, "default_code", code)

    body: dict[str, Any] = {
        "type": code,
        "title": response.status_text,
        "status": response.status_code,
    }
    if isinstance(exc, exceptions.ValidationError):
        body["detail"] = "The request has invalid fields."
        body["errors"] = response.data
    else:
        data = response.data
        body["detail"] = data.get("detail", data) if isinstance(data, dict) else data

    response.data = body
    response.content_type = PROBLEM_CONTENT_TYPE
    return response

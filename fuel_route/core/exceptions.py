"""API-facing exceptions shared across apps.

Pure domain modules raise their own plain exceptions; the service layer maps
them to these, so HTTP status codes live in exactly one place.
"""

from rest_framework import status
from rest_framework.exceptions import APIException


class LocationNotFound(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "The location could not be resolved."
    default_code = "location_not_found"


class LocationOutsideUSA(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "The location is outside the United States."
    default_code = "location_outside_usa"


class RouteNotFound(APIException):
    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    default_detail = "No drivable route exists between the two locations."
    default_code = "route_not_found"


class RouteNotFeasible(APIException):
    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    default_detail = "The trip cannot be completed with the vehicle's range."
    default_code = "route_not_feasible"


class RoutingProviderError(APIException):
    status_code = status.HTTP_502_BAD_GATEWAY
    default_detail = "The routing provider returned an error."
    default_code = "routing_provider_error"


class RoutingProviderTimeout(APIException):
    status_code = status.HTTP_504_GATEWAY_TIMEOUT
    default_detail = "The routing provider did not answer in time."
    default_code = "routing_provider_timeout"

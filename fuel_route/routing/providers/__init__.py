from functools import cache

from django.conf import settings
from django.utils.module_loading import import_string

from .base import RoutingProvider


@cache
def get_routing_provider() -> RoutingProvider:
    """The configured provider, created once per process (reuses HTTP connections)."""
    config = settings.ROUTING_PROVIDER
    provider_class = import_string(config["BACKEND"])
    provider: RoutingProvider = provider_class(
        base_url=config["BASE_URL"],
        connect_timeout=config["CONNECT_TIMEOUT"],
        read_timeout=config["READ_TIMEOUT"],
        max_retries=config["MAX_RETRIES"],
        user_agent=config["USER_AGENT"],
    )
    return provider

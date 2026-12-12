"""Minimal Nominatim client, used only by the one-off city geocoding batch.

Never called while serving requests. Follows the public usage policy:
<= 1 request/second (enforced by the caller), an identifying User-Agent and
no personal data.
"""

from __future__ import annotations

import logging

import httpx

logger = logging.getLogger(__name__)

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "spotter-fuel-route-assessment/1.0"


def build_client(timeout: float = 10.0) -> httpx.Client:
    return httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=timeout)


def geocode_city(client: httpx.Client, city: str, state: str) -> tuple[float, float] | None:
    """Return ``(lat, lng)`` for a US city, or ``None`` when not found."""
    params = {
        "city": city,
        "state": state,
        "country": "United States",
        "format": "jsonv2",
        "limit": "1",
    }
    try:
        response = client.get(NOMINATIM_URL, params=params)
        response.raise_for_status()
        results = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("nominatim.error city=%r state=%s error=%s", city, state, exc)
        return None
    if not results:
        return None
    return float(results[0]["lat"]), float(results[0]["lon"])

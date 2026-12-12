"""Parsing of free-text location queries ("Chicago, IL" or "41.88,-87.63").

Pure module: no Django imports.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .gazetteer import US_STATES

_STATE_BY_NAME = {name.lower(): code for code, name in US_STATES.items()}
_COORDINATES = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$")
_COUNTRY_SUFFIXES = {"usa", "us", "united states", "united states of america"}


@dataclass(frozen=True, slots=True)
class CityQuery:
    city: str
    state: str


@dataclass(frozen=True, slots=True)
class CoordinateQuery:
    lat: float
    lng: float


def _state_code(text: str) -> str | None:
    cleaned = text.strip().rstrip(".").lower()
    if cleaned.upper() in US_STATES:
        return cleaned.upper()
    return _STATE_BY_NAME.get(cleaned)


def parse_location_query(text: str) -> CityQuery | CoordinateQuery:
    """Parse ``"City, ST"``, ``"City, State"``, ``"City ST"`` or ``"lat,lng"``.

    Raises ``ValueError`` with a user-facing message when the text is unusable.
    """
    if not text or not text.strip():
        raise ValueError("Location is empty.")

    match = _COORDINATES.match(text)
    if match:
        lat, lng = float(match.group(1)), float(match.group(2))
        if not (-90 <= lat <= 90 and -180 <= lng <= 180):
            raise ValueError("Coordinates are out of range; expected 'lat,lng'.")
        return CoordinateQuery(lat, lng)

    parts = [part.strip() for part in text.split(",") if part.strip()]
    if len(parts) > 1 and parts[-1].lower() in _COUNTRY_SUFFIXES:
        parts.pop()

    if len(parts) >= 2:
        city, state = ", ".join(parts[:-1]), _state_code(parts[-1])
    else:
        # "Austin TX": the state is the last word(s).
        words = parts[0].split() if parts else []
        city, state = "", None
        for split_at in (len(words) - 1, len(words) - 2):
            if split_at >= 1:
                candidate = _state_code(" ".join(words[split_at:]))
                if candidate:
                    city, state = " ".join(words[:split_at]), candidate
                    break

    if not state or not city:
        raise ValueError(
            "Use 'City, ST' (a US state), 'City, State name' or 'lat,lng'; "
            f"could not read a US state from {text.strip()!r}."
        )
    return CityQuery(city, state)

"""Offline geocoding with the US Census Gazetteer (Places).

The Gazetteer lists the internal point of every incorporated place and
census-designated place in the US. Matching by normalized ``(name, state)``
geocodes truck-stop cities and user queries without any network call.

Pure module: no Django imports, so it is trivially unit-testable.
"""

from __future__ import annotations

import csv
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

US_STATES: dict[str, str] = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas",
    "CA": "California", "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware",
    "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia", "HI": "Hawaii",
    "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
    "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi",
    "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
    "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina",
    "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah",
    "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming",
}  # fmt: skip

# Census appends lowercase legal/statistical descriptors to each place name
# ("Chicago city", "Indianapolis city (balance)"). Matching is case-sensitive so
# proper names such as "Carson City" keep their capitalized word.
_CENSUS_SUFFIXES = (
    "(balance)",
    "unified government",
    "consolidated government",
    "metropolitan government",
    "metro government",
    "city and borough",
    "urban county",
    "municipality",
    "borough",
    "village",
    "city",
    "town",
    "CDP",
)
_ABBREVIATIONS = {"st": "saint", "ste": "sainte", "ft": "fort", "mt": "mount"}
_NON_ALNUM = re.compile(r"[^a-z0-9 ]+")
_SPACES = re.compile(r"\s+")

# Margin (degrees) around each state's place extents for ``contains``.
_STATE_EXTENT_MARGIN = 0.25


def normalize_place_name(name: str) -> str:
    """Lowercase, drop punctuation and expand common abbreviations."""
    text = name.lower().replace("-", " ").replace("'", "").replace(".", " ")
    text = _NON_ALNUM.sub(" ", text)
    words = [_ABBREVIATIONS.get(word, word) for word in _SPACES.split(text.strip()) if word]
    return " ".join(words)


def _strip_census_suffix(name: str) -> str:
    """Remove trailing Census descriptors, e.g. "Indianapolis city (balance)"."""
    name = name.strip()
    stripped = True
    while stripped:
        stripped = False
        for suffix in _CENSUS_SUFFIXES:
            if name.endswith(" " + suffix):
                name = name[: -len(suffix) - 1].rstrip()
                stripped = True
                break
    return name


def _derived_names(name: str) -> set[str]:
    """Looser aliases, used only when no exact name claims the key.

    "Nashville-Davidson" -> "Nashville"; "Boise City" -> "Boise".
    """
    derived = set()
    if "-" in name:
        derived.add(name.split("-", 1)[0].strip())
    if name.endswith(" City"):
        derived.add(name[: -len(" City")])
    return derived


def _compact(normalized: str) -> str:
    return normalized.replace(" ", "")


@dataclass(frozen=True, slots=True)
class Place:
    name: str
    state: str
    lat: float
    lng: float


@dataclass(frozen=True, slots=True)
class _Extent:
    min_lat: float
    max_lat: float
    min_lng: float
    max_lng: float

    def contains(self, lat: float, lng: float) -> bool:
        m = _STATE_EXTENT_MARGIN
        return (
            self.min_lat - m <= lat <= self.max_lat + m
            and self.min_lng - m <= lng <= self.max_lng + m
        )


class Gazetteer:
    """In-memory index of US places keyed by ``(normalized name, state)``."""

    def __init__(self, places: dict[tuple[str, str], Place]) -> None:
        self._places = places
        self._place_count = len(set(places.values()))
        self._extents = self._compute_extents(places.values())

    @classmethod
    def from_file(cls, path: Path) -> Gazetteer:
        # rank = (exact name?, incorporated?, land area): higher wins.
        ranked: dict[tuple[str, str], tuple[tuple[bool, bool, float], Place]] = {}

        def offer(name: str, state: str, rank: tuple[bool, bool, float], place: Place) -> None:
            normalized = normalize_place_name(name)
            for key in {(normalized, state), (_compact(normalized), state)}:
                current = ranked.get(key)
                if current is None or rank > current[0]:
                    ranked[key] = (rank, place)

        with path.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle, delimiter="|")
            for row in reader:
                row = {key.strip(): (value or "").strip() for key, value in row.items()}
                state = row["USPS"].upper()
                if state not in US_STATES:
                    continue
                display_name = _strip_census_suffix(row["NAME"])
                place = Place(
                    name=display_name,
                    state=state,
                    lat=float(row["INTPTLAT"]),
                    lng=float(row["INTPTLONG"]),
                )
                incorporated = row["LSAD"] != "57"  # 57 = census-designated place
                land = float(row["ALAND"] or 0)
                for name in {display_name, row["NAME"]}:
                    offer(name, state, (True, incorporated, land), place)
                for name in _derived_names(display_name):
                    offer(name, state, (False, incorporated, land), place)
        return cls({key: place for key, (_, place) in ranked.items()})

    @staticmethod
    def _compute_extents(places: Iterable[Place]) -> dict[str, _Extent]:
        bounds: dict[str, list[float]] = {}
        for place in places:
            b = bounds.setdefault(place.state, [place.lat, place.lat, place.lng, place.lng])
            b[0], b[1] = min(b[0], place.lat), max(b[1], place.lat)
            b[2], b[3] = min(b[2], place.lng), max(b[3], place.lng)
        return {state: _Extent(*b) for state, b in bounds.items()}

    def __len__(self) -> int:
        return self._place_count

    def lookup(self, city: str, state: str) -> Place | None:
        normalized, state = normalize_place_name(city), state.strip().upper()
        return self._places.get((normalized, state)) or self._places.get(
            (_compact(normalized), state)
        )

    def contains(self, lat: float, lng: float) -> bool:
        """Coarse check that a point lies inside some US state's place extents."""
        return any(extent.contains(lat, lng) for extent in self._extents.values())

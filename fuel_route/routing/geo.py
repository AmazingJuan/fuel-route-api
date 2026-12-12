"""Vectorized geometry on the sphere: distances, route resampling, corridor search.

Points are converted to 3D unit vectors so a KD-tree's Euclidean (chord)
distance maps exactly to great-circle distance. Pure module: numpy/scipy only.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import numpy.typing as npt
from scipy.spatial import cKDTree

EARTH_RADIUS_MILES = 3958.7613

FloatArray = npt.NDArray[np.float64]
IntArray = npt.NDArray[np.intp]


@dataclass(frozen=True, slots=True)
class RoutePath:
    """A route sampled at (roughly) uniform spacing."""

    lat: FloatArray
    lng: FloatArray
    miles: FloatArray  # cumulative distance from the origin at each sample

    @property
    def length_miles(self) -> float:
        return float(self.miles[-1])


@dataclass(frozen=True, slots=True)
class CorridorHits:
    indices: IntArray  # indices into the station arrays, sorted by mile marker
    mile_markers: FloatArray  # distance along the route to the closest point
    offset_miles: FloatArray  # distance from the route to the station


def haversine_miles(
    lat1: float | FloatArray,
    lng1: float | FloatArray,
    lat2: float | FloatArray,
    lng2: float | FloatArray,
) -> FloatArray:
    lat1, lng1, lat2, lng2 = (np.radians(v) for v in (lat1, lng1, lat2, lng2))
    a = (
        np.sin((lat2 - lat1) / 2) ** 2
        + np.cos(lat1) * np.cos(lat2) * np.sin((lng2 - lng1) / 2) ** 2
    )
    return 2 * EARTH_RADIUS_MILES * np.arcsin(np.sqrt(np.clip(a, 0.0, 1.0)))  # type: ignore[no-any-return]


def cumulative_miles(lat: FloatArray, lng: FloatArray) -> FloatArray:
    steps = haversine_miles(lat[:-1], lng[:-1], lat[1:], lng[1:])
    return np.concatenate(([0.0], np.cumsum(steps)))


def resample(lat: FloatArray, lng: FloatArray, step_miles: float) -> RoutePath:
    """Resample a polyline every ``step_miles`` (linear in lat/lng per segment).

    Long straight highway segments get intermediate points, dense urban
    stretches get thinned, so later lookups have bounded error.
    """
    lat, lng = np.asarray(lat, dtype=float), np.asarray(lng, dtype=float)
    cumulative = cumulative_miles(lat, lng)
    total = float(cumulative[-1])
    if total <= 0:
        return RoutePath(lat[:1], lng[:1], np.zeros(1))
    count = max(int(np.ceil(total / step_miles)), 1) + 1
    targets = np.linspace(0.0, total, count)
    # Drop zero-length segments so np.interp sees strictly increasing x.
    keep = np.concatenate(([True], np.diff(cumulative) > 0))
    return RoutePath(
        lat=np.interp(targets, cumulative[keep], lat[keep]),
        lng=np.interp(targets, cumulative[keep], lng[keep]),
        miles=targets,
    )


def to_unit_vectors(lat: FloatArray, lng: FloatArray) -> FloatArray:
    lat_r, lng_r = np.radians(lat), np.radians(lng)
    cos_lat = np.cos(lat_r)
    return np.column_stack((cos_lat * np.cos(lng_r), cos_lat * np.sin(lng_r), np.sin(lat_r)))


def _miles_to_chord(miles: float) -> float:
    return float(2 * np.sin(miles / (2 * EARTH_RADIUS_MILES)))


def _chord_to_miles(chord: FloatArray) -> FloatArray:
    return 2 * EARTH_RADIUS_MILES * np.arcsin(np.clip(chord / 2, 0.0, 1.0))


def stations_along_route(
    path: RoutePath, station_xyz: FloatArray, corridor_miles: float
) -> CorridorHits:
    """Stations within ``corridor_miles`` of the route, with their mile marker.

    Builds a KD-tree over the route samples (a few thousand points, < 1 ms) and
    asks, for every station at once, for its nearest sample within the corridor.
    """
    if station_xyz.shape[0] == 0:
        empty = np.empty(0)
        return CorridorHits(np.empty(0, dtype=np.intp), empty, empty)

    tree = cKDTree(to_unit_vectors(path.lat, path.lng))
    raw_chord, raw_nearest = tree.query(
        station_xyz, k=1, distance_upper_bound=_miles_to_chord(corridor_miles)
    )
    chord: FloatArray = np.asarray(raw_chord, dtype=float)
    nearest: IntArray = np.asarray(raw_nearest, dtype=np.intp)
    inside = np.flatnonzero(np.isfinite(chord))
    markers = path.miles[nearest[inside]]
    order = np.argsort(markers, kind="stable")
    return CorridorHits(
        indices=inside[order],
        mile_markers=markers[order],
        offset_miles=_chord_to_miles(chord[inside][order]),
    )

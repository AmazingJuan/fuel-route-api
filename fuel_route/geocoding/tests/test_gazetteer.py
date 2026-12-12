import pytest
from django.conf import settings

from fuel_route.geocoding.gazetteer import Gazetteer, normalize_place_name

GAZETTEER_SAMPLE = (
    "USPS|GEOID|GEOIDFQ|ANSICODE|NAME|LSAD|FUNCSTAT|ALAND|AWATER|ALAND_SQMI|AWATER_SQMI"
    "|INTPTLAT|INTPTLONG\n"
    "IL|1714000|x|x|Chicago city|25|A|589|0|227|0|41.837|-87.685\n"
    "OK|4055000|x|x|Oklahoma City city|25|A|1600|0|606|0|35.467|-97.513\n"
    "MO|2964550|x|x|St. Louis city|25|A|160|0|61|0|38.635|-90.244\n"
    "TX|4827000|x|x|Fort Worth city|25|A|900|0|347|0|32.781|-97.347\n"
    "NV|3209700|x|x|Carson City|25|A|370|0|144|0|39.152|-119.744\n"
    "TX|4800001|x|x|Springfield CDP|57|S|10|0|1|0|30.000|-95.000\n"
    "TX|4800002|x|x|Springfield town|43|A|99|0|9|0|31.000|-96.000\n"
    "PR|7200001|x|x|San Juan zona urbana|62|S|10|0|1|0|18.4|-66.0\n"
    "IN|1836003|x|x|Indianapolis city (balance)|00|F|900|0|361|0|39.776|-86.146\n"
    "TN|4752006|x|x|Nashville-Davidson metropolitan government (balance)"
    "|00|F|1|0|1|0|36.17|-86.78\n"
    "ID|1608830|x|x|Boise City city|25|A|200|0|84|0|43.600|-116.231\n"
    "AL|0145000|x|x|McCalla CDP|57|S|10|0|1|0|33.33|-87.03\n"
    "IL|1742067|x|x|LaSalle city|25|A|10|0|1|0|41.35|-89.09\n"
)


@pytest.fixture
def gazetteer(tmp_path):
    path = tmp_path / "gaz.txt"
    path.write_text(GAZETTEER_SAMPLE, encoding="utf-8")
    return Gazetteer.from_file(path)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  Chicago ", "chicago"),
        ("St. Louis", "saint louis"),
        ("ST LOUIS", "saint louis"),
        ("Ft Worth", "fort worth"),
        ("Mt. Vernon", "mount vernon"),
        ("O'Fallon", "ofallon"),
        ("Winston-Salem", "winston salem"),
        ("Lake  Park", "lake park"),
    ],
)
def test_normalize_place_name(raw, expected):
    assert normalize_place_name(raw) == expected


def test_lookup_strips_census_suffix(gazetteer):
    place = gazetteer.lookup("Oklahoma City", "OK")
    assert place is not None
    assert (place.lat, place.lng) == (35.467, -97.513)


def test_lookup_handles_saint_and_fort_abbreviations(gazetteer):
    assert gazetteer.lookup("St Louis", "mo") is not None
    assert gazetteer.lookup("Ft. Worth", "TX") is not None


def test_lookup_keeps_names_without_suffix(gazetteer):
    assert gazetteer.lookup("Carson City", "NV") is not None


def test_lookup_prefers_incorporated_place_over_cdp(gazetteer):
    place = gazetteer.lookup("Springfield", "TX")
    assert place is not None
    assert place.lat == 31.0


@pytest.mark.parametrize(
    ("city", "state"),
    [
        ("Indianapolis", "IN"),  # "city (balance)"
        ("Nashville", "TN"),  # consolidated "Nashville-Davidson ..."
        ("Boise", "ID"),  # "Boise City city"
        ("Mc Calla", "AL"),  # spacing variant of "McCalla"
        ("La Salle", "IL"),  # spacing variant of "LaSalle"
    ],
)
def test_lookup_handles_consolidated_and_spacing_variants(gazetteer, city, state):
    assert gazetteer.lookup(city, state) is not None


def test_derived_variants_never_shadow_an_exact_name(gazetteer):
    place = gazetteer.lookup("Carson City", "NV")
    assert place is not None
    assert place.name == "Carson City"


def test_lookup_misses_return_none(gazetteer):
    assert gazetteer.lookup("Chicago", "TX") is None
    assert gazetteer.lookup("Nowhere", "IL") is None


def test_only_us_states_and_dc_are_loaded(gazetteer):
    assert gazetteer.lookup("San Juan", "PR") is None
    assert len(gazetteer) == 12


@pytest.fixture(scope="module")
def real_gazetteer():
    return Gazetteer.from_file(settings.FUEL_ROUTE["GAZETTEER_FILE"])


def test_real_gazetteer_resolves_major_cities(real_gazetteer):
    assert len(real_gazetteer) > 30_000
    for city, state in [("Chicago", "IL"), ("Los Angeles", "CA"), ("New York", "NY")]:
        assert real_gazetteer.lookup(city, state) is not None


@pytest.mark.parametrize(
    ("lat", "lng", "inside"),
    [
        (41.88, -87.63, True),  # Chicago
        (61.22, -149.90, True),  # Anchorage
        (21.31, -157.86, True),  # Honolulu
        (45.50, -73.57, False),  # Montreal
        (49.28, -123.12, False),  # Vancouver
        (19.43, -99.13, False),  # Mexico City
        (51.50, -0.12, False),  # London
        (30.00, -40.00, False),  # mid-Atlantic
    ],
)
def test_contains_uses_per_state_extents(real_gazetteer, lat, lng, inside):
    assert real_gazetteer.contains(lat, lng) is inside

import pytest

from fuel_route.geocoding.locations import CityQuery, CoordinateQuery, parse_location_query


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Chicago, IL", CityQuery("Chicago", "IL")),
        ("chicago,il", CityQuery("chicago", "IL")),
        ("Los Angeles, California", CityQuery("Los Angeles", "CA")),
        ("New York, new york", CityQuery("New York", "NY")),
        ("Washington, District of Columbia", CityQuery("Washington", "DC")),
        ("Austin TX", CityQuery("Austin", "TX")),
        ("Salt Lake City, UT, USA", CityQuery("Salt Lake City", "UT")),
        ("41.8781,-87.6298", CoordinateQuery(41.8781, -87.6298)),
        (" 34.05 , -118.24 ", CoordinateQuery(34.05, -118.24)),
    ],
)
def test_parse_location_query(text, expected):
    assert parse_location_query(text) == expected


@pytest.mark.parametrize("text", ["", "   ", "Chicago", "Toronto, ON", "91,500", "abc, 12"])
def test_parse_location_query_rejects_unparseable_text(text):
    with pytest.raises(ValueError, match=r".+"):
        parse_location_query(text)

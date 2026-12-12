from decimal import Decimal
from io import StringIO

import httpx
import pytest
import respx
from django.core.management import CommandError, call_command

from fuel_route.geocoding import nominatim
from fuel_route.geocoding.city_geocodes import read_city_geocodes
from fuel_route.stations.management.commands import geocode_station_cities
from fuel_route.stations.models import Station

from .factories import StationFactory

PRICES = (
    "OPIS Truckstop ID,Truckstop Name,Address,City,State,Rack ID,Retail Price\n"
    "1,STOP A,addr,Chicago,IL,1,3.40\n"
    "1,STOP A DUP,addr,Chicago,IL,1,3.30\n"
    "2,STOP B,addr,Big Cabin,OK,1,3.10\n"
    "3,STOP C,addr,Toronto,ON,1,4.00\n"
    "4,STOP D,addr,Nowhere Junction,TX,1,2.90\n"
)
GAZETTEER = (
    "USPS|GEOID|GEOIDFQ|ANSICODE|NAME|LSAD|FUNCSTAT|ALAND|AWATER|ALAND_SQMI|AWATER_SQMI"
    "|INTPTLAT|INTPTLONG\n"
    "IL|1714000|x|x|Chicago city|25|A|589|0|227|0|41.837|-87.685\n"
    "TX|4827000|x|x|Fort Worth city|25|A|900|0|347|0|32.781|-97.347\n"
    "TX|4800002|x|x|Amarillo city|25|A|99|0|9|0|35.2|-101.8\n"
    "OK|4055000|x|x|Oklahoma City city|25|A|1600|0|606|0|35.467|-97.513\n"
)
GEOCODES = (
    "city,state,latitude,longitude,source\n"
    "Chicago,IL,41.837,-87.685,gazetteer\n"
    "Big Cabin,OK,36.54,-95.22,nominatim\n"
)


@pytest.fixture
def files(tmp_path):
    prices = tmp_path / "prices.csv"
    prices.write_text(PRICES, encoding="utf-8")
    gazetteer = tmp_path / "gaz.txt"
    gazetteer.write_text(GAZETTEER, encoding="utf-8")
    geocodes = tmp_path / "geocodes.csv"
    geocodes.write_text(GEOCODES, encoding="utf-8")
    return {"prices": prices, "gazetteer": gazetteer, "geocodes": geocodes}


def run(name, **options):
    out = StringIO()
    call_command(name, stdout=out, **options)
    return out.getvalue()


@pytest.mark.django_db
class TestImportFuelPrices:
    def test_imports_us_stations_with_lowest_price_and_coordinates(self, files):
        output = run("import_fuel_prices", prices=files["prices"], geocodes=files["geocodes"])

        assert "imported=2" in output
        assert "not_geocoded=1" in output
        chicago = Station.objects.get(opis_id=1)
        assert chicago.retail_price == Decimal("3.30")
        assert (chicago.latitude, chicago.longitude) == (41.837, -87.685)
        assert Station.objects.get(opis_id=2).geocode_source == "nominatim"
        assert not Station.objects.filter(opis_id__in=[3, 4]).exists()

    def test_is_idempotent_and_removes_stale_stations(self, files):
        StationFactory(opis_id=999)
        run("import_fuel_prices", prices=files["prices"], geocodes=files["geocodes"])
        first = {s.opis_id: s.created for s in Station.objects.all()}

        run("import_fuel_prices", prices=files["prices"], geocodes=files["geocodes"])

        assert {s.opis_id: s.created for s in Station.objects.all()} == first
        assert set(first) == {1, 2}

    def test_requires_geocodes(self, files, tmp_path):
        with pytest.raises(CommandError, match="geocode_station_cities"):
            run("import_fuel_prices", prices=files["prices"], geocodes=tmp_path / "none.csv")

    def test_reports_unreadable_price_file(self, files, tmp_path):
        with pytest.raises(CommandError, match="Cannot read price file"):
            run("import_fuel_prices", prices=tmp_path / "none.csv", geocodes=files["geocodes"])


class TestGeocodeStationCities:
    def test_offline_run_uses_gazetteer_only(self, files, tmp_path):
        output_path = tmp_path / "out.csv"
        output = run(
            "geocode_station_cities",
            prices=files["prices"],
            gazetteer=files["gazetteer"],
            output=output_path,
        )

        geocodes = read_city_geocodes(output_path)
        assert set(geocodes) == {("chicago", "IL")}
        assert "unresolved=2" in output
        assert "unresolved: Big Cabin, OK" in output

    @respx.mock
    def test_nominatim_fills_gaps_and_rejects_points_outside_usa(
        self, files, tmp_path, monkeypatch
    ):
        monkeypatch.setattr(geocode_station_cities, "NOMINATIM_DELAY_SECONDS", 0)
        respx.get(nominatim.NOMINATIM_URL, params={"city": "Big Cabin"}).mock(
            return_value=httpx.Response(200, json=[{"lat": "35.6", "lon": "-97.5"}])
        )
        respx.get(nominatim.NOMINATIM_URL, params={"city": "Nowhere Junction"}).mock(
            return_value=httpx.Response(200, json=[{"lat": "51.5", "lon": "-0.1"}])
        )
        output_path = tmp_path / "out.csv"

        output = run(
            "geocode_station_cities",
            prices=files["prices"],
            gazetteer=files["gazetteer"],
            output=output_path,
            nominatim=True,
        )

        geocodes = read_city_geocodes(output_path)
        assert geocodes[("big cabin", "OK")].source == "nominatim"
        assert ("nowhere junction", "TX") not in geocodes
        assert "unresolved: Nowhere Junction, TX" in output

    def test_previous_nominatim_answers_are_reused(self, files, tmp_path):
        output_path = tmp_path / "out.csv"
        output_path.write_text(GEOCODES, encoding="utf-8")

        run(
            "geocode_station_cities",
            prices=files["prices"],
            gazetteer=files["gazetteer"],
            output=output_path,
        )

        assert ("big cabin", "OK") in read_city_geocodes(output_path)


@respx.mock
@pytest.mark.parametrize(
    "response",
    [httpx.Response(200, json=[]), httpx.Response(500), httpx.Response(200, text="not json")],
)
def test_nominatim_failures_return_none(response):
    respx.get(nominatim.NOMINATIM_URL).mock(return_value=response)
    with nominatim.build_client() as client:
        assert nominatim.geocode_city(client, "Austin", "TX") is None

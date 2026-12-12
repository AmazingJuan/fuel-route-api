from decimal import Decimal

import pytest

from fuel_route.stations.fuel_prices import FuelPriceFileError, read_fuel_prices

HEADER = "OPIS Truckstop ID,Truckstop Name,Address,City,State,Rack ID,Retail Price\n"


@pytest.fixture
def write_csv(tmp_path):
    def _write(body: str, *, bom: bool = False):
        path = tmp_path / "prices.csv"
        path.write_text(("﻿" if bom else "") + HEADER + body, encoding="utf-8")
        return path

    return _write


def test_parses_and_trims_fields(write_csv):
    path = write_csv(
        '7, WOODSHED OF BIG CABIN ,"I-44, EXIT 283 & US-69", Big Cabin ,ok,307,3.00733333\n'
    )
    result = read_fuel_prices(path)
    assert len(result.stations) == 1
    station = result.stations[0]
    assert station.opis_id == 7
    assert station.name == "WOODSHED OF BIG CABIN"
    assert station.address == "I-44, EXIT 283 & US-69"
    assert station.city == "Big Cabin"
    assert station.state == "OK"
    assert station.rack_id == 307
    assert station.retail_price == Decimal("3.00733333")


def test_handles_utf8_bom(write_csv):
    path = write_csv("7,A,addr,Tomah,WI,1,3.1\n", bom=True)
    assert read_fuel_prices(path).stations[0].opis_id == 7


def test_drops_non_us_rows(write_csv):
    path = write_csv("1,A,addr,Toronto,ON,1,4.1\n2,B,addr,Tomah,WI,1,3.1\n")
    result = read_fuel_prices(path)
    assert [s.opis_id for s in result.stations] == [2]
    assert result.non_us_rows == 1


def test_duplicate_ids_keep_the_lowest_price(write_csv):
    path = write_csv(
        "1243,PILOT TRAVEL CENTER #1243,addr,Tomah,WI,1,3.50\n"
        "1243,PILOT #1243,addr,Tomah,WI,1,3.20\n"
        "1243,PILOT #1243 B,addr,Tomah,WI,1,3.40\n"
    )
    result = read_fuel_prices(path)
    assert len(result.stations) == 1
    assert result.stations[0].retail_price == Decimal("3.20")
    assert result.stations[0].name == "PILOT #1243"
    assert result.duplicate_rows == 2


@pytest.mark.parametrize(
    "row",
    [
        "x,A,addr,Tomah,WI,1,3.1\n",  # bad id
        "1,A,addr,Tomah,WI,1,abc\n",  # bad price
        "1,A,addr,Tomah,WI,1,-3\n",  # non-positive price
        "1,A,addr,,WI,1,3.1\n",  # missing city
    ],
)
def test_invalid_rows_are_skipped_and_counted(write_csv, row):
    path = write_csv(row + "2,B,addr,Tomah,WI,1,3.1\n")
    result = read_fuel_prices(path)
    assert [s.opis_id for s in result.stations] == [2]
    assert result.invalid_rows == 1


def test_missing_columns_raise(tmp_path):
    path = tmp_path / "bad.csv"
    path.write_text("id,price\n1,3\n", encoding="utf-8")
    with pytest.raises(FuelPriceFileError, match="missing columns"):
        read_fuel_prices(path)

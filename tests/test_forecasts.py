"""The DEIS's transit tables, as `pdftotext` lays them out."""

import pytest

from ibx_deis.existing.forecasts import loads, tables, transfers, ways

BUS = """Table 5D-{table}. {year} Bus Line-Haul Screening
{year} AM PEAK HOUR {year} PM PEAK HOUR
 LINE DIRECTION Load Volume Volume Change Load Volume Volume Change
 B103 W-Bound 1,962 1,751 -211 535 462 -73
5D-2
IBX Draft Environmental Impact Statement
B44SBS N-Bound 404 440 36 465 441 -25
Note: Bolded numbers/lines screened in for further analysis.
"""
STAIRS = """Table 5D-{table}. Avenue I {state} Level of Service ({year} AM and PM Peak Hours)
 PEAK CONTROL WIDTH EFFECTIVE 15-MIN 15-MIN SURGE V/C
 HOUR AREA STAIRWAY (FT) WIDTH (FT) INS OUTS FRICTION FACTOR (OUT) RATIO LOS
 S4/M4 5.08 4.08 26 24 0.9 0.8 0.10 A
 P8/P7 (NB- 5.33 4.33 36 17 0.9 0.75 0.10 A
 AM CB 551
 Man)
 S4/M4 5.08 4.08 1,016 29 0.9 0.8 0.09 A
 P8/P7 (NB- 5.33 4.33 37 4 0.9 0.75 0.07 A
 PM CB 551
 Man)
Key: FT = feet; LOS = level of service
S9/M9 5.08 4.08 26 24 0.9 0.8 0.10 A
"""
CHANGES = """Table 5D-{table}. {year} Subway Stations Screening
 Total 522 448
Bay Ridge Ave (R) N-Bound 254 230
 S-Bound 268 218
 Total 630 542
Flatbush Ave (2,5) N-Bound 307 278
 S-Bound 323 264
"""


def test_bus_lines_over_two_pages() -> None:
    text = "=== PDF PAGE 4 ===\n" + BUS.format(table=1, year=2035)
    text += "=== PDF PAGE 9 ===\n" + BUS.format(table=3, year=2050)
    west, north = loads(tables(text), {"5D-1": "2035", "5D-3": "2050"})
    assert (west["route"], west["direction"], north["route"]) == ("B103", "W", "B44+")
    assert west["riders"]["2035"] == {"am": (1962, 1751), "pm": (535, 462)}
    assert west["pages"] == {"2035": 4, "2050": 9}


def test_subway_lines_are_named_between_their_rows() -> None:
    text = (
        "Table 5D-2. Lines\n N-Bound 4,063 4,087 24 20,588 21,202 614\n 7\n S-Bound 1 2 1 3 4 1\n"
    )
    with pytest.raises(ValueError, match="7 isn't in the tables for every year"):
        loads(tables(text), {"5D-2": "2035"})
    both = loads(tables(text + text.replace("5D-2", "5D-4")), {"5D-2": "2035", "5D-4": "2050"})
    assert [(row["route"], row["direction"]) for row in both] == [("7", "N"), ("7", "S")]


def test_transfers_by_direction() -> None:
    text = CHANGES.format(table=5, year=2035) + CHANGES.format(table=6, year=2050)
    rows = transfers(tables(text))
    assert [(row["station"], row["direction"]) for row in rows][1:3] == [
        ("Bay Ridge Ave", "S"),
        ("Flatbush Ave", "N"),
    ]
    assert rows[3]["routes"] == ["2", "5"]
    assert rows[3]["riders"]["2050"] == {"am": 323, "pm": 264}


def test_stairs_with_names_on_two_lines() -> None:
    states = ("Existing Conditions", "No Action", "Action Alternative")
    text = "=== PDF PAGE 20 ===\n" + "".join(
        STAIRS.format(table=10 * int(year) + i, state=state, year=year)
        for year in ("2035", "2050")
        for i, state in enumerate(states)
    )
    street, platform = ways(tables(text))["Avenue I"]
    assert (street["code"], "leads" in street) == ("S4/M4", False)
    assert (platform["code"], platform.get("leads")) == ("P8/P7", "NB-Man")
    assert street["built"]["2050"]["pm"] == {"ins": 1016, "outs": 29, "ratio": 0.09, "grade": "A"}
    assert street.get("today", {}).keys() == {"am", "pm"}

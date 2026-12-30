"""Which tracks are whose, and nothing internal left in the MTA app's data."""

import re
from pathlib import Path

import numpy as np
from shapely import LineString

from ibx_deis.existing import app, stops, tracks
from ibx_deis.geometry import Affine

DATA = Path(__file__).parent.parent / "data"
SAME = Affine(np.array([[1.0, 0, 0], [0, 1, 0]]))


def test_app_data_has_only_names_and_places() -> None:
    path = DATA / "app-stations.json"
    known = app.load(path)
    allowed = {"name", "outline", "route", "line", "at", "corner", "streets"}
    for rows in (known["stations"], known["platforms"], known["tracks"], known["entrances"]):
        assert rows
        assert {key for row in rows for key in row} <= allowed
    names = {row["name"] for row in (*known["stations"], *known["platforms"])}
    # Asset and complex codes, like "STA: 039" and "CPX-615".
    assert all(name and not re.search(r"CPX|STA:|PLT:|^\d{3}\b", name) for name in names)
    assert not re.search(r"https?:|OBG|GlobalID", path.read_text())


def test_systems() -> None:
    lirr = {"railway": "rail", "operator": "Long Island Rail Road"}
    assert tracks.system({"railway": "subway"}) == "subway"
    assert tracks.system(lirr) == "lirr"
    # The freight line isn't electrified.
    assert tracks.system({**lirr, "electrified": "no"}) is None
    assert tracks.is_path({"railway": "subway", "network": "PATH"})
    assert not tracks.is_path({"railway": "subway", "name": "PATHWAY"})
    assert tracks.is_under({"layer": "-1"}) and not tracks.is_under({"layer": "1"})


def test_openstreetmap_fills_in_where_the_app_has_no_track() -> None:
    above = [LineString([(10, 50), (210, 50)])]
    below = [LineString([(210, 50), (400, 50)])]
    found: list[app.Track] = [{"route": "X-1", "line": [(100, 52), (300, 52)]}]
    shown, hidden = tracks.subway_tracks(found, SAME, (500, 100), above, below)
    assert [shape.get("title") for shape in shown] == ["Track X-1", None]
    assert [shape.get("title") for shape in hidden] == ["Track X-1", None]


def test_corner() -> None:
    where: app.Entrance = {"at": (0, 0), "corner": "NE", "streets": ("4th Ave", "86th St")}
    assert stops.corner_of(where) == ", NE corner of 4th Ave and 86th St"
    assert stops.corner_of({"at": (0, 0)}) == ""

"""Which tracks are whose, and nothing internal left in the MTA app's data."""

import re
from pathlib import Path

import numpy as np
import pytest
from shapely import LineString, Point

from ibx_deis.existing import app, stops, tracks
from ibx_deis.geometry import Affine, Floats
from ibx_deis.sources import rail_routes
from ibx_deis.sources.pbf import Relation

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
    shown, hidden = tracks.subway_tracks(found, SAME, (500, 100), above, below, tracks.Users([]))
    assert [shape.get("title") for shape in shown] == ["Track X-1", None]
    assert [shape.get("title") for shape in hidden] == ["Track X-1", None]


def off(points: Floats, source: Floats) -> float:
    line = LineString(source)
    return max(line.distance(Point(p)) for p in LineString(points).segmentize(1).coords)


def test_a_jog_goes_away() -> None:
    # The northbound L just north of Sutter Avenue, as the app has it.
    jog = np.array(
        [(23493.0, 18128), (23493, 18328), (23503, 18366), (23502, 18381), (23522, 18495)]
    )
    [out] = tracks.eased([jog])
    # One way the whole time, with no bend back.
    assert (turns(out) > -1).all() or (turns(out) < 1).all()
    assert off(out, jog) <= 4


def quarter(points: int, radius: float) -> Floats:
    angle = np.linspace(0, np.pi / 2, points)
    return radius * np.column_stack((np.cos(angle), np.sin(angle)))


def turns(line: Floats) -> Floats:
    """How far it turns at each point, in degrees."""
    return np.degrees(np.diff(np.unwrap(np.arctan2(*np.diff(line, axis=0).T))))


def test_a_real_curve_stays_put() -> None:
    # About a 300-foot radius, as tight as the yards' curves.
    curve = quarter(100, 200)
    [out] = tracks.eased([curve])
    assert off(out, curve) < 1


def test_a_coarse_curve_gets_round() -> None:
    curve = quarter(9, 600)  # 11 degrees a corner
    [out] = tracks.eased([curve])
    assert np.abs(turns(out)).max() < 5
    assert off(out, curve) < 2


def test_ends_that_touched_still_touch() -> None:
    first = np.array([(0.0, 0), (100, 3), (200, 0)])
    second = np.array([(200.0, 0), (300, 4), (400, 4)])
    branch = np.array([(100.0, 3), (180, 30), (260, 80)])
    one, two, three = tracks.eased([first, second, branch])
    assert np.allclose(one[0], first[0]) and np.allclose(two[-1], second[-1])
    assert np.allclose(one[-1], two[0])
    assert np.allclose(three[-1], branch[-1])
    assert LineString(one).distance(Point(three[0])) < 0.2


def test_corner() -> None:
    where: app.Entrance = {"at": (0, 0), "corner": "NE", "streets": ("4th Ave", "86th St")}
    assert stops.corner_of(where) == ", NE corner of 4th Ave and 86th St"
    assert stops.corner_of({"at": (0, 0)}) == ""


def test_a_track_is_split_where_its_trains_change() -> None:
    users = tracks.Users(
        [
            (["B", "D"], np.array([(0.0, 0), (500, 0)])),
            (["B"], np.array([(500.0, 0), (1000, 0)])),
            (["L"], np.array([(250.0, -300), (250, 300)])),  # which only crosses it
        ]
    )
    [first, second] = users.split(LineString([(0, 2), (1000, 2)]))
    assert (first[0], second[0]) == (["B", "D"], ["B"])
    assert first[1].length == pytest.approx(500, abs=10)
    assert users.split(LineString([(0, 90), (100, 90)]))[0][0] == []


def test_which_trains_use_a_track() -> None:
    def relation(route: str, name: str, ref: str = "") -> Relation:
        return Relation({"type": "route", "route": route, "name": name, "ref": ref}, [1])

    found = [
        relation("subway", "NYCS - 6 Train (am rush): Pelham Bay Park", "<6>"),
        relation("subway", "NYCS - 4 Train (late nights): Woodlawn", "4"),
        relation("subway", "PATH: Hoboken", "H"),
        relation("bus", "NYCS - Bus", "B"),
    ]
    assert rail_routes.by_track(found) == {1: ["6"]}
    port = "LIRR Port Washington Branch: New York Penn <=> Port Washington"
    both = [relation("train", port), relation("railway", "Long Island Main Line")]
    assert rail_routes.by_track(both) == {1: ["Main Line"]}

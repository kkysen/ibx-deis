"""Shapes are traced once and whole, and sorted into the right layers."""

from collections.abc import Sequence
from pathlib import Path

import cv2
import numpy as np
import pytest
from shapely import LineString, Point, Polygon, STRtree, get_coordinates, prepare, unary_union
from shapely import box as area_of
from shapely.geometry.base import BaseGeometry

from ibx_deis.files import load_toml
from ibx_deis.geometry import Floats, path_data, rings
from ibx_deis.mapdata import Shape
from ibx_deis.raster import Raster, open_raster, write_raster
from ibx_deis.sheets.catalog import Box
from ibx_deis.trace.classify import Kind, classify, fill_under
from ibx_deis.trace.forms import form
from ibx_deis.trace.hatching import hatched
from ibx_deis.trace.platforms import island, platforms_of
from ibx_deis.trace.signs import center_of, circle, placed, rectangles, upright
from ibx_deis.trace.smooth import (
    TrackDetails,
    Tracks,
    border_dashes,
    carried_across,
    ibx_tracks,
    with_detail,
)
from ibx_deis.trace.sort import Sorted, sort
from ibx_deis.trace.stations import Proposed, load_stations
from ibx_deis.trace.straighten import completed, evened, without_chamfers, without_spikes
from ibx_deis.trace.streets import Name, mended
from ibx_deis.trace.traced import Group, nothing
from ibx_deis.trace.tracks import with_true_ends
from ibx_deis.trace.windows import trace_window, without_lettering

DATA = Path(__file__).parent.parent / "data"
STATIONS: list[Proposed] = [{"name": "Queens Blvd", "at": (5000, 0), "optional": True}]
CORRIDOR = np.array([[x, 0.0] for x in range(0, 6000, 10)])


def box(x: int, y: int, width: int, height: int) -> str:
    return f"M{x} {y}l{width} 0 0 {height} {-width} 0z"


def test_brooklyn_army_terminal_switch_and_yard_lead() -> None:
    detail = load_toml(DATA / "track_details.toml", TrackDetails)["detail"][0]
    # The trace has a gap at the switch and a false break under the station marker.
    loop = np.array([[2078, 24495], [2078, 24410], [2249, 24410], [2249, 24585]], float)
    leads = [np.array([[x, 24990], [x, 25010]], float) for x in (1688, 1838, 1847)]
    broken = np.array([[2087, 24692], [2060, 24731]], float)
    fixed = with_detail(Tracks([loop, *leads], [broken]), detail)
    assert not fixed.under
    lines = [LineString(line) for line in fixed.seen]
    lines.extend(LineString(each["line"]) for each in detail["inferred"])
    # Each track joins the loop, with no loose ends between the three approaches.
    # Smoothing moves the switch by less than a pixel.
    ends = unary_union([Point(x, 25010) for x in (1688, 1838, 1847)] + [Point(2187.3, 24570.4)])
    assert unary_union(lines).boundary.normalize().equals_exact(ends.normalize(), 1)


def sorted_from(found: dict[Group, list[str]], leftover: Sequence[Box] = ()) -> Sorted:
    traced = nothing()
    traced["dots"] = [{"at": (1000, 1000), "radius": 10, "impact": "severe"}]
    traced["shapes"] = found
    return sort(traced, CORRIDOR, STATIONS, leftover)


def raster_of(folder: Path, height: int, width: int) -> Raster:
    pixels = np.full((height, width, 3), 204, np.uint8)
    cv2.rectangle(pixels, (1400, 100), (1599, 149), (191, 244, 135), -1)  # a park, across a border
    cv2.circle(pixels, (300, 300), 12, (0, 0, 0), -1)
    cv2.circle(pixels, (300, 300), 9, (230, 0, 0), -1)
    write_raster(folder, height, width, [pixels])
    return open_raster(folder)


def test_a_shape_across_windows_is_traced_once(tmp_path: Path) -> None:
    raster = raster_of(tmp_path, 600, 2000)
    found = nothing()
    for left in (0, 1500):
        trace_window(raster, [], left, 0, found)
    [park] = found["shapes"]["parks"]
    x0, y0, x1, y1 = form(park).edge.bounds
    assert abs(np.array([x0, y0, x1, y1]) - [1400, 100, 1599, 149]).max() <= 1
    [dot] = found["dots"]
    assert dot["impact"] == "severe" and np.allclose(dot["at"], (300, 300), atol=0.5)
    assert found["shapes"]["red"] == []


def test_colors() -> None:
    colors = {
        (225, 225, 225): Kind.STREET,
        (255, 243, 230): Kind.BUILDING,
        (255, 255, 255): Kind.OUTSIDE,
        (255, 170, 0): Kind.ORANGE,
        (230, 0, 0): Kind.RED,
        (0, 0, 0): Kind.INK,
    }
    for color, kind in colors.items():
        assert (classify(np.full((9, 9, 3), color, np.uint8)) == kind).all()


def test_cover_continues_under_symbols() -> None:
    kinds = np.full((40, 40), Kind.PARK, np.uint8)
    kinds[:, 20:] = Kind.STREET
    kinds[10:20, 5:10] = Kind.INK
    assert (fill_under(kinds)[:, :20] == Kind.PARK).all()


def test_lettering_goes_and_markers_stay() -> None:
    ink = np.zeros((60, 120), np.uint8)
    ink[20:40, 20:24] = 1
    ink[20:32, 40:52] = 1  # a solid square is a receptor's marker
    ink[20:24, 40:44] = 0  # this one lacks a corner
    ink[30:32, 60:120] = 1  # a line that runs out of the lettering
    left = without_lettering(ink, [(150, 230, 60, 30, 0)], 100, 200)
    assert not left[:, :30].any()
    np.testing.assert_array_equal(left[:, 30:], ink[:, 30:])


def test_form() -> None:
    ring = form(box(0, 0, 20, 10) + box(5, 2, 10, 5))
    assert (ring.long, ring.wide, ring.middle) == (20, 10, (10, 5))
    assert ring.solid == 0.75
    np.testing.assert_array_equal(rings(box(3, 4, 2, 1))[0], [[3, 4], [5, 4], [5, 5], [3, 5]])


def test_red_shapes() -> None:
    track, dash = box(0, 0, 100, 8), box(500, -5, 10, 10)
    # Two pieces of dots, in a row that starts at the whole one, at 1000, 1000.
    covered = [box(1012, 995, 5, 14), box(1020, 995, 5, 14)]
    diamond = "M3000 1000L3006 1012L3000 1024L2994 1012z"
    out = sorted_from({"red": [track, dash, *covered, diamond]})
    assert out.paths("ibx-tracks") == [track, dash]
    assert out.paths("severe") == covered
    assert out.paths("indoor") == [diamond]


def test_black_shapes() -> None:
    black: dict[Group, list[str]] = {
        "black": [
            box(2000, 20, 100, 3),  # beside the line
            box(2000, 3000, 40, 3),  # far from it
            box(1500, 1500, 12, 12),  # a solid square
            box(4996, -3, 6, 6),  # on a station
        ],
        "red": [box(0, 0, 100, 8)],
    }
    out = sorted_from(black)
    layers = ("freight-tracks", "study-area", "no-impact", "ibx-stations-edge")
    assert [out.paths(layer) for layer in layers] == [[data] for data in black["black"]]
    dropped = sorted_from(black, [(1990, 2990, 2050, 3010)])
    assert dropped.paths("study-area") == []


def test_stations() -> None:
    stations = load_stations(DATA / "stations.toml")
    assert len(stations) == 19
    assert [each["name"] for each in stations if each.get("optional")] == ["Queens Blvd"]


def test_a_bitten_platform_is_a_straight_strip() -> None:
    outer = [(0, 5), (205, 5), (205, 20), (0, 20)]
    top = [(x, 7 + 3 * (x // 10 % 2)) for x in range(2, 204, 5)]
    bottom = [(x, 18 - 3 * (x // 15 % 2)) for x in range(203, 1, -5)]
    data = path_data(outer, close=True) + path_data([*top, *bottom], close=True)
    tracks, nowhere = [np.array([(-50.0, 0.0), (300.0, 0.0)])], Point(900, 900)
    [strip] = platforms_of([data], tracks, nowhere, [(200, 50)])
    corners = strip.outline()
    assert len(corners.exterior.coords) == 5
    assert abs(np.array(corners.bounds) - [1, 6, 204, 19]).max() < 1.5
    # The gap between two tracks, with nothing printed around it, isn't one.
    assert platforms_of([data], tracks, nowhere, [(900, 50)]) == []
    assert platforms_of([], tracks, nowhere, [(200, 50)]) == []


def test_symbols_are_whole_again() -> None:
    dot = Polygon(circle(np.array([50.0, 60.0]), 10)).difference(Point(62, 60).buffer(11))
    assert isinstance(dot, Polygon)
    at = center_of(dot, 10)
    assert at is not None and np.allclose(at, (50, 60), atol=0.6)
    corners = upright(10, 40, 28, 24)
    np.testing.assert_allclose(placed(corners, 28, 24), corners)
    [building] = rectangles([{"d": "M0 0l60 0 0 25 -5 5 -55 0z"}])
    np.testing.assert_allclose(form(building["d"]).edge.bounds, (-1, -1, 61, 31))


def test_hatching_is_even_and_stays_in_its_building() -> None:
    building = area_of(0, 0, 100, 60)
    scraps: list[Shape] = [
        {"d": path_data([(x, 55), (x + 50, 5), (x + 53, 5), (x + 3, 55)], close=True)}
        for x in (-10, 15, 40)
    ]
    [lines] = hatched(scraps, STRtree([building, area_of(200, 0, 300, 60)]), (-1,), 3)
    drawn = [Polygon(ring) for ring in rings(lines["d"])]
    assert len(drawn) > 3
    assert all(building.buffer(0.1).contains(line) for line in drawn)


def test_streets_are_straight_beside_their_names() -> None:
    street = area_of(0, 0, 400, 20).difference(area_of(150, 12, 170, 30))
    name = Name(np.array([140.0, 12.0]), np.array([1.0, 0.0]), 100, 14)
    whole, _ = mended([street], [name])
    assert whole.symmetric_difference(area_of(0, 0, 400, 20)).area < 1e-6


def ring_of(shape: BaseGeometry) -> Floats:
    assert isinstance(shape, Polygon)
    return get_coordinates(shape.exterior)[:-1]


def test_a_street_beside_its_name_is_no_wider_than_it_is_seen_to_be() -> None:
    # Both ends of the name are at places where the street opens into a plaza.
    plazas = [area_of(60, 0, 130, 50), area_of(250, 0, 330, 50)]
    street = unary_union([area_of(0, 0, 400, 20), *plazas])
    name = Name(np.array([140.0, 10.0]), np.array([1.0, 0.0]), 100, 14)
    whole, _ = mended([street], [name])
    assert whole.difference(street).area < 1e-6


def test_no_street_is_drawn_over_a_park() -> None:
    ends = [area_of(0, 0, 175, 20), area_of(225, 0, 400, 20)]
    name = Name(np.array([140.0, 10.0]), np.array([1.0, 0.0]), 110, 38)
    joined, _ = mended(ends, [name])
    assert joined.area > 399 * 20
    apart, new = mended(ends, [name], [area_of(175, 0, 225, 20)])
    assert new.is_empty
    assert abs(apart.area - 350 * 20) < 1e-6


def test_hidden_sides_go_on_from_the_seen_ones() -> None:
    street = area_of(0, 0, 200, 20)
    bitten = street.difference(area_of(90, 12, 97, 20)).union(area_of(105, 20, 112, 26))
    letters = area_of(80, 5, 120, 35)
    prepare(letters)
    side = Polygon(completed(ring_of(bitten), letters))
    assert side.symmetric_difference(street).area < 1
    # Its corner is hidden too.
    cut = Polygon([(0, 0), (200, 0), (200, 32), (192, 32), (192, 40), (0, 40)])
    letters = area_of(185, 25, 215, 55)
    prepare(letters)
    corner = Polygon(completed(ring_of(cut), letters))
    assert corner.symmetric_difference(area_of(0, 0, 200, 40)).area < 1


def test_corners_that_are_seen_stay() -> None:
    crossing = unary_union([area_of(0, 40, 200, 60), area_of(90, 0, 110, 100)])
    letters = area_of(300, 300, 310, 310)
    prepare(letters)
    ring = without_spikes(evened(ring_of(crossing)))
    same = Polygon(completed(ring, letters))
    assert same.symmetric_difference(crossing).area < 1e-6


def test_uneven_sides_are_straight_and_curves_stay() -> None:
    x = np.arange(0, 200, 4.0)
    uneven = np.column_stack((x, np.where(np.arange(50) % 5 == 0, 3.0, 0.0)))
    ring = np.vstack((uneven, [(200, 0), (200, 50), (0, 50)]))
    assert Polygon(evened(ring)).symmetric_difference(area_of(0, 0, 200, 50)).area < 60
    circle = Point(0, 0).buffer(150, quad_segs=32)
    assert Polygon(evened(ring_of(circle))).symmetric_difference(circle).area < 1


def test_chamfers_are_corners() -> None:
    cut = np.array([(0, 0), (47, 0), (50, 3), (50, 50), (0, 50)], float)
    np.testing.assert_allclose(without_chamfers(cut, 7), [(0, 0), (50, 0), (50, 50), (0, 50)])


def test_ends_cut_at_a_slant_go_on_straight() -> None:
    x = np.arange(200.0)
    # The last few pixels at each end bend to one side.
    y = np.where(x < 10, (10 - x) * 0.3, 0) + np.where(x > 189, (189 - x) * 0.3, 0)
    fixed = with_true_ends(np.column_stack((x, y)))
    assert np.abs(fixed[:, 1]).max() < 0.05
    np.testing.assert_allclose(fixed[[0, -1], 0], [0, 199], atol=0.5)


def test_a_curve_goes_on_curving_to_its_end() -> None:
    turn = np.linspace(0, 1, 400)
    circle = 400 * np.column_stack((np.cos(turn), np.sin(turn)))
    fixed = with_true_ends(circle)
    assert np.abs(np.linalg.norm(fixed, axis=1) - 400).max() < 0.5


def test_a_platform_that_is_not_printed_goes_between_the_tracks() -> None:
    # The tracks are 20 pixels apart between the two bridges, and closer before and after them.
    tracks = [
        np.array([(0, 45), (100, 40), (450, 40), (550, 45)], float),
        np.array([(0, 55), (100, 60), (450, 60), (550, 55)], float),
    ]
    platform = island(tracks, (120, 50), (430, 50))
    left, top, right, bottom = platform.bounds
    np.testing.assert_allclose((left, right), (275 - 103, 275 + 103), atol=1)
    np.testing.assert_allclose((top, bottom), (42.8, 57.2), atol=0.1)
    with pytest.raises(ValueError, match="no two tracks"):
        island(tracks[:1], (120, 50), (430, 50))


def test_a_track_that_a_platform_is_drawn_over_goes_around_it() -> None:
    platform = area_of(100, -5, 300, 5)
    beside = np.array([(0.0, 6.5), (150, 6.5), (200, 4.5)])
    beyond = np.array([(299.0, -4.0), (600, -40)])
    led = carried_across(Tracks([beside, beyond], []), [platform])
    assert led.under == []
    [around] = led.around
    assert not LineString(around).intersects(platform)
    first, second = led.seen
    assert not LineString(first).intersects(platform)
    np.testing.assert_allclose((first[-1], second[0]), (around[0], around[-1]))


def test_a_track_that_goes_on_under_a_street_is_left_alone() -> None:
    platform = area_of(100, -5, 200, 5)
    left, right = np.array([(0.0, 0), (101, 0)]), np.array([(199.0, 8), (300, 8)])
    under = np.array([(101.0, 0), (130, 0)])
    assert carried_across(Tracks([left, right], [under]), [platform]).around == []
    assert len(carried_across(Tracks([left, right], [under]), [platform]).under) == 1


def test_a_track_goes_on_under_a_platform_drawn_over_it() -> None:
    platform = area_of(100, -5, 200, 5)
    left, right = np.array([(0.0, 0), (101, 0)]), np.array([(199.0, 8), (300, 8)])
    apart = np.array([(0.0, 90), (300, 90)])
    crossed = carried_across(Tracks([left, right, apart], []), [platform])
    [under] = crossed.under
    assert area_of(99, -6, 201, 6).covers(LineString(under))
    assert crossed.seen[2] is apart
    first, second, _ = crossed.seen
    assert first[-1].tolist() == under[0].tolist()
    assert second[0].tolist() == under[-1].tolist()


def test_the_border_has_the_dashes_that_line_up_and_not_the_walls() -> None:
    def bar(x: float, y: float, wide: float, tall: float) -> Shape:
        right, below = x + wide, y + tall
        return {"d": f"M{x} {y}L{right} {y}L{right} {below}L{x} {below}z"}

    dashes = [bar(40 * i, 0, 22, 4) for i in range(5)]
    thin_dashes = [bar(40 * i, 500, 22, 2) for i in range(4)]
    wall = bar(1000, 1000, 22, 2)
    letter = bar(1500, 1000, 14, 4)
    # The last of the thick dashes touches a building, whose outline is thin.
    joined_on: Shape = {"d": "M200 0L222 0L222 4L212 4L212 64L211 64L211 4L200 4z"}
    found = border_dashes([*dashes, *thin_dashes, wall], [joined_on, letter])
    assert len(found) == 10


def test_a_scrap_of_a_dot_is_no_dash() -> None:
    dash, dotted = box(0, 0, 25, 4), box(100, 0, 10, 10)
    scrap = "M200 0l26 0 -8 15 -10 0z"
    track = box(0, 100, 400, 4)
    marks, _, _ = ibx_tracks([{"d": each} for each in (dash, dotted, scrap, track)], [], [])
    assert len(marks) == 2

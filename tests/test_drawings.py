"""Fitting drawings, reading tables, and sorting out what neighboring sheets repeat."""

import itertools
from pathlib import Path

import cv2
import numpy as np
import pytest
from shapely import LineString, box

from ibx_deis.drawings import (
    abatement,
    bridges,
    curves,
    fit,
    pel,
    pel_curves,
    property,
    study,
    tunnels,
)
from ibx_deis.drawings.abatement import Named, Settings, Traced
from ibx_deis.drawings.fit import Drawing, Run
from ibx_deis.drawings.steps import Facts
from ibx_deis.files import load_toml
from ibx_deis.geometry import Affine, Floats, dense, length
from ibx_deis.mapdata import Point
from ibx_deis.raster import Bytes

DATA = Path(__file__).parent.parent / "data"


def test_table_of_lots() -> None:
    text = """
     Table 6-21. Permanent Property Acquisitions and Easements ........ 6-46
Brooklyn 9 9 Not in the table Air Rights
Table 6-21. Permanent Property Acquisitions and Easements
 BOROUGH BLOCK LOT ADDRESS ACQUISITION TYPE
 Brooklyn 1575 18 1508 Herkimer Street Full Acquisition
 Queens 1352 99 46-02 74th Street Partial Fee Acquisition (railroad right-of-way only)
 Brooklyn 5806 88 2nd Avenue Sublease, Lease and/or Permanent Easement
"""
    rows = property.table(text.split("Not in the table Air Rights")[1])
    assert [row["bbl"] for row in rows] == ["3015750018", "4013520099", "3058060088"]
    assert [row["address"] for row in rows] == [
        "1508 Herkimer Street",
        "46-02 74th Street",
        "2nd Avenue",
    ]
    assert rows[1]["kind"] == "Partial Fee Acquisition"


def test_chained_breaks_where_pieces_do_not_meet() -> None:
    assert fit.chained([(0j, 1 + 0j), (1 + 0j, 2 + 0j), (5 + 0j, 6 + 0j)]) == [
        [0j, 1 + 0j, 2 + 0j],
        [5 + 0j, 6 + 0j],
    ]


def test_fit_finds_a_drawing_that_starts_a_little_off() -> None:
    corners = [(0, -100), (400, -100), (400, -300), (150, -300), (150, -420), (0, -420), (0, -100)]
    lots: Run = [complex(x, y) for x, y in corners]
    turn, shift = 1.4 * np.exp(0.3j), 5000 + 7000j
    ground = dense(fit.as_pairs(np.array([turn * p + shift for p in lots])), 3)

    def about(x: float, y: float) -> tuple[float, float]:
        at = turn * complex(x, -y) + shift
        return at.real + 9, at.imag - 7

    drawing: Drawing = {
        "page": 1,
        "feet_per_point": 1.4,
        "starts": [
            {"page": (0, 100), "feet": about(0, 100)},
            {"page": (400, 300), "feet": about(400, 300)},
        ],
        "plan_rows": (0, 500),
        "lines": {},
    }
    found_turn, found_shift = fit.fit(drawing, [lots], ground)
    for point in lots:
        assert abs(found_turn * point + found_shift - (turn * point + shift)) < 1


def test_only_lines_on_the_plan_count() -> None:
    assert fit.on_plan([1 - 200j, 5 - 300j], (145, 745))
    assert not fit.on_plan([1 - 200j, 5 - 1400j], (145, 745))


def test_study_tracks_only_where_none_are_drawn() -> None:
    line = np.column_stack((np.arange(0.0, 1000, 4), np.zeros(250)))
    beside = np.column_stack((line[:, 0], np.full(250, 5.0)))
    gap = (beside[:, 0] < 300) | (beside[:, 0] > 500)
    [part] = study.missing_from(beside[gap], line)
    assert part[0][0] == pytest.approx(312, abs=8)
    assert part[-1][0] == pytest.approx(488, abs=8)
    assert study.missing_from(beside, line) == []


def test_tubes_swing_out_only_at_the_south_portal() -> None:
    line = LineString([(0, 0), (0, 1000)])
    moved = tunnels.beside(line, 16, 13.5, 280)
    assert moved[0] == pytest.approx([29.5, 0])
    assert moved[-1] == pytest.approx([16, 1000])
    assert (np.diff(moved[:, 1]) > 0).all()


def traced(page: int, y: float, start: float, end: float) -> Traced:
    return {"page": page, "option": 1, "kind": "reflective", "xy": [(start, y), (end, y)]}


def test_merge_drops_what_a_longer_wall_covers() -> None:
    kept = abatement.merge([traced(6, 4, 300, 600), traced(9, 0, 0, 400), traced(9, 90, 0, 400)])
    assert [shape["xy"][0][1] for shape in kept] == [0, 90, 4]
    # Only the part past the other wall's end is left.
    assert kept[-1]["xy"][0][0] > 400


def test_join_connects_pieces_in_line_and_not_at_an_angle() -> None:
    a = np.array([(0.0, 0), (100, 0), (200, 0)])
    b = np.array([(400.0, 0), (320, 0), (250, 0)])
    c = np.array([(210.0, 10), (210, 100), (210, 200)])
    assert len(abatement.join([a, b])) == 1
    assert len(abatement.join([a, c])) == 2


def dashed(*walls: list[tuple[Point, Point]]) -> Bytes:
    """A mask of dashes, each from one point to another."""
    mask = np.zeros((900, 500), np.uint8)
    for a, b in (dash for wall in walls for dash in wall):
        ends = [(round(x), round(y)) for x, y in (a, b)]
        cv2.line(mask, ends[0], ends[1], (1,), 6)
    return mask


def dashes(start: Point, end: Point, pattern: list[tuple[int, int]]) -> list[tuple[Point, Point]]:
    """A line's dashes, from a repeated pattern of their lengths and the gaps after them."""
    (x, y), whole = start, float(np.hypot(end[0] - start[0], end[1] - start[1]))
    way = ((end[0] - x) / whole, (end[1] - y) / whole)
    out: list[tuple[Point, Point]] = []
    at = 0.0
    for size, gap in itertools.cycle(pattern):
        if at + size > whole:
            return out
        a, b = ((x + way[0] * d, y + way[1] * d) for d in (at, at + size))
        out.append((a, b))
        at += size + gap
    return out


ABSORPTIVE = [(48, 18), (1, 20), (1, 20)]
REFLECTIVE = [(12, 12)]


def off_line(line: Floats, start: Point, end: Point) -> float:
    """How far a line's points get from a straight one."""
    along = np.subtract(end, start) / np.hypot(*np.subtract(end, start))
    step = line - start
    return float(np.abs(step[:, 0] * along[1] - step[:, 1] * along[0]).max())


def test_parallel_dashed_lines_stay_apart() -> None:
    walls: list[tuple[Point, Point]] = [((250, 50), (50, 800)), ((279, 58), (79, 808))]
    # The pattern of one starts in the middle of the other's.
    second = dashes(*walls[1], ABSORPTIVE)[1:]
    found = abatement.lines(dashed(dashes(*walls[0], ABSORPTIVE), second), 60)
    assert len(found) == 2
    for line in found:
        assert length(line) > 600
        assert min(off_line(line, *wall) for wall in walls) < 2


def test_a_short_line_beside_another_stays_separate() -> None:
    walls: list[tuple[Point, Point]] = [((250, 50), (50, 800)), ((270, 260), (190, 420))]
    found = abatement.lines(dashed(*(dashes(*wall, REFLECTIVE) for wall in walls)), 60)
    assert len(found) == 2
    for line, wall in zip(found, walls, strict=True):
        assert off_line(line, *wall) < 2


def test_ends_do_not_kink() -> None:
    wall: tuple[Point, Point] = ((200, 50), (200, 500))
    # All that's left of the first dash is one side of it.
    mask = dashed(dashes(*wall, REFLECTIVE)[1:], [((204, 58), (205, 60))])
    [line] = abatement.lines(mask, 60)
    assert line[:, 1].min() < 60
    assert off_line(line, *wall) < 1.5


def test_lines_turn_corners() -> None:
    mask = dashed([((50, 100), (98, 100)), ((116, 100), (140, 100)), ((140, 100), (140, 130))])
    mask |= dashed([((140, 150), (140, 151)), ((140, 171), (140, 219))])
    [line] = abatement.lines(mask, 60)
    assert abatement.distance(np.array([140.0, 100]), line) < 5
    assert abatement.distance(np.array([140.0, 215]), line) < 2


def test_a_line_is_split_where_its_pattern_changes() -> None:
    first = dashes((60, 100), (60, 420), ABSORPTIVE)
    second = dashes((60, 432), (60, 700), REFLECTIVE)
    found = abatement.lines(dashed(first, second), 60)
    spans = sorted((round(line[:, 1].min()), round(line[:, 1].max())) for line in found)
    assert len(spans) == 2
    assert spans[0][1] == spans[1][0] == pytest.approx(420, abs=12)


def test_a_short_side_reaches_the_walls_it_joins() -> None:
    long = [np.array([(0.0, 0), (200, 0)]), np.array([(210.0, 80), (0, 80)])]
    side = abatement.reaching(np.array([(202.0, 20), (207, 60)]), long)
    assert side is not None
    assert sorted(side[[0, -1]].tolist()) == [[200, 0], [210, 80]]
    assert abatement.reaching(np.array([(300.0, 20), (300, 60)]), long) is None


def test_names_can_cover_a_long_part_of_a_line() -> None:
    wall: tuple[Point, Point] = ((60, 100), (60, 700))
    mask = dashed(dashes(*wall, REFLECTIVE))
    mask[300:410] = 0
    glow = np.zeros_like(mask)
    assert len(abatement.lines(mask, 60, glow)) == 2
    glow[290:420, 40:80] = 1
    assert len(abatement.lines(mask, 60, glow)) == 1


def test_wall_kinds_follow_the_tables() -> None:
    affine = Affine(np.array([[1.0, 0, 0], [0, -1, 1000]]))
    settings: Settings = {
        "deck_pages": (12, 27),
        "absorptive_pages": [48],
        "partly_absorptive": {"pages": [51], "south_of": 500},
        "names": {},
    }
    line = np.array([(0.0, 100), (0, 200), (0, 700), (0, 800)])

    def kinds(page: int) -> list[tuple[str, int]]:
        found = abatement.kinds_of("reflective", page, line, affine, settings)
        return [(kind, len(part)) for kind, part in found]

    assert kinds(6) == [("reflective", 4)]
    assert kinds(48) == [("absorptive", 4)]
    # Both parts reach the place where the kind changes.
    assert kinds(51) == [("reflective", 3), ("absorptive", 3)]


def test_names_are_corrected_and_not_repeated() -> None:
    def named(text: str, x: float) -> Named:
        return {"page": 6, "option": 1, "text": text, "at": (x, 0)}

    names = [named("6MN", 0), named("NW9", 100), named("DS2NW1", 0), named("NW23NW25", 0)]
    marks = abatement.name_marks([*names, named("NW9", 900)], {"6MN": "NW9"})
    assert [(mark.get("label"), mark["at"][0]) for mark in marks] == [
        ("NW9", 0),
        ("NW9", 900),
        ("DS2_NW1", 0),
    ]


def test_trace_goes_straight_on_at_a_junction() -> None:
    mask = np.zeros((200, 400), bool)
    mask[98:102, 20:380] = True
    mask[100:180, 198:202] = True
    paths = curves.trace(mask, 1.0)
    longest = max(paths, key=len)
    assert np.ptp(longest[:, 0]) > 340
    assert np.ptp(longest[:, 1]) < 5


def test_between_refuses_a_track_that_is_far_from_the_curve() -> None:
    path = np.column_stack((np.arange(0.0, 100), np.zeros(100)))
    part = curves.between([path], np.array([80.0, 1]), np.array([20.0, 1]), 1.0)
    assert part[0].tolist() == [20, 0]
    assert part[-1].tolist() == [80, 0]
    with pytest.raises(ValueError, match="nearest track"):
        curves.between([path], np.array([80.0, 60]), np.array([20.0, 1]), 1.0)


def test_stated_radii_come_from_their_own_rows() -> None:
    words: list[pel_curves.Word] = [
        {"text": "RADIUS (FT)", "at": (2015, 690)},
        {"text": "V (MPH)", "at": (2100, 690)},
        {"text": "IBX1 LRT-653", "at": (1890, 712)},
        {"text": "2,264.00", "at": (2030, 710)},
        {"text": "35", "at": (2100, 712)},
        {"text": "IBX1 LRT-656", "at": (1890, 731)},
        {"text": "114.00", "at": (2035, 731)},
    ]
    assert pel_curves.stated(words, "IBX1 LRT-653") == 2264
    assert pel_curves.stated(words, "IBX1 LRT-656") == 114
    with pytest.raises(ValueError, match="unpack"):
        pel_curves.stated(words, "IBX1 LRT-65")
    assert pel_curves.text_of([2264, 114]) == "114 ft inner, 2,264 ft outer"


def test_data_files() -> None:
    table = load_toml(DATA / "bridges.toml", bridges.Table)
    numbers = [*table["omitted"], *(bridge["number"] for bridge in table["bridge"])]
    assert sorted(numbers) == list(range(1, bridges.LAST + 1))
    assert all(("at" in bridge) != ("street" in bridge) for bridge in table["bridge"])
    assert len(curves.load_catalog(DATA / "curves.toml")) == 13
    facts = load_toml(DATA / "drawings.toml", Facts)
    assert all("lot" in sheet["lines"] for sheet in facts["sheet"])


def test_a_bridge_is_the_smallest_outline_at_its_spot() -> None:
    viaduct, lead = box(0, 0, 100, 100), box(40, 40, 60, 60)
    assert bridges.outline([viaduct, lead], (50, 50)) == lead
    assert bridges.outline([viaduct, lead], (10, 10)) == viaduct
    assert bridges.outline([viaduct, lead], (200, 200)) is None
    assert bridges.path(lead).count("M") == 1


def test_study_tracks_bend_gently_into_the_deis_tracks() -> None:
    def straight(start: tuple[float, float], end: tuple[float, float]) -> Floats:
        return np.array(LineString([start, end]).segmentize(study.STEP).coords)

    ours = [straight((0, 0), (600, 0)), straight((0, 12), (600, 12))]
    # Two tracks that turn off by 37 degrees, and a third that joins one of them.
    theirs = [straight((790, y + 120), (630, y)) for y in (0, 12, 24)]
    first, second, third = study.linked(ours, theirs)
    assert first[-1] == pytest.approx([630, 12])
    assert second[-1] == pytest.approx([630, 24])
    assert third[-1] == pytest.approx([630, 0])
    for line in (first, second, third):
        ways = np.diff(LineString(line).segmentize(3).simplify(0.05).segmentize(8).coords, axis=0)
        angles = np.unwrap(np.arctan2(ways[:, 1], ways[:, 0]))
        assert np.abs(np.diff(angles)).max() < np.radians(15)


def test_a_study_platform_on_two_sheets_is_one() -> None:
    def box(left: float, right: float, bottom: float) -> Floats:
        top = bottom + 8
        corners = [(left, bottom), (right, bottom), (right, top), (left, top), (left, bottom)]
        return np.array(corners, float)

    cut = box(200, 340, 0)[[1, 0, 3, 2]]  # which the edge of the sheet leaves open
    found = pel.platforms([box(0, 260, 0), cut, box(0, 300, 28)])
    assert sorted(round(pel.outline(each)[:, 0].max()) for each in found) == [300, 340]


def test_a_study_track_is_drawn_once_where_sheets_overlap() -> None:
    first = pel.joined([np.array([(x, 0.0), (x + 9, 0.0)]) for x in range(0, 300, 12)])
    assert len(first) == 1
    [rest] = pel.beyond(np.array([(200.0, 1.0), (500.0, 1.0)]), first)
    assert rest[0][0] == pytest.approx(309, abs=12)
    assert pel.beyond(np.array([(50.0, 1.0), (250.0, 1.0)]), first) == []


def test_the_way_that_platforms_moved() -> None:
    assert pel.way(np.array([0.0, 5.0])) == "north"
    assert pel.way(np.array([-3.0, -3.0])) == "southwest"
    assert pel.way(np.array([9.0, -1.0])) == "east"

import numpy as np
import pytest

from ibx_deis.drawings import curves
from scripts.images import pel_overlay, sharpest_curves
from scripts.images.common import DATA, pinned
from scripts.images.curve_fits import CURVES, listed_on, measure, sheet_of
from scripts.images.curve_overview import framed
from scripts.images.deis_tables import SCALE, rules, unique_ids, words_in
from scripts.images.pel_grid import bands


def test_words_are_read_from_pdftotext() -> None:
    bbox = '<word xMin="72.5" yMin="80" xMax="90" yMax="92.5">Table</word>'
    [word] = words_in(bbox)
    assert (word.text, word.x, word.top, word.bottom) == ("Table", 72.5, 80, 92.5)


def test_ids_are_made_unique_to_a_page() -> None:
    svg = '<?xml?><svg w="1"><g id="a"/><use href="#a" clip-path="url(#c)"/></svg>'
    body = unique_ids(svg, 7)
    assert body == '<g id="p7-a"/><use href="#p7-a" clip-path="url(#p7-c)"/>'


def test_thin_runs_are_rules_and_thick_ones_end_at_their_bottom() -> None:
    column = [255] * 5 + [0] * 3 + [255] * 5 + [0] * 20 + [255]
    assert rules(column) == pytest.approx([6.5 / SCALE, 33 / SCALE])


def test_every_named_curve_is_in_the_data() -> None:
    catalog = curves.load_catalog(DATA / "curves.toml")
    starts = {
        name: tuple(listed_on(sheet, catalog)[curve]["lines"][line]["from"])
        for name, (sheet, curve, line) in CURVES.items()
    }
    assert starts == {
        "loop": (1354.7, 375.3),
        "main-63-out": (2559.1, 851.9),
        "lead-shop": (2416.7, 769.3),
        "lead-65": (2325.6, 1216.6),
        "main-65-in": (2354.3, 1173.3),
        "main-65-out": (2348.0, 1199.6),
        "8th": (971.0, 401.3),
        "linden": (1731.3, 54.5),
        "new-lots": (1439.5, 1225.7),
        "wilson-s": (2083.6, 1566.4),
        "roosevelt": (1041.1, 396.2),
    }


def test_sheets_are_named_by_appendix_and_page() -> None:
    assert sheet_of("c5") == ("11C", 5)
    assert sheet_of("e38") == ("11E", 38)


def test_a_traced_quarter_circle_is_measured_in_feet() -> None:
    angles = np.linspace(0, np.pi / 2, 200)
    along = 100 * np.column_stack((np.cos(angles), np.sin(angles)))
    fit = measure(along, "c5", 2.0)
    assert fit.radius_ft == pytest.approx(200)
    assert fit.angle_deg == pytest.approx(90, abs=0.01)
    assert fit.center == pytest.approx([0, 0], abs=1e-6)


def test_radii_are_titled_to_the_nearest_five() -> None:
    assert sharpest_curves.nearest_five(267.6) == 270


def test_the_arc_turns_toward_its_middle() -> None:
    center = np.zeros(2)
    above, below = np.array((0.0, 1.0)), np.array((0.0, -1.0))
    assert sharpest_curves.sweep_of(0, np.pi, 1, center, above) == np.pi
    assert sharpest_curves.sweep_of(0, np.pi, 1, center, below) == -np.pi


def test_a_label_points_from_its_nearest_edge() -> None:
    box, near = framed((100, 100, 200, 120), (300, 0))
    assert box == (88, 90, 212, 130)
    assert near == (212, 90)


def test_the_streets_line_up() -> None:
    matrix, shift, scale = pel_overlay.pel_to_deis()
    avenue = np.full(len(pel_overlay.PEL_STREETS), pel_overlay.PEL_AVENUE)
    spots = np.column_stack((pel_overlay.PEL_STREETS, avenue)) @ matrix.T + shift
    angle = pel_overlay.ANGLE
    along = spots @ np.array((-np.cos(angle), np.sin(angle)))
    assert along == pytest.approx(pel_overlay.DEIS_STREETS, abs=5)
    assert scale > 0


def test_dashes_are_joined_from_the_terminal_end() -> None:
    dashes = [np.array(((20.0, 0.0), (30.0, 0.0))), np.array(((0.0, 0.0), (10.0, 0.0)))]
    path = pel_overlay.joined(dashes)
    assert path[:, 0].tolist() == [0, 10, 20, 30]


def test_a_point_is_found_part_of_the_way_along_a_line() -> None:
    line = [(0.0, 0.0), (1.0, 0.0), (2.0, 0.0), (10.0, 0.0)]
    assert pel_overlay.point_along(line, 0.0) == (0, 0)
    assert pel_overlay.point_along(line, 0.2) == (2, 0)


def test_bands_are_the_stretches_over_a_level() -> None:
    assert bands(np.array((0.0, 1.0, 1.0, 0.0, 1.0)), 10, 2, 0.5) == [(12, 16), (18, 20)]


def test_documents_are_pinned() -> None:
    assert pinned("114891").startswith("6d0ae17e")
    assert pinned("229741").startswith("6f3ab5f8")

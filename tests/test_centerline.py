"""Lines and outlines come out smooth, and where they were."""

import numpy as np
import pytest

from ibx_deis.geometry import Floats
from ibx_deis.trace.centerline import fit, fit_ring, rounded, smooth


def staircase(points: Floats) -> Floats:
    """A path as pixels show it."""
    return np.round(points)


def test_a_slanted_line_comes_out_straight() -> None:
    along = np.linspace(0, 300, 400)
    exact = np.column_stack((along, along * 0.37))
    line = fit(smooth(staircase(exact), 10), 0.7)
    assert len(line) == 2
    assert np.abs(line - exact[[0, -1]]).max() < 0.7


def test_a_ring_keeps_all_its_corners() -> None:
    sides = [[(x, 50) for x in range(100, 299)], [(299, y) for y in range(50, 99)]]
    sides += [[(x, 99) for x in range(299, 100, -1)], [(100, y) for y in range(99, 50, -1)]]
    ring = fit_ring(np.array(sum(sides, []), float), 1.2)
    corners = {(round(x), round(y)) for x, y in ring.tolist()}
    assert corners == {(100, 50), (299, 50), (299, 99), (100, 99)}


def test_rounding_keeps_ends_and_sharp_corners() -> None:
    slight = np.array([(0, 0), (100, 0), (200, 20)], float)
    assert rounded(slight)[[0, -1]].tolist() == [[0, 0], [200, 20]]
    assert len(rounded(slight)) > 3
    sharp = np.array([(0, 0), (100, 0), (100, 100)], float)
    assert rounded(sharp) == pytest.approx(sharp)

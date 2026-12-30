"""Fitting circles to curves."""

import numpy as np
import pytest

from ibx_deis.drawings.circle import arc, fit_circle, rounded, uncertainty
from ibx_deis.drawings.curves import Arc, centered, label
from ibx_deis.geometry import Floats


def test_a_noisy_arc_gives_its_circle_back() -> None:
    angles = np.linspace(1.0, 4.4, 120)
    exact = np.column_stack((300 + 125 * np.cos(angles), 80 + 125 * np.sin(angles)))
    noisy = exact + np.random.default_rng(0).normal(0, 0.5, exact.shape)
    circle = fit_circle(noisy)
    assert circle.radius == pytest.approx(125, abs=0.5)
    assert circle.error < 0.6
    drawn = arc(circle, noisy)
    assert np.linalg.norm(drawn[[0, -1]] - exact[[0, -1]], axis=1).max() < 2
    assert np.linalg.norm(drawn - circle.middle, axis=1) == pytest.approx(circle.radius)


def drawn_arc(radius: float, length: float, random: np.random.Generator) -> Floats:
    """Points every 4 feet along an arc drawn as the DEIS does, in pieces of 30 to 60 feet."""
    joints = [0.0]
    while joints[-1] < length:
        joints.append(joints[-1] + random.uniform(30, 60))
    turns = np.array(joints) / radius
    corners = radius * np.column_stack((np.cos(turns), np.sin(turns)))
    at = np.arange(0, length, 4)
    line = np.column_stack([np.interp(at, joints, corners[:, i]) for i in (0, 1)])
    return line + random.normal(0, 0.15, line.shape)


@pytest.mark.parametrize(
    ("radius", "length"), [(125, 430), (150, 135), (180, 230), (600, 140), (1470, 860), (1980, 375)]
)
def test_the_uncertainty_covers_the_real_error(radius: float, length: float) -> None:
    random = np.random.default_rng(1)
    lines = [drawn_arc(radius, length, random) for _ in range(200)]
    circles = [fit_circle(line) for line in lines]
    errors = np.array([uncertainty(*each) for each in zip(lines, circles, strict=True)])
    # The scale is uncertain too, which `label` counts.
    errors = np.hypot(errors, 0.005 * radius)
    off = np.abs([circle.radius - radius for circle in circles])
    assert np.mean(off < errors) > 0.6
    assert np.mean(off < 2 * errors) > 0.9


def test_a_short_arc_is_less_certain() -> None:
    random = np.random.default_rng(2)
    long, short = (drawn_arc(600, length, random) for length in (900, 140))
    assert uncertainty(short, fit_circle(short)) > 5 * uncertainty(long, fit_circle(long))


def test_radii_are_rounded_to_what_is_known() -> None:
    assert rounded(171.3, 2) == 170
    assert rounded(289, 12) == 300
    assert rounded(1468, 40) == 1450
    with pytest.raises(ValueError, match="too uncertain"):
        rounded(900, 600)


def test_labels_are_filled_in_with_measured_radii() -> None:
    inner: Arc = {"points": [], "radius": 85.6, "error": 1}
    outer: Arc = {"points": [], "radius": 905, "error": 20}
    assert label("{} inner, {} outer", [inner, outer], 2) == "~170 ft inner, ~1,800 ft outer"
    with pytest.raises(ValueError, match="for each of its 2 lines"):
        label("{}", [inner, outer], 2)


def test_a_line_moves_to_the_middle_of_its_ink() -> None:
    image = np.full((60, 60, 3), 200, np.uint8)
    image[28:32, :] = (0, 0, 230)  # its middle is at 29.5
    line = np.column_stack((np.arange(10.0, 50), np.full(40, 30.0)))
    assert centered(line, image)[:, 1] == pytest.approx(29.5, abs=0.05)

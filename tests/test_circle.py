"""Fitting circles to curves."""

import numpy as np
import pytest

from ibx_deis.drawings.circle import arc, fit_circle
from ibx_deis.drawings.curves import check, radii_in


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


def test_labels_have_to_match_what_is_measured() -> None:
    assert radii_in("170 ft inner, 1,860 ft outer") == [(170, 170), (1860, 1860)]
    assert radii_in("270-300 ft") == [(270, 300)]
    check("270-300 ft", 268)
    with pytest.raises(ValueError, match="measures 400 ft"):
        check("270-300 ft", 400)

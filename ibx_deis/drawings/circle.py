"""Fit circles to curves, to measure their radii and to draw them smooth."""

from dataclasses import dataclass

import numpy as np

from ibx_deis.geometry import Floats

ROUNDS = 25
STEP = np.radians(2)  # the most that an arc turns between its points


@dataclass(frozen=True)
class Circle:
    middle: Floats
    radius: float
    error: float  # root mean square distance of the points from the circle


def fit_circle(points: Floats) -> Circle:
    """The circle with the least squared distances to the points."""
    mean = points.mean(axis=0)
    near = points - mean
    # Solving for the circle's equation is quick but favors small circles, so it's only a start.
    system = np.column_stack((2 * near, np.ones(len(near))))
    x, y, rest = np.linalg.lstsq(system, (near**2).sum(axis=1), rcond=None)[0].tolist()
    middle, radius = np.array([x, y]), float(np.sqrt(max(rest + x * x + y * y, 1e-6)))
    for _ in range(ROUNDS):
        out = near - middle
        far = np.linalg.norm(out, axis=1)
        slopes = np.column_stack((-out / far[:, None], -np.ones(len(near))))
        change = np.linalg.lstsq(slopes, radius - far, rcond=None)[0]
        middle, radius = middle + change[:2], radius + float(change[2])
        if np.abs(change).max() < 1e-6 * radius:
            break
    off = np.linalg.norm(near - middle, axis=1) - radius
    return Circle(middle + mean, radius, float(np.sqrt(np.mean(off**2))))


def arc(circle: Circle, along: Floats) -> Floats:
    """The part of the circle beside a path, from its start to its end."""
    out = along - circle.middle
    angles = np.unwrap(np.arctan2(out[:, 1], out[:, 0]))
    count = max(12, int(np.ceil(abs(angles[-1] - angles[0]) / STEP)) + 1)
    at = np.linspace(angles[0], angles[-1], count)
    return circle.middle + circle.radius * np.column_stack((np.cos(at), np.sin(at)))

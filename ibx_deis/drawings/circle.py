"""Fit circles to curves, to measure their radii and to draw them smooth."""

from dataclasses import dataclass

import numpy as np

from ibx_deis.geometry import Floats

ROUNDS = 25
STEP = np.radians(2)  # the most that an arc turns between its points
CUT = 0.2  # how much of a curve to leave out at an end, to see how much that changes it
# The maps draw curves as straight pieces, whose middles are inside the real curve.
# On average they are 2.24 times as far inside it as they are off the circle fitted to them:
# 2/3 of a piece's rise, over the rise's standard deviation, sqrt(4/45).
INSIDE = 2.24
STEPS = (5, 10, 25, 50, 100, 250, 500, 1000)  # what a radius can be rounded to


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


def noise(points: Floats, circle: Circle) -> float:
    """The standard error of a radius from how far the points are off the circle."""
    out = points - circle.middle
    far = np.linalg.norm(out, axis=1)
    off = far - circle.radius
    # Points next to each other are off together, so they count as fewer points.
    alike = float(np.clip(off[1:] @ off[:-1] / max(float(off @ off), 1e-12), 0, 0.99))
    count = max(len(points) * (1 - alike) / (1 + alike) - 3, 1)
    slopes = np.column_stack((-out / far[:, None], -np.ones(len(points))))
    spread = np.linalg.inv(slopes.T @ slopes)[2, 2] * len(points)
    return float(np.sqrt(spread * np.mean(off**2) / count))


def uncertainty(points: Floats, circle: Circle) -> float:
    """The standard error of a radius, from noise, straight pieces, and where the curve ends.

    A short arc is far less certain, since a small error in it bends the circle a lot.
    """
    cut = max(1, round(len(points) * CUT))
    without = [fit_circle(part).radius for part in (points[cut:], points[:-cut])]
    ends = float(np.sqrt(np.mean((np.array(without) - circle.radius) ** 2)))
    return float(np.linalg.norm((noise(points, circle), ends, INSIDE * circle.error)))


def rounded(radius: float, error: float) -> int:
    """A radius to the finest step that isn't finer than its standard error."""
    step = next((step for step in STEPS if step >= error), None)
    if step is None or radius < 2 * error:
        raise ValueError(f"a radius of {radius:.0f} give or take {error:.0f} is too uncertain")
    return int(radius / step + 0.5) * step

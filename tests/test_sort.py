from shapely import STRtree, box

from ibx_deis.trace.forms import Form, form
from ibx_deis.trace.sort import kinds_of_orange


def square(x: float, y: float, wide: float = 9, tall: float = 9) -> Form:
    return form(f"M{x} {y}L{x + wide} {y}L{x + wide} {y + tall}L{x} {y + tall}z")


def test_orange_pieces_by_themselves_are_not_vibration_impacts() -> None:
    parks = STRtree([box(1000, 1000, 1100, 1100)])
    hatching, beside = square(0, 0, 60, 6), square(30, 20, 10, 3)
    covered_dot, border = square(500, 0, 14, 6), square(700, 0, 30, 1)
    assert kinds_of_orange([hatching, beside, covered_dot, border], parks) == [
        "vibration-impacts",
        "vibration-impacts",
        "moderate",
        "park-dots",
    ]

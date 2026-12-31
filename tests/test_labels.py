"""Readings become the right names, and only once."""

import math
from pathlib import Path

import cv2
import numpy as np
import pytest
from numpy.typing import NDArray

from ibx_deis.labels.merge import merge
from ibx_deis.labels.names import (
    Name,
    along,
    load_corrections,
    name_of,
    shown_words,
    tidy,
    two_lines,
)
from ibx_deis.labels.place import Found, along_other, embolden, is_under, moved, without_repeats
from ibx_deis.labels.placed import Text
from ibx_deis.labels.read import Packed, Place, lines_of, parted
from ibx_deis.labels.readings import Reading
from ibx_deis.mapdata import Label

CORRECTIONS = load_corrections(Path(__file__).parent.parent / "data" / "labels.toml")
STREETS = {"72 Street", "73 Street", "Van Sinderen Avenue", "Avenue J", "Broadway"}


def reading(text: str, x: float = 0, width: float = 100, score: float = 0.9) -> Reading:
    return {
        "text": text,
        "score": score,
        "x": x,
        "y": 0,
        "width": width,
        "height": 20,
        "angle": 0,
    }


def label(text: str, y: float, bold: bool = True) -> Label:
    return {"text": text, "at": (0, y), "angle": 0, "size": 30, "length": 90, "bold": bold}


@pytest.mark.parametrize(
    ("text", "expected"),
    [("Avenue ]", "Avenue J"), (".72Street,", "72 Street"), ("East<Side", "East Side")],
)
def test_tidy(text: str, expected: str) -> None:
    assert tidy(text) == expected


def test_a_partial_reading_is_the_street_that_runs_through_it() -> None:
    assert along("Jcker Avenue", {"Knickerbocker Avenue", "Troutman Street"}) == (
        "Knickerbocker Avenue"
    )
    assert along("Ireland Street Ireland Street", {"Ireland Street"}) == "Ireland Street"
    assert along("Avenue", {"4 Avenue", "5 Avenue"}) is None  # it could be either
    assert along("School", {"East 89 Street"}) is None
    assert along("73", {"73 Street"}) is None  # it could be a route or a house


def test_name_of() -> None:
    def name(text: str, here: set[str], score: float = 0.9) -> tuple[str, bool] | None:
        found = name_of(reading(text, score=score), STREETS, here, CORRECTIONS)
        return (found.text, found.bold) if found else None

    assert name("Van Sindern Avenue", {"Van Sinderen Avenue"}) == ("Van Sinderen Avenue", False)
    assert name("Van Sindern Avenue", set()) is None
    assert name("Utice Ave", set()) == ("Utica Ave", True)
    assert name("Harry Avenue", set(), 0.99) == ("Harry Avenue", False)
    assert name("Harry Avenue", set(), 0.8) is None
    assert name("Eldert Lane", {"Eldert Street"}, 0.97) == ("Eldert Lane", False)
    assert name("Livonia Avenue", set(), 0.85) is None  # not the station, `Livonia Ave`
    assert name("wilson Ave", set()) == ("Wilson Ave", True)


def test_a_name_cut_to_a_few_letters() -> None:
    def name(text: str, here: set[str]) -> str | None:
        found = name_of(reading(text), STREETS, here, CORRECTIONS)
        return found.text if found else None

    assert name("'eet", {"Norman Street"}) == "Norman Street"
    assert name("cet", {"80 Street"}) == "80 Street"  # the first letter is cut through
    assert name("'eet", {"Norman Street", "Grove Street"}) == "Street"  # it could be either
    assert name("nue", set()) == "Avenue"
    assert name("JS", {"Hegeman Avenue"}) is None


def test_shown_words() -> None:
    cut = Name("Knickerbocker Avenue", bold=False, read="ocker Avenue")
    assert [each.text for each in shown_words(cut)] == ["Avenue"]
    end = Name("Cornish Avenue", bold=False, read="nue")
    assert [each.text for each in shown_words(end)] == ["Avenue"]


def test_a_name_on_two_lines() -> None:
    def lines(above: str, below: str, here: set[str], near: set[str] = STREETS) -> list[str]:
        found = two_lines(reading(above), reading(below), near | here, here)
        return [each.text for each in found] if found else []

    assert lines("72", "Street", set()) == ["72", "Street"]
    assert lines("Van", "Sinderen", set()) == ["Van", "Sinderen"]  # `Avenue` is a third line
    assert lines("man", "eet", {"Sackman Street"}) == ["Sackman", "Street"]
    assert lines("man", "eet", set(), {"Sackman Street"}) == []  # nothing runs through it
    assert lines("72 Street", "73 Street", STREETS) == []


def test_a_short_line_takes_the_angle_of_the_one_beside_it() -> None:
    street: Reading = {**reading("Street"), "angle": -90}
    number: Reading = {**reading("99", width=30), "angle": 90}
    assert along_other(number, street)["text"] == "66"
    assert along_other(number, street)["angle"] == -90
    assert along_other({**number, "angle": -80}, street)["text"] == "99"
    found = two_lines(reading("81"), reading("Street"), {"87 Street"}, {"87 Street"})
    assert found
    assert [each.text for each in found] == ["87", "Street"]


def test_is_under() -> None:
    above = reading("Stier")
    assert is_under({**above, "y": 20}, above)
    assert not is_under({**above, "y": -20}, above)
    assert not is_under({**above, "x": 100}, above)
    steep: Reading = {**above, "angle": 90}
    assert is_under({**steep, "x": -20}, steep)


def test_a_name_read_twice_is_drawn_once() -> None:
    def text(name: str, x: float) -> Text:
        return {"label": {**label(name, 0), "at": (x, 0)}, "lettering": (x, 0, 90, 30, 0)}

    whole, part, far = text("Broadway", 0), text("Broadway", 30), text("Broadway", 400)
    assert [
        each["label"] for each in without_repeats([Found(part, 4), Found(whole, 8), Found(far, 8)])
    ] == [whole["label"], far["label"]]


def test_what_a_repeat_covers_is_taken_off_too() -> None:
    def text(x: float) -> Text:
        return {"label": {**label("Broadway", 0), "at": (x, 0)}, "lettering": (x, 0, 90, 30, 0)}

    (kept,) = without_repeats([Found(text(0), 8), Found(text(60), 4)])
    x, y, width, height, angle = kept["lettering"]
    assert np.allclose((x, y, width, height, angle), (30, 0, 150, 30, 0))


def letters(angle: float) -> NDArray[np.float32]:
    """The pixels of a word that's turned."""
    font = np.zeros((200, 200), np.uint8)
    cv2.putText(font, "Avenue", (40, 105), cv2.FONT_HERSHEY_SIMPLEX, 1, (1,), 2)
    turn = cv2.getRotationMatrix2D((100, 100), -angle, 1)
    ys, xs = np.nonzero(cv2.warpAffine(font, turn, (200, 200)))
    return np.column_stack((xs, ys)).astype(np.float32)


@pytest.mark.parametrize("angle", [0, 37, -60, 82])
def test_lines_of_steep_lettering(angle: float) -> None:
    (line,) = lines_of(letters(angle))
    along = line.corners[1] - line.corners[0]
    assert abs(math.degrees(math.atan2(along[1], along[0])) - angle) < 4
    assert line.inside.mean() > 0.95


def test_lettering_across_two_places_is_parted() -> None:
    blank = np.zeros((60, 200, 3), np.uint8)
    spots = [Packed(Place(blank, 0, 0), 0, 0), Packed(Place(blank, 0, 0), 200, 0)]

    def boxed(left: float, right: float) -> list[tuple[int, float, float]]:
        corners = np.array([(left, 20), (right, 20), (right, 40), (left, 40)], np.float32)
        return [
            (spots.index(spot), float(inside[:, 0].min()), float(inside[:, 0].max()))
            for spot, inside in parted(corners, spots)
        ]

    assert boxed(30, 370) == [(0, 30, 184), (1, 16, 170)]
    assert boxed(30, 170) == [(0, 30, 170)]


def test_merge_keeps_the_longest() -> None:
    whole, part = reading("Broadway"), reading("Broadw", x=-12, width=70)
    elsewhere = reading("Broadway", x=300)
    assert merge([part, whole, elsewhere]) == [whole, elsewhere]


def test_embolden_the_middle_of_a_station_name() -> None:
    name = [label("East 16th", 0), label("Street", 40, bold=False), label("Station", 80)]
    far = label("Street", 500, bold=False)
    embolden([*name, far])
    assert [each["bold"] for each in name] == [True, True, True]
    assert not far["bold"]


def test_move_applies_only_at_its_place() -> None:
    move, *_ = CORRECTIONS["move"]
    x, y = move["read_at"]
    here: Text = {"label": label("Ave Station", 0), "lettering": (x, y, 200, 38, 0.9)}
    there: Text = {"label": label("Ave Station", 0), "lettering": (x + 900, y, 200, 38, 0.9)}
    assert moved(here, [move])["label"]["at"] == move["to"]
    assert moved(there, [move]) == there
    assert np.allclose(here["label"]["at"], (0, 0))  # the input is left as it was

"""Readings become the right names, and only once."""

from pathlib import Path

import numpy as np
import pytest

from ibx_deis.labels.merge import merge
from ibx_deis.labels.names import along, load_corrections, name_of, tidy
from ibx_deis.labels.place import embolden, moved, without_repeats
from ibx_deis.labels.placed import Text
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
    assert name("Henry Avenue", set(), 0.99) == ("Henry Avenue", False)
    assert name("Henry Avenue", set(), 0.8) is None


def test_a_name_read_twice_is_drawn_once() -> None:
    def text(name: str, x: float) -> Text:
        return {"label": {**label(name, 0), "at": (x, 0)}, "lettering": (x, 0, 90, 30, 0)}

    whole, part, far = text("Broadway", 0), text("Broadway", 30), text("Broadway", 400)
    assert without_repeats([(part, 4), (whole, 8), (far, 8)]) == [whole, far]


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

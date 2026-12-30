"""Readings become the right names, and only once."""

from pathlib import Path

import numpy as np
import pytest

from ibx_deis.labels.merge import merge
from ibx_deis.labels.names import load_corrections, name_of, settle, tidy
from ibx_deis.labels.place import embolden, moved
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


def test_settle() -> None:
    assert settle("Van Sinderen Averue", STREETS) == "Van Sinderen Avenue"
    assert settle("Sinderen Avenue", STREETS) == "Sinderen Avenue"  # cut off by a sheet's edge
    assert settle("74 Street", STREETS) is None  # a wrong number is another street
    assert settle("Nowhere Lane", STREETS) is None


def test_only_checked_misreadings_are_corrected() -> None:
    known = name_of(reading("Van Sinderen Averue"), STREETS, CORRECTIONS)
    assert known == ("Van Sinderen Avenue", False)
    assert name_of(reading("Van Sindern Avenue"), STREETS, CORRECTIONS) is None
    assert name_of(reading("Utice Ave"), STREETS, CORRECTIONS) == ("Utica Ave", True)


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
    [move] = CORRECTIONS["move"]
    x, y = move["read_at"]
    here: Text = {"label": label("Ave Station", 0), "lettering": (x, y, 200, 38, 0.9)}
    there: Text = {"label": label("Ave Station", 0), "lettering": (x + 900, y, 200, 38, 0.9)}
    assert moved(here, [move])["label"]["at"] == move["to"]
    assert moved(there, [move]) == there
    assert np.allclose(here["label"]["at"], (0, 0))  # the input is left as it was

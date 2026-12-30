"""A name as real text: what `place` makes, and the rest of the build uses."""

from pathlib import Path
from typing import TypedDict

from ibx_deis.files import load_json
from ibx_deis.mapdata import Label

type Lettering = tuple[float, float, float, float, float]  # middle, width, height, and angle

TEXT = "map-text.json"
UNREAD = "unread.json"  # the lettering that got no name, as a list of `Lettering`


class Text(TypedDict):
    label: Label
    lettering: Lettering  # what to take off the traced map


def load_texts(folder: Path) -> list[Text]:
    return load_json(folder / TEXT, list[Text])


def load_unread(folder: Path) -> list[Lettering]:
    return load_json(folder / UNREAD, list[Lettering])

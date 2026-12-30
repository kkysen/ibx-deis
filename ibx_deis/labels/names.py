"""Decide which street or station a reading names."""

import re
from collections.abc import Set
from difflib import SequenceMatcher
from pathlib import Path
from typing import NamedTuple, TypedDict

from ibx_deis.files import load_toml
from ibx_deis.labels.readings import Reading
from ibx_deis.mapdata import Label
from ibx_deis.sources.fetch import Pinned


class Move(TypedDict):
    text: str
    read_at: tuple[float, float]
    to: tuple[float, float]


class ByHand(TypedDict):
    read_at: tuple[float, float]
    label: Label


class Corrections(TypedDict):
    """`data/labels.toml`."""

    bold: list[str]
    misread: list[str]
    as_written: list[str]
    read_as: dict[str, str]
    move: list[Move]
    by_hand: list[ByHand]
    font: dict[str, Pinned]


class Name(NamedTuple):
    text: str
    bold: bool


def load_corrections(path: Path) -> Corrections:
    return load_toml(path, Corrections)


def plain(name: str) -> str:
    """A street name as the map writes it: `72nd Place` is `72 Place`."""
    name = name.replace("Saint ", "St. ")
    return re.sub(r"\b(\d+)(st|nd|rd|th)\b", r"\1", name)


def tidy(text: str) -> str:
    """A reading without stray marks, and with the spaces it lost."""
    text = text.strip(" .,:;'`\\|-_<>")
    text = re.sub(r"^Avenue \]$", "Avenue J", text)
    text = re.sub(r"[<>',](?=[A-Z])", " ", text)
    text = re.sub(r"(?<=\d)(?=(Avenue|Street|Place|Road|Drive|Lane|Court)\b)", " ", text)
    return re.sub(r"\s+", " ", text)


def allowed(names: Set[str]) -> set[str]:
    """Names, and the whole-word parts of them that a sheet's edge or a second line leaves."""
    out = set(names)
    for name in names:
        words = name.split()
        for i in range(1, len(words)):
            out |= {" ".join(words[:i]), " ".join(words[i:])}
    return {name for name in out if len(name) >= 4}


def close(text: str, name: str) -> bool:
    """Whether at most two letters are off, and no digit."""
    if abs(len(name) - len(text)) > 1 or re.findall(r"\d+", name) != re.findall(r"\d+", text):
        return False
    shared = sum(block.size for block in SequenceMatcher(None, text, name).get_matching_blocks())
    return len(text) + len(name) - 2 * shared <= 2


def settle(text: str, names: Set[str]) -> str | None:
    """The street this reading is, if there is exactly one it can be."""
    options = allowed(names)
    if text in options:
        return text
    if len(text) < 6:
        return None
    near = [name for name in options if close(text, name)]
    return near[0] if len(near) == 1 else None


def name_of(reading: Reading, streets: Set[str], corrections: Corrections) -> Name | None:
    """What a reading says, if it is a station's name or a street near it."""
    text = tidy(reading["text"])
    text = corrections["read_as"].get(text, text)
    if text in corrections["bold"] and reading["height"] < 200:
        return Name(text, bold=True)
    if text in corrections["as_written"]:
        return Name(text, bold=False)
    settled = settle(text, streets)
    if settled is None or (settled != text and text not in corrections["misread"]):
        return None
    return Name(settled, bold=False)

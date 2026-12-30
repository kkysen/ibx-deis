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

SHORTEST = 4  # letters: less than this could be anything
LIKE = 0.7  # the least of a reading that has to be in a name
CLEARLY = 0.1  # how much more like it that name has to be than any other
SURE = 0.96  # how sure a reading has to be if nothing else confirms it
KINDS = "Street|Avenue|Place|Road|Drive|Lane|Court|Boulevard|Parkway|Way"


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
    as_written: list[str]
    read_as: dict[str, str]
    move: list[Move]
    by_hand: list[ByHand]
    font: dict[str, Pinned]


class Name(NamedTuple):
    text: str
    bold: bool
    read: str  # the reading itself, which can be only part of the name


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


def blocks(text: str, name: str) -> list[tuple[int, int, int]]:
    """The runs of letters that are in both: where in each, and how long."""
    found = SequenceMatcher(None, text.lower(), name.lower(), autojunk=False).get_matching_blocks()
    return [(block.a, block.b, block.size) for block in found if block.size > 1]


def likeness(text: str, name: str) -> float:
    """How much of a reading is in a name. A name that is all there makes up for what else is."""
    found = blocks(text, name)
    if any(size == len(name) for _, _, size in found):
        return 1
    return sum(size for _, _, size in found) / len(text)


def along(text: str, streets: Set[str]) -> str | None:
    """The street this reading names, of those that run through it."""
    if len(text) < SHORTEST or not re.search("[A-Za-z]{2}", text):
        return None
    ranked = sorted(((likeness(text, name), name) for name in streets), reverse=True)
    if not ranked or ranked[0][0] < LIKE:
        return None
    if len(ranked) > 1 and ranked[1][0] > ranked[0][0] - CLEARLY:
        return None
    return ranked[0][1]


def is_whole(reading: Reading, text: str) -> bool:
    """Whether a reading is a street's name by itself, even one that OpenStreetMap doesn't have."""
    words = text.split()
    return (
        reading["score"] > SURE
        and re.fullmatch(rf"[A-Z0-9][\w. /-]* ({KINDS})", text) is not None
        and len(set(words)) == len(words)
    )


def name_of(
    reading: Reading, near: Set[str], here: Set[str], corrections: Corrections
) -> Name | None:
    """What a reading says, if it is a station's name or a street's.

    `near` are the streets around it, and `here` are those that run through it, the way it reads.
    """
    text = tidy(reading["text"])
    text = corrections["read_as"].get(text, text)
    if text in corrections["bold"] and reading["height"] < 200:
        return Name(text, bold=True, read=text)
    if text in corrections["as_written"] or text in near:
        return Name(text, bold=False, read=text)
    if street := along(text, here):
        return Name(street, bold=False, read=text)
    if text in allowed(near) or is_whole(reading, text):
        return Name(text, bold=False, read=text)
    return None

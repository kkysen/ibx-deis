"""Decide which street or station a reading names."""

import re
from collections.abc import Sequence, Set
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
FAIRLY = 0.92  # how sure if it's spelled as a street somewhere on the map is
LEGIBLE = 0.8  # how sure if the street that runs through it has those letters
SPELLED = 0.8  # how much alike a misread line of a station's name and the right one have to be
MOST = 0.8  # of a name's letters: enough to tell it from any other nearby
LEVEL = 8  # degrees: stations' names are printed level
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
    unread: list[Label]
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


def shown_words(name: Name) -> list[Name]:
    """The name with fewer words: those that any of was read, then those that all of was.

    For `nue`, it's just `Avenue`, and for `ocker Avenue`, it's `Avenue` too.
    """
    found = blocks(name.read, name.text)
    if not found:
        return []
    start, stop = found[0][1], found[-1][1] + found[-1][2]
    first = name.text.rfind(" ", 0, start + 1) + 1
    last = name.text.find(" ", stop)
    some = name.text[first : last if last >= 0 else None]
    read = name.read.lower().split()
    every = " ".join(word for word in some.split() if word.lower() in read)
    return [
        name._replace(text=text)
        for text in dict.fromkeys((some, every))
        if text and text != name.text
    ]


def is_kind(text: str) -> bool:
    """Whether a reading is only `Avenue` or the like, or the end of it."""
    bare = re.sub(r"\W", "", text).lower()
    return any(kind.lower().endswith(bare) for kind in KINDS.split("|"))


def letters_left(text: str) -> set[str]:
    """The letters of a cut name, also without the first or last, which can be cut through."""
    bare = re.sub(r"^\W+|\W+$", "", text).lower()
    return {part for part in (bare, bare[1:], bare[:-1]) if len(part) >= 2}


def end_of(reading: Reading, text: str, streets: Set[str]) -> str | None:
    """The street whose name has the few letters that a sheet's edge left.

    With another street running the same way there, they could be of either.
    """
    if reading["score"] < LEGIBLE or len(streets) != 1:
        return None
    (street,) = streets
    name = street.lower()
    ends = any(name.startswith(part) or name.endswith(part) for part in letters_left(text))
    middle = re.sub(r"\W", "", text).lower()
    # The rest of a name whose lower half is cut off is misread, but its start can be right.
    # If it says what kind of street it is, it isn't cut, and `Eldert Lane` isn't Eldert Street.
    starts = (
        len(middle) >= SHORTEST
        and name.startswith(middle[:SHORTEST])
        and not re.search(rf"\b({KINDS})\b", text)
    )
    return street if ends or starts or (len(middle) >= 3 and middle in name) else None


def rest_of(reading: Reading, text: str, known: Set[str]) -> str | None:
    """What a cut name says if it isn't clear which street it's on.

    It's the only street of them all that ends that way, if that's most of its name,
    or else just the last word: `eet` is `Street`.
    """
    if reading["score"] < LEGIBLE:
        return None
    ends = [name for name in known if name.endswith(text)]
    if len(ends) == 1 and len(text) > MOST * len(ends[0]):
        return ends[0]
    *others, last = text.split() or [""]
    if len(" ".join(others)) >= SHORTEST:
        return None  # most of a name is there, and it's better left as it is than cut
    kinds = [
        kind
        for kind in KINDS.split("|")
        if any(kind.lower().endswith(part) for part in letters_left(last))
        or (len(last) >= SHORTEST and kind.lower().startswith(last.lower()))
    ]
    return kinds[0] if len(kinds) == 1 else None


def station_line(text: str, lines: Sequence[str]) -> str | None:
    """The line of a station's name that a reading misspells or runs together."""

    def bare(words: str) -> str:
        return re.sub(r"\W", "", words).lower()

    read = bare(text)
    for line in lines:
        right = bare(line)
        # Longer ones could be a street's: `Livonia Avenue`, not `Livonia Ave`.
        alike = SequenceMatcher(None, read, right, autojunk=False).ratio() > SPELLED
        if alike and min(len(right), len(read)) >= 8 and len(read) <= len(right) + 1:
            return line
    return None


def is_whole(reading: Reading, text: str, known: Set[str]) -> bool:
    """Whether a reading is a street's name by itself, even one that OpenStreetMap doesn't have.

    `known` are the names of all the streets that it has, near or far.
    """
    words = text.split()
    return (
        reading["score"] > (FAIRLY if text in known else SURE)
        and re.fullmatch(rf"[A-Z0-9][\w. /-]* ({KINDS})", text) is not None
        and len(set(words)) == len(words)
    )


def name_of(
    reading: Reading,
    near: Set[str],
    here: Set[str],
    corrections: Corrections,
    known: Set[str] = frozenset(),
) -> Name | None:
    """What a reading says, if it is a station's name or a street's.

    `near` are the streets around it, `here` are those that run through it, the way it reads,
    and `known` are all of them.
    """
    text = tidy(reading["text"])
    text = corrections["read_as"].get(text, text)
    if text in corrections["bold"] and reading["height"] < 200:
        return Name(text, bold=True, read=text)
    if text in corrections["as_written"] or text in near:
        return Name(text, bold=False, read=text)
    if street := along(text, here):
        return Name(street, bold=False, read=text)
    if text in allowed(near) or is_whole(reading, text, known):
        return Name(text, bold=False, read=text)
    if street := end_of(reading, text, here):
        return Name(street, bold=False, read=text)
    level = abs(reading["angle"]) < LEVEL and reading["score"] > LEGIBLE
    if level and (line := station_line(text, corrections["bold"])):
        # Only a cut line is measured as it was read: a misread one still has all its letters.
        return Name(line, bold=True, read=text if line.startswith(text) else line)
    if rest := rest_of(reading, text, known):
        return Name(rest, bold=False, read=text)
    return None


def shown(part: str, read: str) -> str:
    """What to put for a line: just the whole words that were read, or all if some are cut."""
    return read if f" {read} " in f" {part} " else part


def two_lines(
    above: Reading, below: Reading, near: Set[str], here: Set[str]
) -> tuple[Name, Name] | None:
    """What two lines of a street's name say, one printed above the other.

    A name can also have a third line, and either line can have lost letters.
    """
    first, last = tidy(above["text"]), tidy(below["text"])
    last = last.capitalize() if last.capitalize() in KINDS.split("|") else last
    if min(above["score"], below["score"]) < LEGIBLE or min(len(first), len(last)) < 2:
        return None
    fits: set[tuple[str, str]] = set()
    for name in near:
        words = name.split()
        for i in range(1, len(words)):
            top, bottom = " ".join(words[:i]), " ".join(words[i:])
            ends = top.endswith(first), bottom.endswith(last) or f"{bottom} ".startswith(f"{last} ")
            if name in here and first.isdigit() and top.isdigit() and bottom == last:
                # A cut digit is misread, as in `81` for `87`, but the street says which it is.
                ends = len(first) == len(top) and first[0] == top[0], True
            # One line has to be whole, unless the street runs through it.
            if all(ends) and (name in here or top == first or bottom == last):
                fits.add((shown(top, first), shown(bottom, last)))
    if len(fits) == 1:
        top, bottom = fits.pop()
    elif (
        min(above["score"], below["score"]) > FAIRLY
        and re.fullmatch(KINDS, last)
        and re.fullmatch(r"([A-Z][a-z]+ ?)+", first)
        and not re.search(rf"\b({KINDS})$", first)
    ):
        top, bottom = first, last
    else:
        return None
    return Name(top, bold=False, read=first), Name(bottom, bold=False, read=last)

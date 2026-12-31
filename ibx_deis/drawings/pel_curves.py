"""The curves whose radii the 2022 study states, with the radii read from its sheets' tables."""

import json
from collections.abc import Iterable
from pathlib import Path
from typing import TypedDict

import numpy as np
import pymupdf

from ibx_deis.drawings import fit, pel
from ibx_deis.drawings.circle import fit_circle
from ibx_deis.files import load_json
from ibx_deis.geometry import Floats, load_affine, path_data, spot
from ibx_deis.mapdata import Curve, Point
from ibx_deis.step import Inputs

# How the names of a track's curves start, and what the track is called on its layer of the drawing.
TRACKS = {"IBX1": "south", "IBX2": "north"}
HEADER = "RADIUS (FT)"
SAME_ROW = 4  # points
REACH = 25  # feet: the ends given are between the two tracks, which are 14 feet apart
CLOSE = 0.03  # how far a circle fitted to the drawn track can be from the stated radius

Listed = TypedDict(
    "Listed",
    {
        "page": int,
        "names": list[str],  # as in the sheet's table, one for each track
        "from": Point,  # the curve's ends, in points on the page, between the tracks
        "to": Point,
        "offset": Point,  # from the middle of the curve to the middle of its label, in map pixels
        "size": float,
    },
)


class Settings(TypedDict):
    curves: list[Listed]


class Word(TypedDict):
    text: str
    at: Point  # its middle, in points on the page


def words_on(page: pymupdf.Page) -> list[Word]:
    """Each line of text on a page, as the page is turned to be read."""
    found: list[Word] = []
    for block in page.get_textpage().extractDICT()["blocks"]:
        for line in block.get("lines", []):
            box = pymupdf.Rect(line["bbox"]) * page.rotation_matrix
            text = "".join(span["text"] for span in line["spans"]).strip()
            found.append({"text": text, "at": ((box.x0 + box.x1) / 2, (box.y0 + box.y1) / 2)})
    return found


def stated(words: Iterable[Word], name: str) -> int:
    """A curve's radius, from its row of the sheet's table."""
    words = list(words)
    [column] = [word["at"][0] for word in words if word["text"] == HEADER]
    [row] = [word["at"][1] for word in words if word["text"] == name]
    beside = [word for word in words if abs(word["at"][1] - row) < SAME_ROW]
    text = min(beside, key=lambda word: abs(word["at"][0] - column))["text"]
    radius = float(text.replace(",", ""))
    if radius != int(radius):
        raise ValueError(f"{name}'s radius isn't a whole number of feet: {text}")
    return int(radius)


def part(lines: Iterable[Floats], ends: Floats) -> Floats:
    """The part of a track between the points on it that are nearest to two others."""

    def off(line: Floats) -> Floats:
        return np.linalg.norm(line[:, None] - ends, axis=2)

    line = min(lines, key=lambda line: float(off(line).min(axis=0).max()))
    if (far := float(off(line).min(axis=0).max())) > REACH:
        raise ValueError(f"the nearest track is {far:.0f} feet from the end of a curve")
    first, last = sorted(off(line).argmin(axis=0).tolist())
    return line[first : last + 1]


def text_of(radii: Iterable[int]) -> str:
    inner, outer = sorted(radii)
    return f"{inner:,} ft inner, {outer:,} ft outer"


def run(inputs: Inputs, out: Path) -> None:
    affine = load_affine(inputs["affine"])
    curves: list[Curve] = []
    with pymupdf.open(inputs["document"] / "document.pdf") as document:
        for listed in load_json(inputs["settings"], Settings)["curves"]:
            sheet = fit.load(inputs[f"pel-{listed['page']}"])
            words = words_on(document[listed["page"] - 1])
            ends = fit.to_feet(sheet, [listed["from"], listed["to"]])
            found: list[tuple[float, int, Floats]] = []
            for name in listed["names"]:
                runs = sheet["lines"][TRACKS[name.split()[0]]]
                lines = pel.joined(np.array(run) for run in runs)
                along = part(lines, ends)
                radius, drawn = stated(words, name), fit_circle(along).radius
                print(f"  {name}: {radius:,} ft, and {drawn:,.1f} ft as drawn")
                if abs(drawn / radius - 1) > CLOSE:
                    raise ValueError(f"{name} is drawn with a radius of {drawn:.0f}, not {radius}")
                found.append((drawn, radius, along))
            found.sort(key=lambda each: each[0])  # the inner track first
            radii = [radius for _, radius, _ in found]
            if radii != sorted(radii):
                raise ValueError(f"the outer track of {listed['names']} is stated as tighter")
            drawn_lines = [affine.to_pixels(along) for _, _, along in found]
            curves.append(
                {
                    "lines": [path_data(line) for line in drawn_lines],
                    "middle": spot(drawn_lines[-1][len(drawn_lines[-1]) // 2]),
                    "text": text_of(radii),
                    "offset": listed["offset"],
                    "size": listed["size"],
                }
            )
    (out / "curves.json").write_text(json.dumps(curves))

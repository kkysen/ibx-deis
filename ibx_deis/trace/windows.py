"""Trace one row of windows of the map."""

import json
from collections.abc import Sequence
from pathlib import Path
from typing import NamedTuple, TypedDict

import cv2
import numpy as np

from ibx_deis.files import load_json
from ibx_deis.labels.placed import Lettering, load_texts
from ibx_deis.raster import Bytes, Raster, open_raster
from ibx_deis.step import Inputs
from ibx_deis.trace.classify import Kind, classify, fill_under, platforms
from ibx_deis.trace.outlines import (
    CORE,
    PAD,
    Tidy,
    as_building,
    as_printed,
    in_core,
    outlines,
    with_straight_edges,
)
from ibx_deis.trace.traced import TRACED, Dot, Group, Impact, Traced, nothing

SIDE = CORE + 2 * PAD


class Settings(TypedDict):
    top: int


class Style(NamedTuple):
    """How to trace one group of shapes."""

    group: Group
    kind: Kind
    least: int  # smallest area, in pixels
    tolerance: float  # how far the outline may be from the pixels
    opening: int = 0  # drops anything thinner than this
    tidy: Tidy = as_printed


COVER = (
    Style("streets", Kind.STREET, 60, 1.2, 3, with_straight_edges),
    Style("parks", Kind.PARK, 200, 1.2, 3, with_straight_edges),
    Style("yard", Kind.YARD, 200, 1.2, 3, with_straight_edges),
    Style("buildings", Kind.BUILDING, 25, 1.6, 0, as_building),
)
SYMBOLS = (
    Style("orange", Kind.ORANGE, 12, 0.8),
    Style("blue", Kind.BLUE, 30, 0.8),
    Style("purple", Kind.PURPLE, 12, 0.8),
    Style("green", Kind.GREEN, 30, 0.8),
    Style("pink", Kind.PINK, 60, 0.8, 5),
    Style("red", Kind.RED, 12, 0.8),
)
IMPACTS: dict[Kind, Impact] = {Kind.ORANGE: "moderate", Kind.RED: "severe"}


def ringed(ink: Bytes, x: float, y: float, width: int) -> bool:
    """Whether a dot has a black outline, as a marker does and a dash of the tunnel line doesn't."""
    turns = np.linspace(0, 2 * np.pi, 24, endpoint=False)
    seen = np.zeros(24, np.bool_)
    for beyond in range(4):
        reach = width / 2 + beyond
        rows = np.clip(y + reach * np.sin(turns), 0, ink.shape[0] - 1).round().astype(np.intp)
        columns = np.clip(x + reach * np.cos(turns), 0, ink.shape[1] - 1).round().astype(np.intp)
        seen |= ink[rows, columns] > 0
    return float(seen.mean()) >= 0.6


def take_dots(mask: Bytes, ink: Bytes, impact: Impact) -> tuple[Bytes, list[Dot]]:
    """The round impact markers of a window's core, and the mask without any."""
    if not cv2.countNonZero(mask):
        return mask, []
    _, parts, stats, centers = cv2.connectedComponentsWithStats(mask, connectivity=4)
    is_dot = np.zeros(len(stats), np.bool_)
    dots: list[Dot] = []
    for i, (_, _, width, height, area) in enumerate(stats.tolist()):
        box = width * height
        round_enough = abs(width - height) <= 3 and 0.66 * box < area < 0.9 * box
        x, y = centers[i].tolist()
        if i == 0 or not (round_enough and 9 <= width <= 28 and ringed(ink, x, y, width)):
            continue
        is_dot[i] = True
        if in_core(x, y):
            # A little more than the color's own, to reach under the outline.
            radius = round(float(np.sqrt(area / np.pi)) + 1.2, 1)
            dots.append({"at": (x, y), "radius": radius, "impact": impact})
    if not is_dot.any():
        return mask, dots
    return np.where(is_dot[parts.astype(np.intp)], 0, mask).astype(np.uint8), dots


def without_lettering(ink: Bytes, letterings: Sequence[Lettering], left: int, top: int) -> Bytes:
    """Ink without the letters that real text replaces."""
    zone = np.zeros_like(ink)
    for x, y, width, height, angle in letterings:
        x, y = x - left, y - top
        if -200 < x < ink.shape[1] + 200 and -200 < y < ink.shape[0] + 200:
            corners = cv2.boxPoints(((x, y), (width, height), angle))
            cv2.fillConvexPoly(zone, corners.round().astype(np.int32), 1)
    _, parts, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    parts = parts.astype(np.intp)
    within = np.bincount(parts[zone > 0], minlength=len(stats))
    wide, tall, area = (
        stats[:, i] for i in (cv2.CC_STAT_WIDTH, cv2.CC_STAT_HEIGHT, cv2.CC_STAT_AREA)
    )
    # A solid square is the marker of a receptor with no impact, not a letter.
    # One lacks a corner and fills 0.86 of its box; the most solid letter, a bold `n`, fills 0.82.
    square = (abs(wide - tall) <= 2) & (wide >= 9) & (area > 0.84 * wide * tall)
    letter = (within > 0.7 * area) & ~square
    letter[0] = False
    return np.where(letter[parts], 0, ink).astype(np.uint8)


def mask_of(kinds: Bytes, style: Style) -> Bytes:
    mask = (kinds == style.kind).astype(np.uint8)
    if style.opening:
        brush = np.ones((style.opening, style.opening), np.uint8)
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, brush).astype(np.uint8, copy=False)
    return mask


def trace_window(
    raster: Raster, letterings: Sequence[Lettering], left: int, top: int, found: Traced
) -> None:
    """Add the shapes of the window whose core starts at `left` and `top`."""
    if raster.blank(left, top, CORE, CORE):
        return
    left, top = left - PAD, top - PAD
    rgb = raster.window(left, top, SIDE, SIDE)
    if rgb[PAD:-PAD, PAD:-PAD].min() == 255:
        return
    kinds = classify(rgb)
    cover = fill_under(kinds)
    ink = (kinds == Kind.INK).astype(np.uint8)

    def add(
        group: Group, mask: Bytes, least: int, tolerance: float, tidy: Tidy = as_printed
    ) -> None:
        shapes = outlines(mask, least, tolerance, left, top, tidy)
        found["shapes"].setdefault(group, []).extend(shapes)

    ground = (cover != Kind.OUTSIDE).astype(np.uint8)
    ground = cv2.morphologyEx(ground, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    add("ground", ground.astype(np.uint8, copy=False), 5000, 1.5)
    for style in COVER:
        add(style.group, mask_of(cover, style), style.least, style.tolerance, style.tidy)
    add("platforms", platforms(rgb), 600, 1.5)
    for style in SYMBOLS:
        mask = mask_of(kinds, style)
        impact = IMPACTS.get(style.kind)
        if impact:
            mask, dots = take_dots(mask, ink, impact)
            for dot in dots:
                x, y = dot["at"]
                dot["at"] = (round(x + left, 1), round(y + top, 1))
            found["dots"].extend(dots)
        add(style.group, mask, style.least, style.tolerance)
    add("black", without_lettering(ink, letterings, left, top), 5, 0.7)


def run(inputs: Inputs, out: Path) -> None:
    raster = open_raster(inputs["map"])
    letterings = [text["lettering"] for text in load_texts(inputs["text"])]
    top = load_json(inputs["settings"], Settings)["top"]
    found = nothing()
    if top < raster.height:
        for left in range(0, raster.width, CORE):
            trace_window(raster, letterings, left, top, found)
    (out / TRACED).write_text(json.dumps(found))

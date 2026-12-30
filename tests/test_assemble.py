"""The map is refused if a layer is missing or made twice."""

from typing import get_args

import pytest

from ibx_deis.assemble import OTHERWISE, together
from ibx_deis.geometry import Layers
from ibx_deis.mapdata import MarkLayer, ShapeLayer

SHAPES: tuple[ShapeLayer, ...] = get_args(ShapeLayer.__value__)
MARKS: tuple[MarkLayer, ...] = get_args(MarkLayer.__value__)


def part(shapes: tuple[ShapeLayer, ...], marks: tuple[MarkLayer, ...]) -> Layers:
    return {"shapes": {name: [] for name in shapes}, "marks": {name: [] for name in marks}}


def test_together() -> None:
    shapes = tuple(name for name in SHAPES if name not in OTHERWISE)
    whole = together([part(shapes[:9], MARKS[:2]), part(shapes[9:], MARKS[2:])])
    assert set(whole["shapes"]) == set(shapes)
    with pytest.raises(ValueError, match="nothing makes"):
        together([part(shapes[1:], MARKS)])
    with pytest.raises(ValueError, match="made twice"):
        together([part(shapes, MARKS), part(shapes[:1], ())])

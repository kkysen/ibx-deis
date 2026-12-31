"""Sheets are put where they belong, and the right one shows where they overlap."""

from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pytest

from ibx_deis.sheets import register
from ibx_deis.sheets.catalog import Box, Sheet, load_catalog, sheets_of
from ibx_deis.sheets.compose import Patch, Picture, Placed, bands, ownership
from ibx_deis.sheets.extract import swap
from ibx_deis.sheets.features import Features
from ibx_deis.sheets.register import Pair, first_pass, partners, ransac
from ibx_deis.sheets.registration import Placement
from ibx_deis.step import Inputs

DATA = Path(__file__).parent.parent / "data"


def sheet(appendix: str, page: int) -> Sheet:
    return Sheet(appendix, page, (0, 0, 100, 100), 2.0, (0, 0), behind=False, note="")


def placed(page: int, box: Box, rank: int = 0) -> Placed:
    record: Placement = {
        "appendix": "11C",
        "page": page,
        "ft_per_px": 1.0,
        "offset_ft": [0, 0],
        "offset_mosaic_px": [0, 0],
        "frame_px": box,
        "note": "",
    }
    return Placed(record, box, rank)


def shown(sheets: Sequence[Placed]) -> np.ndarray[tuple[int, ...], np.dtype[np.int64]]:
    """How many sheets draw each pixel of a 10 by 4 map."""
    count = np.zeros((4, 10), np.int64)
    for each in sheets:
        left, top, right, bottom = each.box
        count[top:bottom, left:right] += ownership(each, sheets)
    return count


def test_catalog() -> None:
    sheets = sheets_of(load_catalog(DATA / "sheets.toml"))
    assert len({each.name for each in sheets}) == 36
    assert [each.name for each in sheets if each.behind] == ["11C-14"]
    assert sheets[0].feet_per_pixel == 1000 / 389


def test_swap() -> None:
    assert swap(b"abCCddde", 2, 4, 7) == b"abdddCCe"


def test_ransac_ignores_wrong_matches() -> None:
    a = np.random.default_rng(0).uniform(0, 1000, (60, 2))
    b = a * 0.5 + [30, 40]
    b[:20] += 200 + 10 * np.arange(20)[:, None]
    np.testing.assert_array_equal(ransac(a, b, (0.4, 0.6), 2), np.arange(60) >= 20)


def test_partners_are_near_and_alike() -> None:
    there = np.array([[10.0, 10], [50, 10], [90, 10]])
    looks = np.eye(4, dtype=np.float32)
    here = np.array([[-39.0, 5], [1, 5], [40, 5], [300, 5]])
    # The third looks unlike the one that it's near, and the last is near none.
    a, b = partners(
        Features(there, looks[:3]), Features(here, looks[[0, 1, 0, 2]]), np.array([50.0, 5])
    )
    np.testing.assert_array_equal(a, there[:2])
    np.testing.assert_array_equal(b, here[:2])


def test_first_pass_drops_the_pair_that_disagrees() -> None:
    a = np.random.default_rng(0).uniform(0, 100, (20, 2))
    sheets = [sheet("11C", 5), sheet("11C", 6), sheet("11E", 5)]
    right = [
        Pair(0, 1, a, a - [50, 0]),
        Pair(0, 2, a, (a - [10, 20]) / 0.5),
        Pair(1, 2, a, (a + [40, -20]) / 0.5),
    ]
    places = first_pass([*right, Pair(0, 1, a, a - [90, 0])], sheets)
    np.testing.assert_allclose(places, [[1, 0, 0], [1, 50, 0], [0.5, 10, 20]], atol=1e-6)


@pytest.mark.parametrize("needs_retry", [False, True])
def test_registration_repairs_only_the_missing_overlap(
    monkeypatch: pytest.MonkeyPatch, needs_retry: bool
) -> None:
    sheets = [sheet("11C", page) for page in (5, 6, 7)]
    points = np.random.default_rng(0).uniform(0, 100, (20, 2))
    half = Features(points, np.empty((20, 128), np.float32))
    full = Features(points, np.empty((20, 128), np.float32))
    color = np.zeros((100, 100, 3), np.uint8)
    detected: list[int] = []

    def find_full(_color: np.ndarray, _left: int, _top: int, *, shrink: int) -> Features:
        detected.append(shrink)
        return full

    def read_detail(_inputs: Inputs, item: Sheet) -> register.Detail:
        return register.Detail(item, None, half)

    def read_color(_folder: Path, _frame: Box) -> np.ndarray:
        return color

    def match(details: Sequence[register.Detail], i: int, j: int) -> register.Match:
        pair = Pair(i, j, points, points - [50, 0])
        trusted = i == 0 or not needs_retry or details[i].features is details[j].features is full
        candidates = pair if trusted else Pair(i, j, points[:0], points[:0])
        return register.Match(candidates, pair if trusted else None)

    monkeypatch.setattr(register, "read_detail", read_detail)
    monkeypatch.setattr(register, "read_color", read_color)
    monkeypatch.setattr(register, "find", find_full)
    monkeypatch.setattr(register, "match", match)
    places, _ = register.place({f"sheet-{item.name}": DATA for item in sheets}, sheets)

    np.testing.assert_allclose(places, [[1, 0, 0], [1, 50, 0], [1, 100, 0]], atol=1e-6)
    assert detected == ([1, 1] if needs_retry else [])


def test_every_pixel_is_drawn_once() -> None:
    equal = [placed(5, (0, 0, 6, 4)), placed(6, (3, 0, 10, 4))]
    assert (shown(equal) == 1).all()
    ranked = [placed(5, (0, 0, 6, 4)), placed(6, (3, 0, 10, 4), rank=-1)]
    assert (shown(ranked) == 1).all()
    assert ownership(ranked[0], ranked).all()


def test_bands_draw_in_order_and_let_go() -> None:
    made: list[str] = []

    def patch(name: str, box: Box, color: int, *, over: bool = False) -> Patch:
        def make() -> list[Picture]:
            made.append(name)
            size = (box[3] - box[1], box[2] - box[0])
            pixels = np.full((*size, 3), color, np.uint8)
            return [Picture(pixels, np.ones(size, np.bool_), box[0], box[1], over)]

        return Patch(box, make)

    todo = [
        patch("over", (10, 900, 20, 1000), 20, over=True),
        patch("under", (0, 100, 30, 1100), 10),
    ]
    whole = np.concatenate(list(bands(todo, (40, 1200), (40, 1200))))
    expected = np.full((1200, 40, 3), 255, np.uint8)
    expected[100:1100, :30] = 10
    expected[900:1000, 10:20] = 20
    np.testing.assert_array_equal(whole, expected)
    assert made == ["under", "over"]

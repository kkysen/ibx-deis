"""The map's pixels come back as they were written, whatever window is asked for."""

from pathlib import Path

import numpy as np
import pytest

from ibx_deis.raster import SQUARE, Bytes, brightest, darkest, open_raster, write_raster


def picture(height: int = 7, width: int = 5) -> Bytes:
    return np.random.default_rng(0).integers(0, 250, (height, width, 3), np.uint8)


def test_windows(tmp_path: Path) -> None:
    pixels = picture()
    write_raster(tmp_path, 7, 5, [pixels[:3], pixels[3:]])
    raster = open_raster(tmp_path)
    assert (raster.height, raster.width) == (7, 5)
    np.testing.assert_array_equal(raster.window(1, 2, 3, 4), pixels[2:6, 1:4])
    corner = raster.window(-2, 5, 4, 4)
    np.testing.assert_array_equal(corner[:2, 2:], pixels[5:, :2])
    assert (corner[2:] == 255).all() and (corner[:, :2] == 255).all()
    assert (raster.window(50, 50, 2, 2) == 255).all()


def test_only_squares_with_something_are_kept(tmp_path: Path) -> None:
    pixels = np.full((3 * SQUARE + 9, 2 * SQUARE + 5, 3), 255, np.uint8)
    pixels[SQUARE + 3, SQUARE + 7] = 0
    pixels[-1, -1] = 1
    # Bands that don't line up with the squares.
    bands = [pixels[:100], pixels[100:700], pixels[700:]]
    write_raster(tmp_path, *pixels.shape[:2], bands)
    raster = open_raster(tmp_path)
    assert raster.path.stat().st_size == 2 * SQUARE * SQUARE * 3
    np.testing.assert_array_equal(raster.window(0, 0, *pixels.shape[1::-1]), pixels)
    near = (SQUARE - 10, SQUARE - 20, 100, 90)
    np.testing.assert_array_equal(
        raster.window(*near), pixels[SQUARE - 20 : SQUARE + 70, SQUARE - 10 : SQUARE + 90]
    )
    assert not raster.blank(*near)
    assert raster.blank(0, 0, SQUARE, 3 * SQUARE + 9)


def test_missing_rows_are_an_error(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="3 rows"):
        write_raster(tmp_path, 7, 5, [picture(3)])


def test_extremes_of_channels() -> None:
    pixels = picture()
    np.testing.assert_array_equal(darkest(pixels), pixels.min(axis=2))
    np.testing.assert_array_equal(brightest(pixels), pixels.max(axis=2))

"""The map's pixels come back as they were written, whatever window is asked for."""

from pathlib import Path

import numpy as np
import pytest

from ibx_deis.raster import Bytes, brightest, darkest, open_raster, write_raster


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


def test_missing_rows_are_an_error(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="3 rows"):
        write_raster(tmp_path, 7, 5, [picture(3)])


def test_extremes_of_channels() -> None:
    pixels = picture()
    np.testing.assert_array_equal(darkest(pixels), pixels.min(axis=2))
    np.testing.assert_array_equal(brightest(pixels), pixels.max(axis=2))

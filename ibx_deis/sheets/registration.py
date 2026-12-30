"""Where each sheet goes on the joined map: what `register` finds and `compose` uses."""

from typing import TypedDict

from ibx_deis.sheets.catalog import Box


class Placement(TypedDict):
    appendix: str
    page: int
    ft_per_px: float
    offset_ft: list[float]
    offset_mosaic_px: list[float]
    frame_px: Box
    note: str


class Seam(TypedDict):
    sheets: list[str]
    points: int
    median_ft: float
    p95_ft: float
    mean_shift_ft: list[float]


class Registration(TypedDict):
    mosaic_ft_per_px: float
    mosaic_size_px: tuple[int, int]
    formula: str
    sheets: list[Placement]
    seams: list[Seam]

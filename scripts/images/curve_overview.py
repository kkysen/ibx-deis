"""Draw the fitted curves on zoomed-out maps, so their locations are clear."""

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from ibx_deis.cache import Build
from ibx_deis.geometry import Floats, Registration, Sheet, load_registration
from ibx_deis.sheets.catalog import load_catalog
from ibx_deis.sheets.steps import registration
from ibx_deis.sources.steps import sources
from scripts.images.common import DATA, ROOT, font, out_folder
from scripts.images.curve_fits import Fit, fit_curves, picture, sheet_of

BLUE = (0, 70, 200)

Point = tuple[float, float]


@dataclass(frozen=True)
class Label:
    curve: str
    text: str
    at: Point  # the label's top left corner, as a fraction of the panel


@dataclass(frozen=True)
class Panel:
    title: str
    center: Point  # pixels on the sheet `on`
    on: str
    width_ft: float
    size: int
    sheets: list[str]
    labels: list[Label]
    bar_ft: int


def placed() -> Registration:
    """Where the build puts each sheet, from its cache, or made now if it isn't there."""
    step = registration(DATA, sources(DATA).documents)
    with Build(ROOT / ".cache" / "steps") as run:
        return load_registration(run(step))


def sheet_at(where: Registration, name: str) -> Sheet:
    appendix, page = sheet_of(name)
    [sheet] = (s for s in where["sheets"] if (s["appendix"], s["page"]) == (appendix, page))
    return sheet


def frame_of(name: str) -> tuple[int, int, int, int]:
    """The inside of the map's border on a sheet's picture."""
    appendix, _ = sheet_of(name)
    x0, y0, x1, y1 = load_catalog(DATA / "sheets.toml")["appendix"][appendix]["frame"]
    return x0, y0, x1, y1


def to_ft(sheet: Sheet, p: Point | Floats) -> Point:
    """Feet in the joined map of a point of a sheet's picture."""
    x, y = sheet["offset_ft"]
    return x + float(p[0]) * sheet["ft_per_px"], y + float(p[1]) * sheet["ft_per_px"]


def framed(box: tuple[float, float, float, float], point: Point) -> tuple[tuple[float, ...], Point]:
    """A label's box with its margin, and the point of it that's nearest to what it names."""
    around = (box[0] - 12, box[1] - 10, box[2] + 12, box[3] + 10)
    near = (
        min(max(point[0], around[0]), around[2]),
        min(max(point[1], around[1]), around[3]),
    )
    return around, near


def draw_panel(panel: Panel, where: Registration, fits: Mapping[str, Fit]) -> Image.Image:
    size = panel.size
    scale = size / panel.width_ft
    cx, cy = to_ft(sheet_at(where, panel.on), panel.center)
    left, top = cx - panel.width_ft / 2, cy - panel.width_ft / 2
    view = Image.new("RGB", (size, size), (255, 255, 255))
    for name in panel.sheets:
        sheet = sheet_at(where, name)
        x0, y0, x1, y1 = frame_of(name)
        fx, fy = to_ft(sheet, (x0 + 4, y0 + 4))
        crop = picture(name).crop((x0 + 4, y0 + 4, x1 - 4, y1 - 4))
        zoom = sheet["ft_per_px"] * scale
        wide, high = round(crop.width * zoom), round(crop.height * zoom)
        crop = crop.resize((wide, high), Image.Resampling.LANCZOS)
        view.paste(crop, (round((fx - left) * scale), round((fy - top) * scale)))
    pen = ImageDraw.Draw(view)
    small = ImageFont.truetype(font(), 30)
    for label in panel.labels:
        fit = fits[label.curve]
        points = [to_ft(sheet_at(where, fit.sheet), p) for p in fit.arc]
        line = [((x - left) * scale, (y - top) * scale) for x, y in points]
        pen.line(line, fill=BLUE, width=11, joint="curve")
        at = (label.at[0] * size, label.at[1] * size)
        text_box = pen.multiline_textbbox(at, label.text, font=small, spacing=6)
        box, near = framed(text_box, line[len(line) // 2])
        pen.line([near, line[len(line) // 2]], fill=BLUE, width=4)
        pen.rectangle(box, fill=(255, 255, 255), outline=BLUE, width=3)
        pen.multiline_text(at, label.text, font=small, fill=(0, 0, 0), spacing=6)
    bar = panel.bar_ft * scale
    pen.rectangle((20, size - 80, 60 + bar, size - 18), fill=(255, 255, 255))
    pen.line((40, size - 32, 40 + bar, size - 32), fill=(0, 0, 0), width=6)
    pen.text((40, size - 76), f"{panel.bar_ft:,} ft", font=small, fill=(0, 0, 0))
    out = Image.new("RGB", (size, size + 64), (255, 255, 255))
    out.paste(view, (0, 64))
    title = ImageFont.truetype(font(), 40)
    ImageDraw.Draw(out).text((6, 8), panel.title, font=title, fill=(0, 0, 0))
    return out


SMALL, GAP = 1080, 30
BIG = SMALL * 2 + GAP + 64

TERMINAL = Panel(
    "Brooklyn Army Terminal and 65th St",
    (1130, 630),
    "c5",
    2500,
    BIG,
    ["c5", "e5"],
    [
        Label("loop", "Loop: 125 ft", (0.80, 0.02)),
        Label("main-63-out", "Main line: 600 ft", (0.60, 0.56)),
        Label("lead-shop", "Yard track: 270-300 ft", (0.08, 0.50)),
        Label("lead-65", "Yard track: 150-160 ft", (0.02, 0.73)),
        Label("main-65-in", "Main line: 170 ft inner, 180 ft outer", (0.46, 0.75)),
        Label("main-65-out", "Main line: 170 ft inner, 180 ft outer", (0.46, 0.75)),
    ],
    500,
)

OTHERS = [
    Panel(
        "8th Ave",
        (1090, 450),
        "c6",
        3600,
        SMALL,
        ["c5", "c6"],
        [Label("8th", "1,860 ft", (0.60, 0.25))],
        500,
    ),
    Panel(
        "Linden Blvd",
        (1700, 130),
        "c12",
        3600,
        SMALL,
        ["c13", "c12"],
        [Label("linden", "1,460 ft", (0.62, 0.72)), Label("new-lots", "1,890 ft", (0.62, 0.22))],
        500,
    ),
    Panel(
        "Wilson Ave",
        (2150, 1500),
        "e38",
        3600,
        SMALL,
        ["c16", "e38"],
        [Label("wilson-s", "1,830 ft (weak fit)", (0.55, 0.62))],
        500,
    ),
    Panel(
        "Roosevelt Ave",
        (1080, 480),
        "c22",
        2400,
        SMALL,
        ["c22"],
        [Label("roosevelt", "260 ft (probably a switch)", (0.04, 0.60))],
        500,
    ),
]

FOOTER = (
    "Blue: measured curves, with estimated radius. Red: IBX tracks. Black: freight."
    " Maps: MTA IBX DEIS, Appendices 11C and 11E. Estimates, not design values."
)


def overview(where: Registration, fits: Mapping[str, Fit], out: Path) -> None:
    tiles = [draw_panel(panel, where, fits) for panel in OTHERS]
    main_tile = draw_panel(TERMINAL, where, fits)
    size = (BIG + 2 * SMALL + 4 * GAP, main_tile.height + 2 * GAP + 60)
    page = Image.new("RGB", size, (255, 255, 255))
    page.paste(main_tile, (GAP, GAP))
    for i, tile in enumerate(tiles):
        corner = (BIG + 2 * GAP + (i % 2) * (SMALL + GAP), GAP + (i // 2) * (SMALL + 64 + GAP))
        page.paste(tile, corner)
    note = ImageFont.truetype(font(), 34)
    ImageDraw.Draw(page).text((GAP, page.height - 66), FOOTER, font=note, fill=(40, 40, 40))
    page.save(out / "ibx-sharpest-curves-zoomed-out.png")
    print(page.size)


def main() -> None:
    out = out_folder(__doc__)
    font()
    names = [label.curve for panel in [TERMINAL, *OTHERS] for label in panel.labels]
    overview(placed(), fit_curves(names), out)


if __name__ == "__main__":
    main()

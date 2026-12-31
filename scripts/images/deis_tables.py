"""Cut tables out of the DEIS's pages, as PNG and vector SVG pairs.

Where each table is on its page was read off the pages by hand, in PDF points.
"""

import math
import re
import subprocess
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image

from scripts.images.common import (
    APPENDIX_5E,
    CHAPTER_5D,
    document_path,
    out_folder,
    require,
)

APPENDIX_5D = "229956"
DPI = 250
SCALE = DPI / 72
PAD = 10.0


@dataclass(frozen=True)
class Strip:
    """A horizontal band of a page, in PDF points."""

    page: int
    top: float
    bottom: float


@dataclass(frozen=True)
class Word:
    text: str
    x: float
    top: float
    bottom: float


WORD = re.compile(
    r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="[\d.]+" yMax="([\d.]+)">(.*?)</word>'
)


def words_in(bbox: str) -> list[Word]:
    """The words in `pdftotext -bbox`'s output."""
    return [Word(m[4], float(m[1]), float(m[2]), float(m[3])) for m in WORD.finditer(bbox)]


def unique_ids(svg: str, page: int) -> str:
    """A page's SVG contents, with its ids made unique to the page."""
    body = svg[svg.index(">", svg.index("<svg")) + 1 : svg.rindex("</svg>")]
    body = re.sub(r'\bid="', f'id="p{page}-', body)
    body = body.replace('href="#', f'href="#p{page}-')
    return body.replace("url(#", f"url(#p{page}-")


def rules(column: Sequence[int]) -> list[float]:
    """Centers, in points, of the horizontal rules that cross a column of pixels' darkest channels.

    A run of dark pixels that is thicker than a rule is a dark header block,
    whose bottom edge is the first row's top.
    """
    lines: list[float] = []
    run: list[int] = []
    for y, darkest in enumerate(column):
        if darkest < 235:
            run.append(y)
        elif run:
            if len(run) <= 8:
                lines.append((run[0] + run[-1] + 1) / 2 / SCALE)
            else:
                lines.append((run[-1] + 1) / SCALE)
            run = []
    return lines


@dataclass
class Pdf:
    path: Path
    work: Path
    images: dict[int, Image.Image] = field(default_factory=dict)

    def image(self, page: int) -> Image.Image:
        if page not in self.images:
            stem = self.work / f"{self.path.stem}-{page}-{DPI}"
            args = ["-png", "-singlefile", "-r", str(DPI), "-f", str(page), "-l", str(page)]
            subprocess.run(["pdftocairo", *args, self.path, stem], check=True)
            self.images[page] = Image.open(f"{stem}.png").convert("RGB")
        return self.images[page]

    def svg_body(self, page: int) -> str:
        out = self.work / f"{self.path.stem}-{page}.svg"
        args = ["-svg", "-f", str(page), "-l", str(page)]
        subprocess.run(["pdftocairo", *args, self.path, out], check=True)
        return unique_ids(out.read_text(), page)

    def words(self, page: int) -> list[Word]:
        args = ["-bbox", "-f", str(page), "-l", str(page)]
        result = subprocess.run(
            ["pdftotext", *args, self.path, "-"], check=True, capture_output=True, text=True
        )
        return words_in(result.stdout)

    def row_lines(self, page: int, x: float) -> list[float]:
        """The rules that cross the empty cell padding at `x`."""
        image = self.image(page)
        column = image.crop((round(x * SCALE), 0, round(x * SCALE) + 1, image.height))
        channels = column.tobytes()
        return rules([min(channels[i : i + 3]) for i in range(0, len(channels), 3)])


def build(pdf: Pdf, strips: list[Strip], left: float, right: float, out: Path) -> None:
    """Stack strips of pages into `out.png` and `out.svg`."""
    width = right - left
    height = sum(s.bottom - s.top for s in strips) + 2 * PAD
    pages = sorted({s.page for s in strips})
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
        f'width="{width:.2f}pt" height="{height:.2f}pt" viewBox="0 0 {width:.2f} {height:.2f}">',
        f'<rect width="{width:.2f}" height="{height:.2f}" fill="white"/>',
        "<defs>",
        *(f'<g id="page-{p}">{pdf.svg_body(p)}</g>' for p in pages),
        "</defs>",
    ]
    canvas = Image.new("RGB", (round(width * SCALE), round(height * SCALE)), "white")
    y = PAD
    for s in strips:
        h = s.bottom - s.top
        parts.append(
            f'<svg x="0" y="{y:.3f}" width="{width:.2f}" height="{h:.3f}" '
            f'viewBox="{left:.2f} {s.top:.3f} {width:.2f} {h:.3f}" overflow="hidden">'
            f'<use xlink:href="#page-{s.page}"/></svg>'
        )
        box = (left, s.top, right, s.bottom)
        x0, y0, x1, y1 = (round(v * SCALE) for v in box)
        canvas.paste(pdf.image(s.page).crop((x0, y0, x1, y1)), (0, round(y * SCALE)))
        y += h
    parts.append("</svg>")
    out.with_name(out.name + ".svg").write_text("\n".join(parts))
    canvas.save(out.with_name(out.name + ".png"), dpi=(DPI, DPI))
    print(out, canvas.size)


def cut(pdf: Path, page: int, box: tuple[int, int, int, int], out: Path) -> None:
    """One box of a page, as `out.png` and `out.svg`: its left, top, width, and height in points."""
    left, top, width, height = box
    page_args = ["-f", str(page), "-l", str(page)]
    png = [
        "-png",
        "-singlefile",
        "-r",
        str(DPI),
        "-x",
        str(round(left * SCALE)),
        "-y",
        str(round(top * SCALE)),
        "-W",
        str(math.ceil(width * SCALE)),
        "-H",
        str(math.ceil(height * SCALE)),
    ]
    subprocess.run(["pdftocairo", *png, *page_args, pdf, out], check=True)
    svg = ["-svg", "-x", str(left), "-y", str(top), "-W", str(width), "-H", str(height)]
    paper = ["-paperw", str(width), "-paperh", str(height)]
    svg_path = out.with_name(out.name + ".svg")
    subprocess.run(["pdftocairo", *svg, *paper, *page_args, pdf, svg_path], check=True)
    print(out)


# Table 5D-18, the station stairs with adverse effects: page, and box in points.
STAIRS = ("deis-table-5D-18", 22, (62, 72, 490, 412))

# Each table runs over a page break, so the header that's repeated on the second page is skipped.
TRANSFERS: list[tuple[str, list[Strip]]] = [
    ("deis-table-5D-5-transfers-2035", [Strip(14, 189, 677.9), Strip(15, 99.4, 175)]),
    ("deis-table-5D-6-transfers-2050", [Strip(15, 190, 711.2), Strip(16, 99.4, 143)]),
]

# Name, page, top, bottom, left, and right.
CHAPTER: list[tuple[str, int, float, float, float, float]] = [
    ("deis-table-5D-8-bus-2035", 12, 397, 652, 66, 546),
    ("deis-table-5D-10-bus-line-haul-2035", 13, 240, 493, 66, 546),
    ("deis-table-5D-12-bus-max-load-2035", 14, 175, 518, 30, 762),
    ("deis-table-5D-13-bus-over-capacity-2035", 15, 188, 304, 66, 546),
    ("deis-table-5D-20-bus-2050", 23, 271, 504, 66, 546),
    ("deis-table-5D-22-bus-line-haul-2050", 24, 76, 308, 66, 546),
    ("deis-table-5D-24-bus-max-load-2050", 25, 175, 518, 48, 744),
    ("deis-table-5D-25-bus-over-capacity-2050", 26, 174, 279, 66, 546),
]

HEADER_BOTTOM = 110.2  # the bottom rule of the header repeated on continuation pages
APPENDIX: list[tuple[str, list[Strip]]] = [
    (
        "deis-table-app-5D-1-all-bus-routes-2035",
        [Strip(6, 222, 713), Strip(7, HEADER_BOTTOM, 711.5), Strip(8, HEADER_BOTTOM, 582)],
    ),
    (
        "deis-table-app-5D-3-all-bus-routes-2050",
        [Strip(10, 76, 716.5), Strip(11, HEADER_BOTTOM, 711.5), Strip(12, HEADER_BOTTOM, 432)],
    ),
]

# The first page of each crosswalk table in Appendix 5E: AM (5E-20 and 5E-26), then PM.
CROSSWALKS = {2035: (65, 67), 2050: (83, 85)}


def impacted(pdf: Pdf, first: int) -> tuple[list[Strip], int]:
    """A table's title, header, and rows marked `IMPACT`, on `first` and the next page."""
    strips: list[Strip] = []
    count = 0
    for page in (first, first + 1):
        lines = pdf.row_lines(page, 73.6)
        words = pdf.words(page)
        marks = [w for w in words if w.text == "IMPACT" and w.x > 670]
        table_lines = [y for y in lines if 100 < y < 545]
        if page == first:
            title = next(w for w in words if w.text == "Table")
            strips.append(Strip(page, title.top - 2, table_lines[0]))
        for mark in marks:
            middle = (mark.top + mark.bottom) / 2
            top = max(y for y in table_lines if y < middle)
            bottom = min(y for y in table_lines if y > middle)
            if not 8 < bottom - top < 14:
                raise ValueError(f"page {page}: a row from {top} to {bottom} isn't one row tall")
            strips.append(Strip(page, top, bottom))
            count += 1
    last = strips[-1]
    strips[-1] = Strip(last.page, last.top, last.bottom + 0.4)
    return strips, count


def main() -> None:
    out = out_folder(__doc__)
    require("pdftocairo", "pdftotext")
    with tempfile.TemporaryDirectory(dir=out, prefix=".pages-") as work:
        chapter = Pdf(document_path(CHAPTER_5D), Path(work))
        appendix = Pdf(document_path(APPENDIX_5D), Path(work))
        for name, strips in TRANSFERS:
            build(appendix, strips, 66, 452, out / name)
        for name, page, top, bottom, left, right in CHAPTER:
            build(chapter, [Strip(page, top, bottom)], left, right, out / name)
        for name, strips in APPENDIX:
            build(appendix, strips, 66, 546, out / name)
        name, page, box = STAIRS
        cut(chapter.path, page, box, out / name)

        pedestrian = Pdf(document_path(APPENDIX_5E), Path(work))
        for year, starts in CROSSWALKS.items():
            stacked: list[Strip] = []
            for start in starts:
                part, count = impacted(pedestrian, start)
                print(year, start, count, "impacted rows")
                if stacked:  # A blank band of the page's top margin separates AM from PM.
                    stacked.append(Strip(start, 5, 19))
                stacked += part
            build(pedestrian, stacked, 66, 726, out / f"deis-crosswalk-impacts-{year}")


if __name__ == "__main__":
    main()

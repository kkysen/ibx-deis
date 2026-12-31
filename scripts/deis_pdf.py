"""Combine the MTA's IBX DEIS documents, with their appendices, into one PDF with bookmarks.

`data/deis-documents.toml` lists the documents in the DEIS's own order,
each pinned by its hash.
A copy that's already on disk is used if its hash matches,
in `.cache/documents/` or in `pdf/`;
otherwise it's downloaded from the MTA, or from the Wayback Machine if the MTA fails.

Two files are written: the combined copy at `--out`,
and next to it a `-small` copy made smaller without losing anything.
Both are then checked against the originals.
The pages themselves aren't changed.
"""

import argparse
import hashlib
import re
import time
import urllib.error
from collections.abc import Sequence
from http.client import HTTPException
from pathlib import Path
from typing import NotRequired, TypedDict

import pymupdf

from ibx_deis.files import load_toml
from ibx_deis.quotes import DOCUMENTS, ROOT
from ibx_deis.sources.fetch import download

LIST = ROOT / "data" / "deis-documents.toml"
OUT = ROOT / "out" / "ibx-deis.pdf"
ON_DISK = ROOT / "pdf"
TITLE = "IBX Draft Environmental Impact Statement, combined copy"
LINK = "https://www.mta.info/document/{}"
# `id_` asks the Wayback Machine for the file as it was, and `2099` for its latest copy.
SNAPSHOT = "https://web.archive.org/web/2099id_/" + LINK
WAIT = 5  # seconds between tries
# A private key put on a layer before copying it, to find its copy afterwards.
MARK = "DeisLayer"
# A private key that makes one dictionary differ from every other.
KEEP = "DeisKeep"
SPOT_CHECKS = 10


class Document(TypedDict):
    number: str
    title: str
    sha256: str


class DocumentList(TypedDict):
    document: list[Document]


class Destination(TypedDict):
    """Where a bookmark or link goes, as `pymupdf` gives it."""

    kind: int
    to: NotRequired[pymupdf.Point]
    zoom: NotRequired[float]
    bold: NotRequired[bool]
    italic: NotRequired[bool]
    color: NotRequired[tuple[float, float, float]]
    uri: NotRequired[str]
    file: NotRequired[str]
    xref: NotRequired[int]
    page: NotRequired[int]
    collapse: NotRequired[bool]


Bookmark = tuple[int, str, int, Destination]


Link = TypedDict(
    "Link",
    {
        "kind": int,
        "from": pymupdf.Rect,
        "xref": int,
        "page": NotRequired[int],
        "uri": NotRequired[str],
        "file": NotRequired[str],
    },
)


class Part(TypedDict):
    """A document and where its pages are in the combined file, counting from 0."""

    document: Document
    path: Path
    start: int
    pages: int


def order_key(title: str) -> tuple[int, int, str, int]:
    """Where a document goes in the DEIS, from the title the MTA gives it."""
    fixed = {
        "Cover and Table of Contents": 0,
        "Executive Summary": 1,
        # The DEIS lists this neither as a chapter nor as an appendix.
        "Final Scoping Document": 4,
    }
    if title in fixed:
        return (fixed[title], 0, "", 0)
    found = re.match(r"(Chapter|Appendix) (\d+)([A-Z]?)(?:-(\d+))? - ", title)
    if found is None:
        raise ValueError(f"don't know where this document goes: {title!r}")
    kind, number, letter, part = found.groups()
    return (2 if kind == "Chapter" else 3, int(number), letter, int(part or 0))


def short_name(title: str) -> str:
    """A few characters naming a document, for page labels."""
    names = {
        "Cover and Table of Contents": "Cover",
        "Executive Summary": "Summary",
        "Final Scoping Document": "Scoping",
    }
    name = names.get(title, title.partition(" - ")[0])
    return name.replace("Chapter", "Ch").replace("Appendix", "App")


def sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def find_all(documents: Sequence[Document]) -> list[Path]:
    """A file for each document, downloading any that isn't on disk."""
    on_disk = {sha256(path): path for path in sorted(ON_DISK.glob("*.pdf"))}
    found: list[Path] = []
    for document in documents:
        cached = DOCUMENTS / f"{document['number']}.pdf"
        if cached.exists() and sha256(cached) == document["sha256"]:
            found.append(cached)
        elif document["sha256"] in on_disk:
            found.append(on_disk[document["sha256"]])
        else:
            fetch(document, cached)
            found.append(cached)
    return found


def fetch(document: Document, to: Path) -> None:
    """Try the MTA's link and then the Wayback Machine's copy, once each."""
    to.parent.mkdir(parents=True, exist_ok=True)
    partial = to.with_suffix(".part")
    problems: list[str] = []
    for link in (LINK, SNAPSHOT):
        url = link.format(document["number"])
        try:
            found = download(url, partial)
        except (urllib.error.URLError, HTTPException, TimeoutError, ConnectionError) as error:
            problems.append(f"{url}: {error}")
        else:
            if found == document["sha256"]:
                partial.replace(to)
                return
            problems.append(f"{url}: a different file ({found})")
        time.sleep(WAIT)
    partial.unlink(missing_ok=True)
    raise RuntimeError(f"couldn't download {document['title']}:\n" + "\n".join(problems))


def shifted(toc: Sequence[Bookmark], offset: int) -> list[Bookmark]:
    """A document's bookmarks, one level down and moved to where its pages now are."""
    moved: list[Bookmark] = []
    for level, title, page, destination in toc:
        kept = destination.copy()
        # These point into the original file.
        kept.pop("xref", None)
        kept.pop("page", None)
        moved.append((level + 1, title, page + offset if page > 0 else page, kept))
    return moved


Area = tuple[int, ...]
Target = tuple[int, Area, str]


def area(link: Link) -> Area:
    return tuple(round(x) for x in link["from"])


def target(link: Link, start: int) -> str:
    """Where a link goes, with pages counted from the document's start."""
    if link["kind"] == pymupdf.LINK_GOTO:
        return str(link["page"] - start)
    return link.get("uri") or link.get("file") or ""


def links(page: pymupdf.Page, start: int) -> list[Target]:
    """Where each link on a page is and goes."""
    return sorted((x["kind"], area(x), target(x, start)) for x in page.get_links())


REFERENCE = re.compile(r"\b(\d+) 0 R\b")


def carried(
    source: pymupdf.Document, out: pymupdf.Document, text: str, made: dict[int, int]
) -> str:
    """Some PDF source from one file, with whatever it points to copied into the other."""

    def copy(found: re.Match[str]) -> str:
        old = int(found[1])
        if old not in made:
            made[old] = out.get_new_xref()
            body = carried(source, out, source.xref_object(old, compressed=True), made)
            out.update_object(made[old], body)
            if source.xref_is_stream(old):
                out.update_stream(made[old], source.xref_stream_raw(old), compress=False)
                # `update_stream` drops the filter, though these bytes are still filtered.
                for key in ("Filter", "DecodeParms"):
                    kind, value = source.xref_get_key(old, key)
                    if kind != "null":
                        out.xref_set_key(made[old], key, carried(source, out, value, made))
        return f"{made[old]} 0 R"

    return REFERENCE.sub(copy, text)


def keep_groups(source: pymupdf.Document, out: pymupdf.Document, start: int) -> None:
    """Copy each page's transparency group, since `insert_pdf` doesn't and colours would shift."""
    made: dict[int, int] = {}
    for i in range(source.page_count):
        kind, value = source.xref_get_key(source.page_xref(i), "Group")
        if kind != "null":
            group = carried(source, out, value, made)
            out.xref_set_key(out.page_xref(start + i), "Group", group)


def annotation(doc: pymupdf.Document, page: pymupdf.Page, link: Link) -> int:
    """The object number of a link, which `pymupdf` now and then leaves out."""
    if link.get("xref", 0) > 0:
        return link["xref"]
    for xref, kind, _ in page.annot_xrefs():
        if kind != pymupdf.PDF_ANNOT_LINK:
            continue
        _, value = doc.xref_get_key(xref, "Rect")
        rect = pymupdf.Rect([float(x) for x in value.strip("[]").split()])
        rect = (rect * page.transformation_matrix).normalize()
        if tuple(round(x) for x in rect) == area(link):
            return xref
    raise RuntimeError(f"can't find the link at {area(link)} on page {page.number}")


def keep_links(source: pymupdf.Document, out: pymupdf.Document, start: int) -> None:
    """Put back the web links that `insert_pdf` drops or changes.

    It skips some very long addresses,
    and turns a link that opens a file into one that opens another PDF.
    """
    made: dict[int, int] = {}
    for i in range(source.page_count):
        wanted = [x for x in source[i].get_links() if x["kind"] != pymupdf.LINK_GOTO]
        if not wanted:
            continue
        page = out[start + i]
        present = {area(x): x for x in page.get_links()}
        for link in wanted:
            found = present.get(area(link))
            if found is None:
                text = source.xref_object(annotation(source, source[i], link), compressed=True)
                # These point to the original page and its place in the original's structure.
                text = re.sub(r"/P \d+ 0 R|/StructParent \d+", "", text)
                add_annotation(out, page.xref, carried(source, out, text, made))
            elif (found["kind"], target(found, 0)) != (link["kind"], target(link, 0)):
                _, action = source.xref_get_key(annotation(source, source[i], link), "A")
                out.xref_set_key(
                    annotation(out, page, found), "A", carried(source, out, action, made)
                )


def keep_apart(doc: pymupdf.Document) -> None:
    """Make a document's dictionaries differ, so that the smaller copy doesn't merge them.

    This is for a damaged file that `pymupdf` has to repair:
    merging its dictionaries makes some letters vanish from a page of Appendix 14A.
    Fonts' and images' data is still merged.
    """
    for xref in range(1, doc.xref_length()):
        if not doc.xref_is_stream(xref) and doc.xref_object(xref, compressed=True).startswith("<<"):
            doc.xref_set_key(xref, KEEP, str(xref))


def add_annotation(out: pymupdf.Document, page: int, text: str) -> None:
    new = out.get_new_xref()
    out.update_object(new, text)
    kind, value = out.xref_get_key(page, "Annots")
    if kind == "xref":
        array = int(value.split()[0])
        listed = out.xref_object(array, compressed=True)
        out.update_object(array, f"{listed[:-1]} {new} 0 R]")
    else:
        listed = value if kind == "array" else "[]"
        out.xref_set_key(page, "Annots", f"{listed[:-1]} {new} 0 R]")


def combine(
    documents: Sequence[Document], paths: Sequence[Path]
) -> tuple[pymupdf.Document, list[Part]]:
    out = pymupdf.open()
    parts: list[Part] = []
    toc: list[Bookmark] = []
    labels: list[dict[str, str | int]] = []
    hidden: set[str] = set()
    for document, path in zip(documents, paths, strict=True):
        with pymupdf.open(path) as source:
            start = out.page_count
            if source.is_repaired:
                keep_apart(source)
            for xref, layer in source.get_ocgs().items():
                mark = f"{document['number']}-{xref}"
                source.xref_set_key(xref, MARK, f"({mark})")
                if not layer["on"]:
                    hidden.add(mark)
            out.insert_pdf(source)
            keep_groups(source, out, start)
            keep_links(source, out, start)
            parts.append(
                {"document": document, "path": path, "start": start, "pages": source.page_count}
            )
            top: Destination = {"kind": pymupdf.LINK_GOTO, "to": pymupdf.Point(0, 0)}
            toc.append((1, document["title"], start + 1, top))
            toc.extend(shifted(source.get_toc(simple=False), start))
            labels.append(
                {
                    "startpage": start,
                    "prefix": f"{short_name(document['title'])}, p. ",
                    "style": "D",
                    "firstpagenum": 1,
                }
            )
    keep_layers(out, hidden)
    out.set_toc([list(entry) for entry in toc], collapse=1)
    out.set_page_labels(labels)
    out.set_metadata({"title": TITLE})
    return out, parts


def keep_layers(out: pymupdf.Document, hidden: set[str]) -> None:
    """List the copied layers again, since `insert_pdf` doesn't, or hidden ones would show."""
    every: list[str] = []
    off: list[str] = []
    for xref in range(1, out.xref_length()):
        try:
            kind, mark = out.xref_get_key(xref, MARK)
        except pymupdf.mupdf.FzErrorFormat:
            continue  # a number with no object behind it
        if kind == "null":
            continue
        out.xref_set_key(xref, MARK, "null")
        every.append(f"{xref} 0 R")
        if mark in hidden:
            off.append(f"{xref} 0 R")
    if every:
        listed = " ".join(every)
        config = f"<</Order[{listed}]/OFF[{' '.join(off)}]>>"
        out.xref_set_key(out.pdf_catalog(), "OCProperties", f"<</OCGs[{listed}]/D{config}>>")


def save(out: pymupdf.Document, path: Path, small: Path) -> None:
    out.save(path, garbage=1)
    out.close()
    # Reopened so that the smaller copy starts from the file on disk.
    with pymupdf.open(path) as plain:
        plain.save(
            small,
            garbage=4,  # merge identical objects, such as fonts and images
            deflate=True,  # compress only what isn't already, without loss
            use_objstms=1,
        )


def bookmarks(toc: Sequence[Bookmark], offset: int) -> list[tuple[int, str, int, tuple[int, ...]]]:
    result: list[tuple[int, str, int, tuple[int, ...]]] = []
    for level, title, page, destination in toc:
        point = destination.get("to")
        at = () if point is None else (round(point.x), round(point.y))
        result.append((level, title, page - offset if page > 0 else page, at))
    return result


def same_render(a: pymupdf.Page, b: pymupdf.Page, dpi: int) -> bool:
    return a.get_pixmap(dpi=dpi).samples == b.get_pixmap(dpi=dpi).samples


def check(path: Path, parts: Sequence[Part], every_page: bool) -> list[str]:
    """What's wrong with a combined file, compared with the originals."""
    problems: list[str] = []
    with pymupdf.open(path) as out:
        total = sum(part["pages"] for part in parts)
        if out.page_count != total:
            problems.append(f"{out.page_count} pages, not the parts' {total}")
        toc: list[Bookmark] = [(e[0], e[1], e[2], e[3]) for e in out.get_toc(simple=False)]
        tops = [i for i, entry in enumerate(toc) if entry[0] == 1]
        if [toc[i][1] for i in tops] != [part["document"]["title"] for part in parts]:
            return [*problems, "the top-level bookmarks aren't the documents in order"]
        spread = {round(i * (total - 1) / (SPOT_CHECKS - 1)) for i in range(SPOT_CHECKS)}
        for part, top, end in zip(parts, tops, [*tops[1:], len(toc)], strict=True):
            title, start = part["document"]["title"], part["start"]
            with pymupdf.open(part["path"]) as source:
                page = toc[top][2] - 1
                if page != start or out[page].get_text() != source[0].get_text():
                    problems.append(f"{title}: its bookmark isn't on its first page")
                nested = [(level - 1, t, p, d) for level, t, p, d in toc[top + 1 : end]]
                original: list[Bookmark] = [
                    (e[0], e[1], e[2], e[3]) for e in source.get_toc(simple=False)
                ]
                if bookmarks(nested, start) != bookmarks(original, 0):
                    problems.append(f"{title}: its own bookmarks changed")
                for i in range(part["pages"]):
                    if links(out[start + i], start) != links(source[i], 0):
                        problems.append(f"{title}, page {i + 1}: its links changed")
                    if every_page and not same_render(out[start + i], source[i], 36):
                        problems.append(f"{title}, page {i + 1}: renders differently")
                    if start + i in spread and not same_render(out[start + i], source[i], 72):
                        problems.append(f"{title}, page {i + 1}: renders differently at 72 dpi")
    return problems


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUT, help="default: %(default)s")
    parser.add_argument(
        "--check-all-pages", action="store_true", help="render every page to compare it (slow)"
    )
    args = parser.parse_args(argv)
    path: Path = args.out
    every_page: bool = args.check_all_pages
    small = path.with_name(f"{path.stem}-small{path.suffix}")
    listed = load_toml(LIST, DocumentList)
    documents = listed["document"]
    if documents != sorted(documents, key=lambda d: order_key(d["title"])):
        raise SystemExit(f"{LIST} isn't in the DEIS's order")
    path.parent.mkdir(parents=True, exist_ok=True)

    out, parts = combine(documents, find_all(documents))
    pages = out.page_count
    save(out, path, small)
    failed = False
    for made in (path, small):
        problems = check(made, parts, every_page)
        failed = failed or bool(problems)
        print(f"{made}: {len(parts)} documents, {pages} pages, {made.stat().st_size:,} bytes")
        for problem in problems[:40]:
            print(f"  {problem}")
        print(f"  {len(problems)} problems")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

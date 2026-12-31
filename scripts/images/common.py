"""What the image scripts share: where files go, the documents, and the fonts and programs."""

import argparse
import hashlib
import shutil
from collections.abc import Sequence
from pathlib import Path

from ibx_deis.files import load_toml
from ibx_deis.quotes import DOCUMENTS, ROOT
from ibx_deis.sources.fetch import download
from ibx_deis.sources.steps import Listed

DATA = ROOT / "data"
OUT = ROOT / "out" / "images"
FONT = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")

# Documents that only these images use, so the build's list in `data/sources.toml` lacks them.
CHAPTER_5D = "229741"
APPENDIX_5E = "229961"
EXTRA = {
    CHAPTER_5D: "6f3ab5f810d869c9738b7ed2e5f189b4d8b61e24e926a92c4cdda5cb8909996e",
    APPENDIX_5E: "6c6680ade0d1957365ace5e4f71b0476f34921fd850cf8b144f59b0f23757d80",
}


def out_folder(description: str | None, argv: Sequence[str] | None = None) -> Path:
    """The folder to write to, made if it isn't there, from the command line."""
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument(
        "--out", type=Path, default=OUT, help="the folder to write to (default: %(default)s)"
    )
    out: Path = parser.parse_args(argv).out
    out.mkdir(parents=True, exist_ok=True)
    return out


def require(*programs: str) -> None:
    """Stop with a clear message if a program isn't installed."""
    if missing := [program for program in programs if shutil.which(program) is None]:
        raise SystemExit(f"missing {', '.join(missing)}: install poppler's programs")


def font() -> Path:
    if not FONT.exists():
        raise SystemExit(f"missing {FONT}: install the DejaVu fonts")
    return FONT


def pinned(document: str) -> str:
    """The checksum a document has to have."""
    listed = load_toml(DATA / "sources.toml", Listed)
    hashes = {each["id"]: each["sha256"] for each in listed["document"]} | EXTRA
    return hashes[document]


def document_path(document: str) -> Path:
    """A document's PDF, by the number in the MTA's link, downloaded if it isn't cached."""
    path = DOCUMENTS / f"{document}.pdf"
    want = pinned(document)
    if not path.exists():
        DOCUMENTS.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(".partial")
        link = f"https://www.mta.info/document/{document}"
        found = download(link, partial)
        if found != want:
            partial.unlink()
            found = download(f"https://web.archive.org/web/2027id_/{link}", partial)
        if found != want:
            partial.unlink()
            raise SystemExit(f"{link} is a different file ({found})")
        partial.rename(path)
    with path.open("rb") as file:
        found = hashlib.file_digest(file, "sha256").hexdigest()
    if found != want:
        raise SystemExit(f"{path} is a different file ({found})")
    return path

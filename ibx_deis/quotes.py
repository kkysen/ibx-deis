"""`python -m ibx_deis.quotes` checks the quotes in `FINDINGS.md`.

Each one has to be on the page that the next link after it goes to.
Its document is downloaded if it hasn't been.
"""

import re
import subprocess
from collections.abc import Iterator, Mapping, Sequence
from functools import cache
from pathlib import Path
from typing import NamedTuple

from ibx_deis.sources.fetch import download

ROOT = Path(__file__).resolve().parent.parent
DOCUMENTS = ROOT / ".cache" / "documents"
BLOCK = re.compile(r"(?:^>.*\n?)+", re.MULTILINE)
LINK = re.compile(r"mta\.info/document/(\d+)#page=(\d+)")
MARKDOWN_LINK = re.compile(r"\[[^\]]*\]\([^)]*\)")
# An ellipsis, words of ours in brackets, or a new paragraph.
BREAK = re.compile(r"\.\.\.|…|\[[^\]]*\]|\n\s*\n")
AFTER = 400  # letters: how far past a quote its link can be
SHORTEST = 15  # letters: less than this could be anywhere


class Quote(NamedTuple):
    line: int
    passages: list[str]
    document: str | None
    page: int  # counted from 1


def plain(text: str) -> str:
    """Only letters and digits, since layout, line ends, and curly quotes don't matter."""
    return re.sub(r"[^a-z0-9$%]", "", text.lower())


def quotes_in(markdown: str) -> Iterator[Quote]:
    for block in BLOCK.finditer(markdown):
        body = re.sub(r"^> ?", "", block.group(), flags=re.MULTILINE)
        link = LINK.search(markdown, block.start(), block.end() + AFTER)
        passages = [
            passage.strip()
            for passage in BREAK.split(MARKDOWN_LINK.sub("", body))
            if len(plain(passage)) >= SHORTEST
        ]
        line = markdown.count("\n", 0, block.start()) + 1
        yield Quote(line, passages, link[1] if link else None, int(link[2]) if link else 0)


def problem(passage: str, page: int, pages: Sequence[str]) -> str | None:
    """What's wrong with a passage, if anything. It can go on to the next page."""
    want = plain(passage)
    if want in plain("".join(pages[page - 1 : page + 1])):
        return None
    return "on another page" if want in plain("".join(pages)) else "not found"


@cache
def pages_of(document: str) -> Sequence[str]:
    pdf = DOCUMENTS / f"{document}.pdf"
    if not pdf.exists():
        DOCUMENTS.mkdir(parents=True, exist_ok=True)
        partial = pdf.with_suffix(".partial")
        download(f"https://www.mta.info/document/{document}", partial)
        partial.rename(pdf)
    text = subprocess.run(["pdftotext", pdf, "-"], check=True, capture_output=True, text=True)
    return text.stdout.split("\f")


def check(markdown: str, documents: Mapping[str, Sequence[str]]) -> tuple[int, list[str]]:
    """How many passages are right, and what's wrong with the others."""
    right = 0
    wrong: list[str] = []
    for quote in quotes_in(markdown):
        if quote.document is None:
            wrong.append(f"line {quote.line}: no link")
            continue
        for passage in quote.passages:
            found = problem(passage, quote.page, documents[quote.document])
            if found is None:
                right += 1
            else:
                at = f"{quote.document} p. {quote.page}"
                wrong.append(f"line {quote.line}: {found} ({at}): {passage[:110]!r}")
    return right, wrong


def main() -> None:
    markdown = (ROOT / "FINDINGS.md").read_text()
    named = {quote.document for quote in quotes_in(markdown) if quote.document is not None}
    right, wrong = check(markdown, {document: pages_of(document) for document in sorted(named)})
    print(*wrong, f"{right} passages right, {len(wrong)} to look at", sep="\n")
    if wrong:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

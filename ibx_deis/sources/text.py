"""A PDF's text, a page at a time."""

import os
import re
import subprocess
from pathlib import Path

from ibx_deis.cache import Inputs

PAGE = "=== PDF PAGE {} ==="


def tidy(page: str) -> str:
    """The lines with words on them, with the spaces that lay out columns squeezed to one."""
    lines = (re.sub(r"[ \t]+", " ", line).rstrip() for line in page.splitlines())
    return "\n".join(line for line in lines if line)


def run(inputs: Inputs, out: Path) -> None:
    pdf = inputs["pdf"] / "document.pdf"
    # A second name for the same file, so that its bytes aren't kept twice.
    os.link(pdf, out / "document.pdf")
    command = ["pdftotext", "-layout", str(pdf), "-"]
    text = subprocess.run(command, check=True, capture_output=True, text=True).stdout
    pages = text.split("\f")[:-1]
    (out / "document.txt").write_text(
        "\n".join(f"{PAGE.format(n)}\n{tidy(page)}" for n, page in enumerate(pages, 1))
    )

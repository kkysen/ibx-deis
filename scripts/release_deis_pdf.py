"""Combine the DEIS into one PDF, and upload it to a GitHub release.

It uploads the smaller of the two that `scripts.deis_pdf` makes, which lacks nothing.
`uv run python -m scripts.release_deis_pdf` only makes the PDF and says what it would upload.
With `--upload`, it uploads it too, in place of the one there, so that its link stays the same.
"""

import argparse
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from ibx_deis.quotes import ROOT

REPO = "kkysen/ibx-deis"
TAG = "deis-pdf"
TITLE = "IBX DEIS: combined PDF"
NAME = "ibx-deis.pdf"
NOTES = ROOT / "data" / "deis-pdf-notes.md"
LINK = f"https://github.com/{REPO}/releases/download/{TAG}/{NAME}"
MOST = 2 * 1024**3  # bytes: GitHub takes only smaller files

type Run = Callable[[Sequence[str]], int]


def call(command: Sequence[str]) -> int:
    return subprocess.run(command, check=False).returncode


def commands(pdf: Path, *, exists: bool) -> list[list[str]]:
    """What to run to have the release hold a PDF, whether it's there already or not."""
    about = [TAG, "--repo", REPO, "--title", TITLE, "--notes-file", str(NOTES)]
    if not exists:
        # It isn't a version of the map, so it's never the latest one.
        return [["gh", "release", "create", *about, "--latest=false", str(pdf)]]
    return [
        ["gh", "release", "upload", TAG, str(pdf), "--repo", REPO, "--clobber"],
        ["gh", "release", "edit", *about],
    ]


def upload(pdf: Path, run: Run = call) -> None:
    """Upload a PDF, and stop at the first command that fails."""
    exists = run(["gh", "release", "view", TAG, "--repo", REPO, "--json", "tagName"]) == 0
    for command in commands(pdf, exists=exists):
        if run(command) != 0:
            sys.exit(f"failed: {' '.join(command)}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upload", action="store_true", help="upload it, for everyone to see")
    parser.add_argument("--pdf", type=Path, help="a finished PDF, instead of making it again")
    args = parser.parse_args()
    made: Path = args.pdf or ROOT / "out" / "ibx-deis-small.pdf"
    if not args.pdf and call([sys.executable, "-m", "scripts.deis_pdf"]) != 0:
        sys.exit("the PDF wasn't made")
    # GitHub names it as the file is named, and that's in its link.
    pdf = ROOT / "out" / "release" / NAME
    pdf.parent.mkdir(parents=True, exist_ok=True)
    pdf.unlink(missing_ok=True)
    shutil.copyfile(made, pdf)
    size = pdf.stat().st_size
    if size >= MOST:
        sys.exit(f"{pdf} is {size / 1024**3:.1f} GiB, and GitHub takes less than 2")
    print(f"{pdf}: {size / 1e6:.0f} MB")
    if not args.upload:
        print(f"not uploaded: `--upload` puts it at {LINK}")
        return
    upload(pdf)
    print(LINK)


if __name__ == "__main__":
    main()

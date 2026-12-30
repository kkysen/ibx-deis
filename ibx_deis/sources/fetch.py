"""Download a file pinned by checksum."""

import hashlib
import json
import time
import urllib.error
import urllib.request
from http.client import HTTPException
from pathlib import Path
from typing import TypedDict

from ibx_deis.cache import Inputs

TRIES = 3
WAIT = 10  # seconds before trying a link again, longer each time
CHUNK = 1 << 20


class Pinned(TypedDict):
    name: str
    urls: list[str]
    sha256: str


def download(url: str, to: Path) -> str:
    """Save a link's contents, and return their hash."""
    seen = hashlib.sha256()
    # The MTA's site refuses client names it doesn't know, but not Python's own, so that's kept.
    with urllib.request.urlopen(url, timeout=120) as reply, to.open("wb") as file:
        while chunk := reply.read(CHUNK):
            seen.update(chunk)
            file.write(chunk)
    return seen.hexdigest()


def run(inputs: Inputs, out: Path) -> None:
    pinned: Pinned = json.loads(inputs["settings"].read_text())
    target = out / pinned["name"]
    problems: list[str] = []
    for url in pinned["urls"]:
        for attempt in range(1, TRIES + 1):
            try:
                found = download(url, target)
            except (urllib.error.URLError, HTTPException, TimeoutError, ConnectionError) as error:
                problems.append(f"{url}: {error}")
                refused = isinstance(error, urllib.error.HTTPError) and error.code in (403, 404)
                if refused or attempt == TRIES:
                    break
                time.sleep(WAIT * attempt)
                continue
            if found == pinned["sha256"]:
                return
            problems.append(f"{url}: a different file ({found})")
            break
    target.unlink(missing_ok=True)
    raise RuntimeError(f"couldn't download {pinned['name']}:\n" + "\n".join(problems))

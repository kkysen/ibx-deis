"""Save the MTA app's two map styles from Mapbox, and list the layers and sources in them.

The key comes from `$MTA_APP_MAPBOX_KEY`.
It is never printed or saved, and a refusal ends the run.
"""

import argparse
import http.client
import os
import sys
import urllib.error
import urllib.request
from collections.abc import Mapping
from contextlib import AbstractContextManager
from pathlib import Path
from typing import NotRequired, Protocol, TypedDict

from ibx_deis.files import load_json

REPO = Path(__file__).resolve().parents[2]
WORK = REPO / ".cache" / "app"  # where every step keeps its working files
KEY_VARIABLE = "MTA_APP_MAPBOX_KEY"
API = "https://api.mapbox.com"
OWNER = "wfisher"
STYLE_IDS = ("cmpycy7ki004t01pdad6thhyj", "cmpycyfsi004801rz7zsxegj0")


class Source(TypedDict):
    type: NotRequired[str]
    url: NotRequired[str]


Layer = TypedDict(
    "Layer",
    {"id": str, "type": str, "minzoom": NotRequired[float], "source-layer": NotRequired[str]},
)


class Style(TypedDict):
    name: str
    sources: dict[str, Source]
    layers: list[Layer]


class Reply(Protocol):
    def read(self) -> bytes: ...


class Opener(Protocol):
    def __call__(
        self, request: urllib.request.Request, /, *, timeout: float
    ) -> AbstractContextManager[Reply]: ...


def style_file(work: Path, style_id: str) -> Path:
    return work / f"style-{style_id}.json"


def read_key(environment: Mapping[str, str] = os.environ) -> str:
    key = environment.get(KEY_VARIABLE, "").strip()
    if not key:
        sys.exit(f"set ${KEY_VARIABLE} to the MTA app's public Mapbox key")
    return key


def fetch(
    path: str,
    key: str,
    *,
    missing_ok: bool = False,
    opener: Opener = urllib.request.urlopen,
) -> bytes:
    """The body at `path` of the API.

    Errors can quote the URL, which holds the key,
    so only the kind of error is told, and a refusal's body has the key cut out.
    """
    mark = "&" if "?" in path else "?"
    try:
        request = urllib.request.Request(f"{API}{path}{mark}access_token={key}")
        with opener(request, timeout=30) as reply:
            return reply.read()
    except urllib.error.HTTPError as error:
        if missing_ok and error.code == 404:  # an empty tile
            return b""
        body = error.read().decode(errors="replace").replace(key, "<key>")
        sys.exit(f"{path}: refused with {error.code} {body[:200]!r}")
    except (OSError, ValueError, http.client.HTTPException) as error:
        sys.exit(f"{path}: failed with {type(error).__name__}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=WORK, help="folder for working files")
    work: Path = parser.parse_args().work
    key = read_key()
    work.mkdir(parents=True, exist_ok=True)
    for style_id in STYLE_IDS:
        saved = style_file(work, style_id)
        saved.write_bytes(fetch(f"/styles/v1/{OWNER}/{style_id}", key))
        style = load_json(saved, Style)
        print(f"{style_id} {style['name']}: {len(style['layers'])} layers")
        for name, source in style["sources"].items():
            print(f"  source {name}: {source.get('type')} {source.get('url', '')}")
        groups: dict[str, list[str]] = {}
        for layer in style["layers"]:
            described = f"{layer['id']}[{layer['type']} {layer.get('minzoom', 0)}+]"
            groups.setdefault(layer.get("source-layer", "(none)"), []).append(described)
        for group, layers in groups.items():
            print(f"  {group}: {', '.join(layers)}"[:420])


if __name__ == "__main__":
    main()

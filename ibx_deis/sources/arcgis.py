"""Questions to the ArcGIS services that the city publishes its maps on."""

import time
from typing import TypedDict
from urllib.request import urlopen

from pydantic import JsonValue, TypeAdapter

from ibx_deis.mapdata import Point

TRIES = 5
WAIT = 2  # seconds before trying again, doubling each time

type Ring = list[Point]


class Geometry(TypedDict):
    rings: list[Ring]


class Reply(TypedDict, total=False):
    features: list[JsonValue]  # missing if the service failed


def ask(link: str) -> bytes:
    """The reply to a query, with its `features`. The services fail now and then, so try again."""
    text = b""
    for attempt in range(TRIES):
        with urlopen(link, timeout=60) as reply:
            text = reply.read()
        if "features" in TypeAdapter(Reply).validate_json(text):
            return text
        time.sleep(WAIT * 2**attempt)
    raise RuntimeError(f"{link}: {text.decode()}")

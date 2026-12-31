"""The steps that fetch what the map is made from."""

from dataclasses import dataclass
from pathlib import Path
from typing import TypedDict

from ibx_deis.files import load_toml
from ibx_deis.sources import fetch, osm, places, rail_routes, stations, text, zones
from ibx_deis.sources.fetch import Pinned
from ibx_deis.step import Step


class Document(TypedDict):
    id: str
    title: str
    sha256: str


class Listed(TypedDict):
    document: list[Document]
    osm: Pinned
    stations: Pinned
    entrances: Pinned


@dataclass(frozen=True)
class Sources:
    documents: dict[str, Step]  # by the number in the MTA's link
    extract: Step  # OpenStreetMap, as downloaded
    osm: Step
    places: Step  # `places.json`
    zones: Step  # `zones.json`
    rail_routes: Step  # `rail-routes.json`
    stations: Step


def fetching(name: str, pinned: Pinned) -> Step:
    settings = {"name": pinned["name"], "urls": pinned["urls"], "sha256": pinned["sha256"]}
    return Step(f"fetch-{name}", fetch.run, settings=settings)


def document(listed: Document) -> Step:
    link = f"https://www.mta.info/document/{listed['id']}"
    pdf = fetching(
        listed["id"],
        {
            "name": "document.pdf",
            "urls": [link, f"https://web.archive.org/web/2027id_/{link}"],
            "sha256": listed["sha256"],
        },
    )
    return Step(f"document-{listed['id']}", text.run, {"pdf": pdf})


def sources(data: Path) -> Sources:
    listed = load_toml(data / "sources.toml", Listed)
    tables = {name: fetching(name, listed[name]) for name in ("stations", "entrances")}
    extract = fetching("osm", listed["osm"])
    return Sources(
        documents={each["id"]: document(each) for each in listed["document"]},
        extract=extract,
        osm=Step("osm", osm.run, {"extract": extract}),
        places=Step("places", places.run, {"extract": extract}, memory=450),
        zones=Step("zones", zones.run),
        rail_routes=Step("rail-routes", rail_routes.run, {"extract": extract}),
        stations=Step("stations", stations.run, tables),
    )

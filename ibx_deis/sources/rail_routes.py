"""Which subway trains and LIRR lines use each track, from OpenStreetMap's relations."""

import json
from collections import defaultdict
from collections.abc import Iterable
from pathlib import Path

from ibx_deis.files import load_json
from ibx_deis.sources.pbf import Relation, relations
from ibx_deis.step import Inputs

type Routes = dict[int, list[str]]  # by the id of the track

# The LIRR's lines are its tracks, and not its trains, which mostly share the Main Line.
LIRR = {
    "Long Island Main Line": "Main Line",
    "Atlantic Branch": "Atlantic Branch",
    "LIRR Port Washington Branch: New York Penn <=> Port Washington": "Port Washington Branch",
}


def route_of(tags: dict[str, str]) -> str | None:
    """The subway train or the LIRR line that a relation is of, if it's one."""
    name = tags.get("name", "")
    if tags.get("route") == "subway" and name.startswith("NYCS - "):
        ref = tags.get("ref", "").strip("<>")  # <6> is the 6 when it's an express
        # The map shows what runs in the day.
        return ref if len(ref) == 1 and "(late nights)" not in name else None
    return LIRR.get(name) if tags.get("type") == "route" else None


def by_track(found: Iterable[Relation]) -> Routes:
    out: defaultdict[int, set[str]] = defaultdict(set)
    for tags, ways in found:
        if route := route_of(tags):
            for way in ways:
                out[way].add(route)
    # Port Washington trains take the Main Line first.
    return {
        way: sorted(routes - {"Port Washington Branch"} if "Main Line" in routes else routes)
        for way, routes in out.items()
    }


def run(inputs: Inputs, out: Path) -> None:
    routes = by_track(relations(inputs["extract"] / "new-york.osm.pbf", b"route"))
    if missing := set(LIRR.values()) - {name for names in routes.values() for name in names}:
        raise RuntimeError(f"the extract has no {sorted(missing)}")
    (out / "rail-routes.json").write_text(json.dumps(routes))


def load(folder: Path) -> Routes:
    return load_json(folder / "rail-routes.json", dict[int, list[str]])

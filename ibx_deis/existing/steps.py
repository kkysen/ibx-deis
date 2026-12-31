"""The steps for the rail lines and stations that are there today."""

from dataclasses import dataclass
from pathlib import Path

from ibx_deis.existing import freight, places, rail, stops, tracks, zones
from ibx_deis.sources.steps import Sources
from ibx_deis.step import Step


def corridor(osm: Step, affine: Step) -> Step:
    """`corridor.json`: points along the freight line, in map pixels."""
    return Step("corridor", rail.run_corridor, {"osm": osm, "affine": affine})


@dataclass(frozen=True)
class Existing:
    stops: Step  # `stops.json`
    layers: dict[str, Step]  # each a `layers.json`


def existing(
    data: Path, fetched: Sources, registration: Step, affine: Step, line: Step
) -> Existing:
    """`line` is the `corridor` step."""
    osm, stations = fetched.osm, fetched.stations
    placed = {"registration": registration, "affine": affine}
    app = data / "app-stations.json"
    doors = {"stations": stations, "app": app, **placed}
    return Existing(
        stops=Step("stops", stops.run_stops, {"stations": stations, "osm": osm, **placed}),
        layers={
            "tracks": Step("existing-tracks", tracks.run, {"osm": osm, "app": app, **placed}),
            "entrances": Step("entrances", stops.run_entrances, doors),
            "freight-customers": Step(
                "freight-customers",
                freight.run,
                {"customers": data / "freight-customers.toml", "osm": osm, "affine": affine},
            ),
            "places": Step(
                "places-near", places.run, {"places": fetched.places, "corridor": line, **placed}
            ),
            "zones": Step(
                "zones-near", zones.run, {"zones": fetched.zones, "corridor": line, **placed}
            ),
        },
    )

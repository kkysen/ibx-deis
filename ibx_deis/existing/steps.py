"""The steps for the rail lines and stations that are there today."""

from dataclasses import dataclass
from pathlib import Path

from ibx_deis.cache import Step
from ibx_deis.existing import rail, stops, tracks


def corridor(osm: Step, affine: Step) -> Step:
    """`corridor.json`: points along the freight line, in map pixels."""
    return Step("corridor", rail.run_corridor, {"osm": osm, "affine": affine})


@dataclass(frozen=True)
class Existing:
    stops: Step  # `stops.json`
    layers: dict[str, Step]  # each a `layers.json`


def existing(data: Path, osm: Step, stations: Step, registration: Step, affine: Step) -> Existing:
    placed = {"registration": registration, "affine": affine}
    app = data / "app-stations.json"
    doors = {"stations": stations, "app": app, **placed}
    return Existing(
        stops=Step("stops", stops.run_stops, {"stations": stations, "osm": osm, **placed}),
        layers={
            "tracks": Step("existing-tracks", tracks.run, {"osm": osm, "app": app, **placed}),
            "entrances": Step("entrances", stops.run_entrances, doors),
        },
    )

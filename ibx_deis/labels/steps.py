"""The steps that read the map's names and place them as real text."""

from pathlib import Path

from ibx_deis.cache import Step
from ibx_deis.labels import merge, place, read
from ibx_deis.labels.names import load_corrections
from ibx_deis.sources.steps import fetching


def fonts(data: Path) -> dict[str, Step]:
    """The fonts that labels are fitted with, `regular` and `bold`."""
    pinned = load_corrections(data / "labels.toml")["font"]
    return {kind: fetching(f"open-sans-{kind}", font) for kind, font in pinned.items()}


def readings(joined_map: Step, height: int) -> Step:
    """Every piece of lettering on a map at most `height` pixels tall."""
    rows = {
        f"row-{top:05d}": Step(f"labels-{top:05d}", read.run, {"map": joined_map}, {"top": top})
        for top in range(0, height, read.STEP)
    }
    return Step("labels", merge.run, rows)


def labels(data: Path, joined_map: Step, height: int, georeference: Step, osm: Step) -> Step:
    """The names as `map-text.json`: a list of `placed.Text`."""
    return Step(
        "text",
        place.run,
        {
            "corrections": data / "labels.toml",
            "map": joined_map,
            "readings": readings(joined_map, height),
            "georeference": georeference,
            "osm": osm,
            **fonts(data),
        },
    )

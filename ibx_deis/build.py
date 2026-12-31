"""Every step of the build, from the downloads to the finished map."""

import shutil
import subprocess
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from ibx_deis import assemble, backdrop, preview, publish, render, svg
from ibx_deis.cache import Build, at_once
from ibx_deis.drawings.steps import drawings
from ibx_deis.existing.steps import corridor, existing, forecasts
from ibx_deis.geometry import HEIGHT
from ibx_deis.georeference import georeference
from ibx_deis.labels.steps import fonts, labels
from ibx_deis.sheets.steps import joined_map, registration
from ibx_deis.sources.steps import sources
from ibx_deis.step import Step
from ibx_deis.trace.steps import redrawn, sheet_map

BIGGEST_KEPT = 200_000_000  # bytes: an output bigger than this isn't worth keeping in CI's cache


@dataclass(frozen=True)
class Outputs:
    map: Step  # `map.json`
    svg: Step  # `ibx-map.svg`
    png: Step  # `ibx-map.png`
    small: Step  # `overview.webp`, and the page's icons
    context: Step  # `context.webp`
    preview: Step  # `preview.png` and `preview-square.png`
    published: Step  # `geo.json`, `forecasts.json`, and `forecasts.csv`


def outputs(root: Path) -> Outputs:
    data = root / "data"
    fetched = sources(data)
    placed = registration(data, fetched.documents)
    joined = joined_map(data, placed)
    affine = georeference(joined, fetched.osm)
    freight_line = corridor(fetched.osm, affine)
    text = labels(data, joined, HEIGHT, affine, fetched.osm)
    traced = sheet_map(data, joined, HEIGHT, text, freight_line)
    today = existing(data, fetched, placed, affine, freight_line)
    tracks = redrawn(data, traced, text, fetched.osm, affine)
    drawn = drawings(data, fetched.documents, fetched.osm, placed, affine, tracks)
    parts = {
        "redrawn": tracks,
        "registration": placed,
        "stops": today.stops,
        "curves": drawn.curves,
        "study_curves": drawn.study_curves,
        "temporal_separation": drawn.temporal_separation,
        "corridor": freight_line,
        "forecasts": forecasts(data, fetched, today.stops, traced, affine),
    }
    behind = Step(
        "backdrop",
        backdrop.run,
        {
            "osm": fetched.osm,
            "shore": data / "shore.json",
            "sheet_map": traced,
            "registration": placed,
            "affine": affine,
        },
    )
    whole = assemble.step(
        data / "sheets.toml",
        traced,
        affine,
        parts,
        {"backdrop": behind, **today.layers, **drawn.layers},
    )
    picture = Step("svg", svg.run, {"map": whole, "drawer": root / "map"})
    inputs = {"svg": picture, **fonts(data)}
    icon = root / "site" / "icon.svg"
    return Outputs(
        map=whole,
        svg=picture,
        png=Step("png", render.run, inputs),
        small=Step("small-pictures", render.run_small, {**inputs, "icon": icon}),
        context=behind,
        preview=Step(
            "preview",
            preview.run,
            {
                "map": whole,
                "context": behind,
                "land": data / "land.json",
                "affine": affine,
                "icon": icon,
                **fonts(data),
            },
        ),
        published=publish.step(data, whole, affine),
    )


def build(root: Path, *, prune: bool, memory: int) -> list[Path]:
    """Make the map and the page, and return the files to look at."""
    steps = outputs(root)
    out = root / "out"
    out.mkdir(exist_ok=True)
    files = {
        "map.json": steps.map,
        "ibx-map.svg": steps.svg,
        "ibx-map.png": steps.png,
        "context.webp": steps.context,
        **dict.fromkeys(preview.LAYOUTS, steps.preview),
        **dict.fromkeys(("overview.webp", *render.ICONS), steps.small),
        **dict.fromkeys(("geo.json", "forecasts.json", "forecasts.csv"), steps.published),
    }
    # Flushed, so that a log shows each step when it finishes.
    with Build(root / ".cache" / "steps", partial(print, flush=True), memory=memory) as run:
        for name, folder in at_once(run.path_of, files).items():
            shutil.copyfile(folder / name, out / name)
    made = [out / name for name in files]
    subprocess.run(["bun", "install", "--frozen-lockfile"], cwd=root, check=True)
    subprocess.run(["bun", "site/build.ts", *map(str, made)], cwd=root, check=True)
    if prune:
        run.prune(BIGGEST_KEPT)
    return [*made, root / "site" / "dist" / "index.html"]

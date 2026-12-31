"""The steps for everything taken from the DEIS's tables and drawings, and the 2022 study."""

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import NotRequired, TypedDict

from ibx_deis.drawings import (
    abatement,
    bridges,
    curves,
    fit,
    lots,
    pel,
    pel_curves,
    pictures,
    property,
    staging,
    study,
    temporal,
    tunnels,
)
from ibx_deis.files import load_toml
from ibx_deis.mapdata import Point
from ibx_deis.sheets.catalog import dotted_boxes, load_catalog, sheet_name
from ibx_deis.step import Setting, Step

CHAPTER_6 = "229756"  # the DEIS chapter with Table 6-21


class Sheet(TypedDict):
    """A drawing to fit to tax lots."""

    name: str
    document: str
    page: int
    feet_per_point: float
    starts: list[Mapping[str, Setting]]
    plan_rows: list[float]
    line_rows: NotRequired[list[float]]
    lots: list[float]
    lines: Mapping[str, Mapping[str, Setting]]


class Staging(TypedDict):
    document: str
    feet_per_pixel: float
    figure: list[Mapping[str, Setting]]


class Abatement(TypedDict):
    document: str
    areas: list[int]
    frame: list[int]
    deck_pages: list[int]
    absorptive_pages: list[int]
    partly_absorptive: Mapping[str, Setting]
    names: Mapping[str, Setting]


PlanSheet = TypedDict(
    "PlanSheet",
    {"page": int, "from": Point, "to": Point, "platforms": NotRequired[bool]},
)


class Plans(TypedDict):
    """The 2022 study's track plans."""

    document: str
    feet_per_point: float
    plan_rows: list[float]
    sheets: list[PlanSheet]
    yards_west_of: float
    streets_between: Point
    stations: Mapping[str, Setting]
    curves: list[Mapping[str, Setting]]


class Facts(TypedDict):
    """`data/drawings.toml`. What only one step uses is checked by that step."""

    sheet: list[Sheet]
    metropolitan_avenue: Mapping[str, Setting]
    east_new_york: Mapping[str, Setting]
    temporal_separation: Mapping[str, Setting]
    staging: Staging
    abatement: Abatement
    pel: Plans


@dataclass(frozen=True)
class Drawings:
    curves: Step  # `curves.json`
    study_curves: Step  # `curves.json`
    temporal_separation: Step  # `temporal-separation.json`
    layers: dict[str, Step]  # each a `layers.json`


def fitted(sheet: Sheet, documents: dict[str, Step]) -> Step:
    """One drawing's lines in feet, fitted to the tax lots around it."""
    name = sheet["name"]
    around = Step(f"lots-{name}", lots.run_area, settings={"lots": sheet["lots"]})
    settings: dict[str, Setting] = {
        "page": sheet["page"],
        "feet_per_point": sheet["feet_per_point"],
        "starts": sheet["starts"],
        "plan_rows": sheet["plan_rows"],
        "lines": sheet["lines"],
    }
    if "line_rows" in sheet:
        settings["line_rows"] = sheet["line_rows"]
    inputs = {"document": documents[sheet["document"]], "lots": around}
    return Step(f"fitted-{name}", fit.run, inputs, settings)


PLAN_ENDS = (200, 440), (2200, 440)  # the points on each page that `from` and `to` are
PLAN_LAYERS: Mapping[str, Mapping[str, Setting]] = {
    "lot": {"layer": "Pluto_Property"},
    "north": {"layer": "P-TRACK-CL-NB", "least_width": 2},
    "south": {"layer": "P-TRACK-CL-SB", "least_width": 2},
}


def plan(plans: Plans, sheet: PlanSheet) -> Sheet:
    """One of the 2022 study's track plans, with the area that it could cover."""
    (x0, y0), (x1, y1) = start, end = sheet["from"], sheet["to"]
    reach = 700  # feet from the line between the two points to the plan's corners, and some more
    lines = dict(PLAN_LAYERS)
    if sheet.get("platforms"):
        lines["platform"] = {"layer": "P-PLATFORM", "quads": True}
    return {
        "name": f"pel-{sheet['page']}",
        "document": plans["document"],
        "page": sheet["page"],
        "feet_per_point": plans["feet_per_point"],
        "starts": [
            {"page": page, "feet": feet} for page, feet in zip(PLAN_ENDS, (start, end), strict=True)
        ],
        "plan_rows": plans["plan_rows"],
        "lots": [
            min(x0, x1) - reach,
            min(y0, y1) - reach,
            max(x0, x1) + reach,
            max(y0, y1) + reach,
        ],
        "lines": lines,
    }


def pictures_of(documents: dict[str, Step], document: str, pages: list[int]) -> Step:
    name = f"pictures-{document}-{pages[0]:02d}"
    return Step(name, pictures.run, {"document": documents[document]}, {"pages": pages})


def abatement_layers(facts: Abatement, documents: dict[str, Step], placed: dict[str, Step]) -> Step:
    areas: dict[str, Step] = {}
    for base in facts["areas"]:
        images = pictures_of(documents, facts["document"], [base, base + 1, base + 2])
        areas[f"area-{base:02d}"] = Step(
            f"abatement-{base:02d}",
            abatement.run_area,
            {"pictures": images},
            {"base": base, "frame": facts["frame"]},
        )
    settings: dict[str, Setting] = {
        "deck_pages": facts["deck_pages"],
        "absorptive_pages": facts["absorptive_pages"],
        "partly_absorptive": facts["partly_absorptive"],
        "names": facts["names"],
    }
    return Step("abatement", abatement.run_layers, {**areas, **placed}, settings)


def curve_steps(data: Path, documents: dict[str, Step], registration: Step) -> Step:
    path = data / "curves.toml"
    catalog = load_catalog(data / "sheets.toml")
    # Feet per pixel by each sheet's scale bar, end mark included.
    scales = {
        (sheet["appendix"], sheet["page"]): sheet["scale_bar"][0] / sheet["scale_bar"][1]
        for sheet in catalog["sheet"]
    }
    by_sheet: dict[tuple[str, int], list[curves.Listed]] = {}
    for curve in curves.load_catalog(path):
        by_sheet.setdefault((curve["appendix"], curve["page"]), []).append(curve)
    arcs: dict[str, Step] = {}
    for (appendix, page), listed in by_sheet.items():
        name = sheet_name(appendix, page)
        settings: dict[str, Setting] = {
            "appendix": appendix,
            "page": page,
            "feet_per_pixel": scales[appendix, page],
            "longest_break": max(c.get("longest_break", curves.BREAK) for c in listed),
            "lines": [
                {"track": line["track"], "from": line["from"], "to": line["to"]}
                for curve in listed
                for line in curve["lines"]
            ],
        }
        images = pictures_of(documents, catalog["appendix"][appendix]["document"], [page])
        arcs[f"arcs-{name}"] = Step(
            f"curves-{name}", curves.run_sheet, {"pictures": images}, settings
        )
    return Step(
        "curves", curves.run_layers, {"catalog": path, "registration": registration, **arcs}
    )


def drawings(
    data: Path,
    documents: dict[str, Step],
    osm: Step,
    registration: Step,
    affine: Step,
    redrawn: Step,
) -> Drawings:
    """`registration`, `affine`, and `redrawn` are the folders of the files of those names."""
    facts = load_toml(data / "drawings.toml", Facts)
    sheets = {sheet["name"]: fitted(sheet, documents) for sheet in facts["sheet"]}
    on_map = {"affine": affine}
    on_ground = {"osm": osm, "affine": affine}

    acquired = Step("acquired", property.run_acquired, {"document": documents[CHAPTER_6]})
    tubes = facts["east_new_york"]
    bus_lot = Step("lots-bus", lots.run_one, settings={"bbl": tubes["bus_lot"]})
    ends = {
        "south": sheets["east-new-york-south"],
        "north": sheets["east-new-york-north"],
        "bus_lot": bus_lot,
    }
    figures = facts["staging"]
    pages = [page for figure in figures["figure"] if isinstance(page := figure["page"], int)]
    staged = {"pictures": pictures_of(documents, figures["document"], pages)}
    study_sheets = {name: sheet for name, sheet in sheets.items() if name.startswith("study-")}
    plans = facts["pel"]
    plan_sheets = {
        each["name"]: fitted(each, documents)
        for each in (plan(plans, sheet) for sheet in plans["sheets"])
    }
    curved = sorted({page for curve in plans["curves"] if isinstance(page := curve["page"], int)})
    metropolitan = {"fitted": sheets["metropolitan-avenue"], **on_map}
    return Drawings(
        curves=curve_steps(data, documents, registration),
        study_curves=Step(
            "pel-curves",
            pel_curves.run,
            {
                "document": documents[plans["document"]],
                **{f"pel-{page}": plan_sheets[f"pel-{page}"] for page in curved},
                **on_map,
            },
            {"curves": plans["curves"]},
        ),
        temporal_separation=Step(
            "temporal-separation", temporal.run, on_ground, facts["temporal_separation"]
        ),
        layers={
            "property": Step("property", property.run_layers, {"acquired": acquired, **on_map}),
            "metropolitan-avenue": Step(
                "metropolitan-avenue",
                tunnels.run_metropolitan,
                metropolitan,
                facts["metropolitan_avenue"],
            ),
            "east-new-york": Step(
                "east-new-york", tunnels.run_east_new_york, {**ends, **on_map}, tubes
            ),
            "study": Step(
                "study",
                study.run,
                {"redrawn": redrawn, **study_sheets, **on_map},
                {"dotted": dotted_boxes(data)},
            ),
            "pel": Step(
                "pel",
                pel.run,
                {
                    "redrawn": redrawn,
                    "stations": data / "stations.toml",
                    **plan_sheets,
                    **on_map,
                },
                {
                    "stations": plans["stations"],
                    "yards_west_of": plans["yards_west_of"],
                    "streets_between": plans["streets_between"],
                },
            ),
            "bridges": Step(
                "bridges",
                bridges.run,
                {
                    "bridges": data / "bridges.toml",
                    "outlines": data / "bridge-outlines.json",
                    **on_ground,
                },
            ),
            "staging": Step(
                "staging",
                staging.run,
                {**staged, **on_ground},
                {"feet_per_pixel": figures["feet_per_pixel"], "figure": figures["figure"]},
            ),
            "abatement": abatement_layers(
                facts["abatement"], documents, {"registration": registration, **on_map}
            ),
        },
    )

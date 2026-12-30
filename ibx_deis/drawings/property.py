"""What the DEIS's Table 6-21 says would be bought or leased."""

import json
import re
from pathlib import Path
from typing import Literal, TypedDict, get_args

from ibx_deis.cache import Inputs
from ibx_deis.drawings.lots import Ring, download_ids
from ibx_deis.files import load_json
from ibx_deis.geometry import Layers, load_affine, path_data
from ibx_deis.mapdata import Shape, ShapeLayer

type Acquisition = Literal[
    "Full Acquisition",
    "Partial Fee Acquisition",
    "Sublease, Lease and/or Permanent Easement",
    "Air Rights",
]
KINDS: tuple[Acquisition, ...] = get_args(Acquisition.__value__)
LAYERS: dict[Acquisition, ShapeLayer] = {
    "Full Acquisition": "property-full",
    "Partial Fee Acquisition": "property-partial",
    "Sublease, Lease and/or Permanent Easement": "property-easement",
    "Air Rights": "property-air",
}
BOROUGHS = {"Brooklyn": 3, "Queens": 4}
ROW = re.compile(rf"^\s*(Brooklyn|Queens)\s+(\d+)\s+(\d+)\s+(.*?)\s*({'|'.join(KINDS)})", re.M)


class Listed(TypedDict):
    """A row of Table 6-21."""

    bbl: str
    borough: str
    block: str
    lot: str
    address: str
    kind: Acquisition


class Acquired(TypedDict):
    listed: Listed
    rings: list[Ring]


def table(text: str) -> list[Listed]:
    """The lots in Table 6-21, by the DEIS's text."""
    rows = ROW.findall(text[text.index("Table 6-21. Permanent Property") :])
    return [
        {
            "bbl": f"{BOROUGHS[borough]}{int(block):05d}{int(lot):04d}",
            "borough": borough,
            "block": block,
            "lot": lot,
            "address": address,
            "kind": next(k for k in KINDS if k == kind),
        }
        for borough, block, lot, address, kind in rows
    ]


def run_acquired(inputs: Inputs, out: Path) -> None:
    listed = table((inputs["document"] / "document.txt").read_text())
    if len(listed) != 43 or {row["kind"] for row in listed} != set(KINDS):
        raise ValueError(f"Table 6-21 lists 43 lots, but {len(listed)} were read")
    shapes = download_ids([row["bbl"] for row in listed])
    acquired: list[Acquired] = [
        {"listed": row, "rings": shapes[row["bbl"]]["rings"]} for row in listed
    ]
    (out / "acquired.json").write_text(json.dumps(acquired))


def run_layers(inputs: Inputs, out: Path) -> None:
    affine = load_affine(inputs["affine"])
    shapes: dict[ShapeLayer, list[Shape]] = {layer: [] for layer in LAYERS.values()}
    for acquired in load_json(inputs["acquired"] / "acquired.json", list[Acquired]):
        lot = acquired["listed"]
        where = f"{lot['borough']} (block {lot['block']}, lot {lot['lot']})"
        rings = (path_data(affine.to_pixels(r[:-1]), close=True) for r in acquired["rings"])
        shapes[LAYERS[lot["kind"]]].append(
            {"d": "".join(rings), "title": f"{lot['address']}, {where}: {lot['kind']}"}
        )
    layers: Layers = {"shapes": shapes, "marks": {}}
    (out / "layers.json").write_text(json.dumps(layers))

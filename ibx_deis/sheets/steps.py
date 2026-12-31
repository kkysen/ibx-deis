"""The steps from the DEIS's PDFs to one joined map."""

from pathlib import Path

from ibx_deis.sheets import compose, extract, features, register
from ibx_deis.sheets.catalog import load_catalog, sheet_name
from ibx_deis.step import Step

IMAGES = "sheet-"  # how the names of inputs that are a sheet's picture start


def registration(data: Path, documents: dict[str, Step]) -> Step:
    """Where each sheet goes, as `map-registration.json`. Its inputs have the sheets' pictures."""
    path = data / "sheets.toml"
    catalog = load_catalog(path)
    pictures: dict[str, Step] = {}
    found: dict[str, Step] = {}
    for sheet in catalog["sheet"]:
        name = sheet_name(sheet["appendix"], sheet["page"])
        appendix = catalog["appendix"][sheet["appendix"]]
        image = Step(
            f"{IMAGES}{name}",
            extract.run,
            {"document": documents[appendix["document"]]},
            {"page": sheet["page"], "swapped_bytes": sheet.get("swapped_bytes")},
        )
        pictures[f"{IMAGES}{name}"] = image
        found[f"features-{name}"] = Step(
            f"features-{name}",
            features.run,
            {"sheet": image},
            {"frame": appendix["frame"]},
            memory=750,
        )
    return Step("registration", register.run, {"catalog": path, **pictures, **found}, memory=2700)


def joined_map(data: Path, placed: Step) -> Step:
    """The map's pixels; read them with `ibx_deis.raster`."""
    images = {name: made for name, made in placed.inputs.items() if name.startswith(IMAGES)}
    inputs = {"catalog": data / "sheets.toml", "registration": placed, **images}
    return Step("joined-map", compose.run, inputs)

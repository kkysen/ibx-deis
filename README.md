# IBX DEIS map

This repo builds a single map of the whole Interborough Express (IBX),
using the maps in the Draft Environmental Impact Statement (DEIS) from the Metropolitan Transportation Authority (MTA).
The code is released under the [MIT](LICENSE) license, and the repo is at [github.com/kkysen/ibx-deis](https://github.com/kkysen/ibx-deis).

## Background

The IBX is a light rail line that the MTA plans to build between Brooklyn and Queens.
It would follow an existing freight rail line from Brooklyn Army Terminal to Roosevelt Avenue.
The MTA published the Draft EIS on December 30, 2026, and comments close on February 8, 2027.

The DEIS's maps are images spread across dozens of separate PDF pages, which makes it hard to see the line as a whole.
This repo joins those pages into one map
and turns it into a single SVG (a scalable vector image) with real text, separate layers, and text that appears when you hover.

[`FINDINGS.md`](FINDINGS.md) sets out what we found in the DEIS, with quotes and page links,
along with questions to ask the MTA.

## What the map shows

- Streets and buildings.
- IBX and freight tracks and stations.
- Existing subway and Long Island Rail Road (LIRR) tracks, platforms, names, and entrances.
- Noise and vibration impacts, and the proposed noise walls and decks.
- Property acquisitions and easements (rights to use part of a property).
- Bridges to be built, replaced, or changed.
- Possible construction staging areas.
- The Temporal Separation Alternative, a variation in which freight and IBX trains share part of the corridor by time of day.
- Estimated curve radii.
- The East New York and Metropolitan Avenue tunnels.

## How it works

The build runs through these steps in order.

1. Extract the map images from the DEIS PDFs.
2. Match the overlapping sheets and join them.
3. Line the result up with New York State Plane coordinates by matching its streets to those in OpenStreetMap.
4. Read the street labels and turn them into real text.
5. Trace the shapes into vectors.
6. Add layers from the DEIS's tables and drawings and from the other sources.

## Sources

- The MTA's IBX DEIS and its 2022 Planning and Environmental Linkages (PEL) study.
- OpenStreetMap, © OpenStreetMap contributors, available under the Open Database License (ODbL) (https://www.openstreetmap.org/copyright).
- New York City's MapPLUTO tax lot data.
- Station data from https://github.com/kkysen/mta-od-data.
- Station outlines processed from the map in the MTA app.

## Accuracy

This is an unofficial map, and the MTA did not make or endorse it.
Some things on it are estimates or approximations, and their hover text says so.
The curve radii are measured from the drawings.
The DEIS does not say which tubes of the East New York Tunnel the IBX uses.
Three short stretches of track are missing from the DEIS maps, so they come from the older 2022 study.
For anything official, use the DEIS.

## Website

The website will be at <https://kkysen.github.io/ibx-deis/>.
It is hosted on GitHub Pages, and GitHub Actions builds and publishes it on each push to `main`.

On it, you can:

- Zoom to a station, and hide everything but the area around it.
- Turn layers on and off.
- Tap or hover over something to see what it is.
- Save the current view as an SVG or PNG.
- Download the full map as an SVG or PNG.

The page's address keeps track of your view, so opening a link to it brings back the same view.

## Building

First, install [`mise`](https://mise.jdx.dev),
along with `pdftotext` from Poppler (the `poppler-utils` package on Debian and Ubuntu).
Then run:

```sh
mise install
uv run python -m ibx_deis
```

`mise` installs `uv`, `bun`, and `pre-commit`, and `uv` installs Python and its packages.

The build makes these:

- `out/map.json`, the map's data.
- `out/ibx-map.svg`, the map.
- `out/ibx-map.png`, the map as an image at half size (14,368 × 15,000 pixels).
- `site/dist/`, the website.

The first build downloads about 700 MB, mostly OpenStreetMap's New York extract and the MTA's PDFs.
Every download is pinned by checksum, except the tax lots, which come from the city's live service.
PDFs and generated files are not kept in git, because the build downloads or makes them.

The result of each step is cached in `.cache/steps/`,
keyed by the step's inputs, code, settings, and package versions.
This means that a later build runs only the steps that something has changed for.
Adding `--prune` to the build command deletes the cached results that the build didn't use,
along with any bigger than 200 MB.

Python (`ibx_deis/`) turns the documents into map data.
TypeScript (`map/`) draws the map from that data, both for the SVG file and on the website (`site/`).
The `data/` folder has the small tables that were entered or checked by hand,
with where each value came from.

To set up the checks as git hooks, run `pre-commit install`.
To run every check, run `pre-commit run --all-files`.

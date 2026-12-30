# IBX DEIS map

This repo builds a single map of the whole Interborough Express (IBX),
using the maps in the Draft Environmental Impact Statement (DEIS) from the Metropolitan Transportation Authority (MTA).
The code is released under the [MIT](LICENSE) license, and the repo is at github.com/kkysen/ibx-deis.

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

## Status

The repo is still being built, and the single build command, the PNG, and the website do not exist yet.
When it is finished, the repo will build the SVG and a PNG made from it.
It will also publish a GitHub Pages site where people can zoom to a station, turn layers on and off,
and save the current view as SVG or PNG.
PDFs and generated files are not kept in git, because the build downloads or makes them.

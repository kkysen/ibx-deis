# IBX DEIS Map

A [combined map](https://kkysen.github.io/ibx-deis/) visualizing the [IBX](https://ibx.mta.info/) [DEIS](https://ibx.mta.info/deis/).

This repo builds a single map of the whole Interborough Express (IBX),
using the maps in the Draft Environmental Impact Statement (DEIS) from the Metropolitan Transportation Authority (MTA).

## Background

The IBX is a light rail line that the MTA plans to build between Brooklyn and Queens.
It would follow an existing freight rail line from Brooklyn Army Terminal to Roosevelt Avenue.
The MTA published the Draft EIS on December 30, 2026, and comments close on February 8, 2027.

The DEIS's maps are images spread across dozens of separate PDF pages, which makes it hard to see the line as a whole.
This repo joins those pages into one map
and turns it into a single SVG (a scalable vector image) with real text, separate layers, and text that appears when you hover.

## What the map shows

- Streets and buildings.
- IBX and freight tracks and stations.
- Existing subway and Long Island Rail Road (LIRR) tracks, platforms, names, and entrances.
- Noise and vibration impacts, and the proposed noise walls and decks.
- Property acquisitions and easements (rights to use part of a property).
- Bridges to be built, replaced, or changed.
- Possible construction staging areas.
- Points of interest within a mile of the line, from OpenStreetMap.
- Freight customers and the sidings they have as of 2020, from the MTA's 2022 study,
  with the siding tracks drawn where OpenStreetMap has them.
- Bus routes that the DEIS has ridership forecasts for.
- Charts of the DEIS's ridership forecasts for 2035 and 2050,
  for IBX stations, the subway stations and entrances near them, and bus routes.
  They cover transfers, how crowded stairs and turnstiles would be, and how many riders are on trains and buses.
- The tracks and platforms in the MTA's 2022 study, to compare with the DEIS's.
  The map also labels 10 of the study's curves,
  by Brooklyn Army Terminal and where the study ran trains on streets,
  with the study's own radii for the inner and outer tracks.
- NYC's Industrial Business Zones.
- The Temporal Separation Alternative, a variation in which freight and IBX trains share part of the corridor by time of day.
- Estimated curve radii.
- The East New York and Metropolitan Avenue tunnels.

## Findings

[`FINDINGS.md`](FINDINGS.md) sets out what we found in the DEIS, with quotes and page links,
along with questions to ask the MTA.
It is written for the public
and for members of the [Effective Transit Alliance (ETA)](https://www.etany.org) who are preparing comments on the DEIS.
These are some of the main findings:

- [The Metropolitan Avenue tunnel](FINDINGS.md#1-the-metropolitan-avenue-tunnel):
  [ETA's 2024 report](https://etany.org/ibx-all-faiths-tunnel) argued for a tunnel under All Faiths Cemetery instead of running trains on Metropolitan Avenue.
  The MTA later chose the tunnel, which ETA counts as a major win.
- [Service and headways](FINDINGS.md#2-service-and-headways):
  The DEIS plans a train every 5 minutes at peak, every 10 minutes during the day off-peak, and every 15 minutes overnight.
  That falls short of ETA's request for the ability to run trains every 90 seconds, and every 3 to 4 minutes off-peak.
- [Platform height](FINDINGS.md#4-platform-height):
  One chapter of the DEIS says the stations would have high-level platforms, and another says low-level ones.
  This decides whether the high-floor trains that ETA has asked for could use the stations.
- [Transfers](FINDINGS.md#8-transfers):
  The DEIS does not describe how any transfer would work,
  yet it forecasts that some stairs at transfer stations will be badly crowded or failing in 2035.
- [Brooklyn Army Terminal, the yard, and the loop](FINDINGS.md#10-brooklyn-army-terminal-the-yard-and-the-loop):
  The DEIS does not explain how trains would turn around at the Brooklyn Army Terminal station,
  or say whether the loop of track north of it belongs to the train yard or the main line.
- [Curves and speeds](FINDINGS.md#11-curves-and-speeds):
  The DEIS gives no curve radius (how tight a curve is) for the main line or the yard.
  We estimate from its noise maps that the curve at 2nd Avenue and 65th Street has a radius of 170 to 180 feet,
  far tighter than the 465 feet in the MTA's 2022 planning study.
  The real curve could be somewhat gentler than our estimate.
- [Freight and CSX](FINDINGS.md#13-freight-csx-and-the-temporal-separation-alternative):
  CSX, a freight railroad, owns the three miles of line in Queens, and we found no decision on an agreement with it.
  Our reading is that this part of the IBX depends on CSX's consent.
- [Noise](FINDINGS.md#16-noise):
  As far as we could find, the noise model does not count switches, crossovers,
  or the screech of wheels on tight curves as sources of noise.

The document ends with [questions for ETA to ask the MTA](FINDINGS.md#what-eta-should-ask-the-mta), such as:

- Are the platforms high-level or low-level?
- Will the signaling, yard, terminals, and power be sized now for trains every 90 seconds?
- At each station, how would riders transfer, and how long is the walk?
- What is the status of an agreement between the MTA and CSX, and what happens to the schedule without a deal?

## How it works

The build runs through these steps in order.

1. Extract the map images from the DEIS PDFs.
2. Match the overlapping sheets and join them.
3. Line the result up with New York State Plane coordinates by matching its streets to those in OpenStreetMap.
4. Read the street labels and turn them into real text.
5. Trace the shapes into vectors.
6. Add layers from the DEIS's tables and drawings and from the other sources.

## Sources

- The MTA's [IBX DEIS](https://ibx.mta.info/deis/) and its 2022 [Planning and Environmental Linkages (PEL) study](https://www.mta.info/document/114891).
- [OpenStreetMap](https://www.openstreetmap.org), [© OpenStreetMap contributors](https://www.openstreetmap.org/copyright), available under the [Open Database License (ODbL)](https://opendatacommons.org/licenses/odbl/).
  Which trains use each existing track, and the freight sidings, also come from OpenStreetMap.
- Bus routes from the MTA's [bus routes data](https://data.ny.gov/d/bzwk-3hb4).
- NYC's [MapPLUTO](https://www.nyc.gov/content/planning/pages/resources/datasets/mappluto-pluto-change) tax lot data.
- Outlines of bridges from NYC's [planimetric database](https://data.cityofnewyork.us/d/r9cu-9r7b).
- [Industrial Business Zone](https://edc.nyc/industry/industrial-and-manufacturing) boundaries from NYCEDC, which says they are for reference only.
- Station data aggregated in [mta-od-data](https://github.com/kkysen/mta-od-data).
- Station outlines processed from the map in the [MTA app](https://play.google.com/store/apps/details?id=info.mta.mymta).

## Accuracy

This is an unofficial map, and the MTA did not make or endorse it.
Some things on it are estimates or approximations, and their hover text says so.
The curve radii for the DEIS's design are our estimates, measured from its drawings,
since the DEIS does not state them.
The radii for the 2022 study's curves are not estimates,
but are copied from the tables on the study's track plans.
The DEIS does not say which tubes of the East New York Tunnel the IBX uses.
The DEIS maps leave out the tracks in a few places, so the map takes those from the older 2022 study.
The longest is under the decking between 2nd Avenue and 4th Avenue in Brooklyn,
where the DEIS's noise maps draw one dotted line for all the tracks;
there the map shows both IBX tracks and the freight track.
The DEIS's Figure 6-1 draws the IBX tracks in about the same place.
We drew the curves that join them to the DEIS's own tracks at each end.
All of these are marked as approximate in their hover text.
For anything official, use the DEIS.

## Website

The website is hosted on GitHub Pages, and GitHub Actions builds and publishes it on each push to `main`.

On it, you can:

- Zoom to a station, and show only the DEIS map sheet around it
  (a rectangle covering the same area as the DEIS's own station sheet).
- Turn layers on and off.
- Tap or hover over something to see what it is.
- Click a station, a subway entrance, or a bus route to see its ridership forecasts
  for 2035, 2050, or both, and for the morning rush, the evening rush, or both.
  The East New York and Woodside LIRR stations show their 2024 ridership instead,
  because the DEIS has no forecasts for them.
- Save the current view as an SVG or PNG.
- Download the full map as an SVG or PNG.

The page's address keeps track of your view, so opening a link to it brings back the same view.

## Data

The data behind the map is published for people who write programs
or use GIS (mapping) software such as QGIS.
Map files are GeoJSON, with longitude and latitude in WGS 84,
and the ridership forecasts are JSON and CSV.
Each file's address stays the same, though its contents change when the site is rebuilt.
Web pages on other sites can load the files too.

- [`index.json`](https://kkysen.github.io/ibx-deis/data/index.json) lists every file with its address, title, description,
  how it was processed, format, size, sources, credit, and license,
  and the Git commit that the site was built from.
- [`ibx-deis-data.zip`](https://kkysen.github.io/ibx-deis/data/ibx-deis-data.zip) has every file, including `index.json`.

For example, in Python with `geopandas`, this prints the total length of the IBX tracks in feet:

```python
import geopandas

tracks = geopandas.read_file("https://kkysen.github.io/ibx-deis/data/ibx-tracks.geojson")
print(tracks[tracks.track == "ibx"].to_crs(2263).length.sum(), "feet")
```

Every GeoJSON file repeats its own entry from `index.json` in a top-level `metadata` member.
Every feature (each point, line, or shape) has a `layer` property.
Layers that are on the map also have `layer_name`, which is the map's name for the layer,
and their features often have `title`, which is the text the map shows when you hover over them.
`approximate: true` marks anything that is only roughly placed.

The Draft EIS (DEIS) maps were lined up with OpenStreetMap's streets,
and the median difference between the two is 1.3 feet.
That shows how well the streets line up, not how exact the DEIS's design is.

Files with OpenStreetMap data are under the
[Open Database License (ODbL)](https://opendatacommons.org/licenses/odbl/),
with the credit "© OpenStreetMap contributors".
These are `bridges.geojson`, `temporal-separation.geojson`, `labels.geojson`,
and all the files whose names start with `osm-`.
The MTA, NYC, and NYCEDC state no license with the other data, so its terms are unknown.
This repository's MIT license is for the code.

**Traced or placed from the DEIS maps and figures**

- [`ibx-stations.geojson`](https://kkysen.github.io/ibx-deis/data/ibx-stations.geojson): proposed stations
- [`ibx-tracks.geojson`](https://kkysen.github.io/ibx-deis/data/ibx-tracks.geojson): IBX and freight tracks
- [`ibx-platforms.geojson`](https://kkysen.github.io/ibx-deis/data/ibx-platforms.geojson): proposed platforms
- [`ibx-facilities.geojson`](https://kkysen.github.io/ibx-deis/data/ibx-facilities.geojson): train yard, ventilation buildings, and substations
- [`curves.geojson`](https://kkysen.github.io/ibx-deis/data/curves.geojson): curves with estimated radii
- [`speed-limit.geojson`](https://kkysen.github.io/ibx-deis/data/speed-limit.geojson): 50 mph stretches
- [`noise-impacts.geojson`](https://kkysen.github.io/ibx-deis/data/noise-impacts.geojson): noise and vibration impacts
- [`noise-walls.geojson`](https://kkysen.github.io/ibx-deis/data/noise-walls.geojson): proposed noise walls and decks
- [`staging.geojson`](https://kkysen.github.io/ibx-deis/data/staging.geojson): possible construction staging areas
- [`base-map.geojson`](https://kkysen.github.io/ibx-deis/data/base-map.geojson): background of the noise maps
- [`labels.geojson`](https://kkysen.github.io/ibx-deis/data/labels.geojson): printed street and station names

**From DEIS tables and drawings, matched to other sources**

- [`temporal-separation.geojson`](https://kkysen.github.io/ibx-deis/data/temporal-separation.geojson): Temporal Separation Alternative stretch
- [`tunnels.geojson`](https://kkysen.github.io/ibx-deis/data/tunnels.geojson): two tunnels, also using the 2022 study
- [`property.geojson`](https://kkysen.github.io/ibx-deis/data/property.geojson): affected tax lots
- [`bridges.geojson`](https://kkysen.github.io/ibx-deis/data/bridges.geojson): bridges and their planned work
- [`bridge-outlines.geojson`](https://kkysen.github.io/ibx-deis/data/bridge-outlines.geojson): outlines of those bridges
- [`forecasts.json`](https://kkysen.github.io/ibx-deis/data/forecasts.json): ridership forecasts
- [`forecasts.csv`](https://kkysen.github.io/ibx-deis/data/forecasts.csv): the same forecasts, one number per row

**From the MTA's 2022 study**

- [`study-2022.geojson`](https://kkysen.github.io/ibx-deis/data/study-2022.geojson): earlier plans for tracks and platforms, with some curve radii

**From the MTA app's map**

- [`app-station-outlines.geojson`](https://kkysen.github.io/ibx-deis/data/app-station-outlines.geojson): subway station outlines
- [`app-platforms.geojson`](https://kkysen.github.io/ibx-deis/data/app-platforms.geojson): subway platforms
- [`app-tracks.geojson`](https://kkysen.github.io/ibx-deis/data/app-tracks.geojson): subway tracks near stations
- [`app-entrances.geojson`](https://kkysen.github.io/ibx-deis/data/app-entrances.geojson): subway entrances

**From the MTA's station, entrance, and bus data**

- [`subway-stations.geojson`](https://kkysen.github.io/ibx-deis/data/subway-stations.geojson): existing subway stations
- [`subway-entrances.geojson`](https://kkysen.github.io/ibx-deis/data/subway-entrances.geojson): entrances and elevators
- [`bus-routes.geojson`](https://kkysen.github.io/ibx-deis/data/bus-routes.geojson): bus routes with forecasts
- [`bus-stops.geojson`](https://kkysen.github.io/ibx-deis/data/bus-stops.geojson): bus stops near the IBX

**From NYC, NYCEDC, and the Census Bureau**

- [`nyc-bridges.geojson`](https://kkysen.github.io/ibx-deis/data/nyc-bridges.geojson): bridge outlines along the IBX
- [`industrial-zones.geojson`](https://kkysen.github.io/ibx-deis/data/industrial-zones.geojson): Industrial Business Zones, for reference only
- [`shore.geojson`](https://kkysen.github.io/ibx-deis/data/shore.geojson): land near the IBX
- [`land.geojson`](https://kkysen.github.io/ibx-deis/data/land.geojson): land around New York Harbor
- [`water.geojson`](https://kkysen.github.io/ibx-deis/data/water.geojson): water on the map

**From OpenStreetMap**

- [`osm-rail.geojson`](https://kkysen.github.io/ibx-deis/data/osm-rail.geojson): LIRR and subway rail
- [`osm-streets.geojson`](https://kkysen.github.io/ibx-deis/data/osm-streets.geojson): streets around the maps
- [`osm-buildings.geojson`](https://kkysen.github.io/ibx-deis/data/osm-buildings.geojson): buildings on the DEIS maps
- [`osm-freight.geojson`](https://kkysen.github.io/ibx-deis/data/osm-freight.geojson): freight customers and sidings
- [`osm-places.geojson`](https://kkysen.github.io/ibx-deis/data/osm-places.geojson): ferry landings, hospitals, and other places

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
- `out/ibx-map.png`, the map as an image (28,736 × 30,000 pixels).
- `site/dist/`, the website.

The first build downloads about 700 MB, mostly OpenStreetMap's New York extract and the MTA's PDFs.
Every download is pinned by checksum, except the tax lots, which come from the city's live service.
PDFs and generated files are not kept in git, because the build downloads or makes them.

The result of each step is cached in `.cache/steps/`,
keyed by the step's inputs, code, settings, and package versions.
This means that a later build runs only the steps that something has changed for.
Adding `--prune` to the build command deletes the cached results that the build didn't use,
along with any bigger than 200 MB.

The build runs steps at the same time when they fit in memory.
By default, it plans to use about 1,000 MB.
You can change that with `--memory`, which takes a value in MB,
for example `uv run python -m ibx_deis --memory 4000`.
With more memory, more steps can run at once,
so the build finishes sooner.
A step that needs more than the limit runs by itself.

The OpenStreetMap extract covers all of New York State.
The build reads that file directly, one small block at a time,
and keeps only what is near the line.
This means it needs no OpenStreetMap tools or libraries,
and it uses little memory.

Python (`ibx_deis/`) turns the documents into map data.
TypeScript (`map/`) draws the map from that data, both for the SVG file and on the website (`site/`).
The `data/` folder has the small tables that were entered or checked by hand,
with where each value came from.
`data/documents.json` lists the MTA documents that the website links to, with when each was archived.
Given a new list of snapshots, `bun site/archived.ts archives.json` updates those dates.

To set up the checks as git hooks, run `pre-commit install`.
To run every check, run `pre-commit run --all-files`.

Running `uv run python -m ibx_deis.quotes` checks that every quote in `FINDINGS.md`
appears on the page of the MTA document it links to.
The first run downloads those 22 documents into `.cache/documents/`.

/** Every word on the page that isn't in the map data or the map's own legends. */

import type { GroupId, SwitchId } from "../map/layers.ts";
import type { Load, Peak, Way } from "../map/mapdata.ts";

export const TITLE = "IBX DEIS Map";
export const AUTHOR = { before: "by ", name: "Khyber Sen", group: "ETA" };
export const DESCRIPTION = "A combined map visualizing the IBX DEIS.";
/** For the picture that shows beside a link to the page. */
export const PREVIEW =
  "Map of the proposed Interborough Express as a thick pink line with station names, from Brooklyn Army Terminal to Roosevelt Avenue";

export const LOAD_FAILED = "The map didn't load. Check your connection and reload the page.";
export const NEW_VERSION = "New version available.";
export const RELOAD = "Reload";
export const NO_SCRIPT = "This map needs JavaScript. You can open the full map as an SVG instead.";

export const MAP_LABEL = "Map";
export const MAP_KEYS =
  "Use the arrow keys to move the map, plus and minus to zoom, and zero to see the whole line. Press Enter to describe what's in the middle.";
export const NOTHING_HERE = "Nothing is labeled here.";

export const CLOSE_PANEL = "Close";
export const SECTIONS = "Panel sections";
export const STATIONS = "Stations";
export const SHOW_PANEL = "Show panel";
export const HIDE_PANEL = "Hide panel";
export const EXPAND_PANEL = "Expand panel";
export const MINIMIZE_PANEL = "Minimize panel";
export const HIDE_TITLE = "Hide title card";
export const SHOW_TITLE = "Show title card";
export const ZOOM_IN = "Zoom in";
export const ZOOM_OUT = "Zoom out";
export const WHOLE_LINE = "Show the whole line";

export const STATION = "Station";
export const CHOOSE_STATION = "Choose a station";
export const PREVIOUS_STATION = "Previous station";
export const NEXT_STATION = "Next station";
export const OPTIONAL_STATION = (name: string): string => `${name} (optional)`;
export const ONLY_STATION = "Show only the DEIS map around this station";

export const FEET = (feet: number): string => `${feet.toLocaleString("en-US")} ft`;
export const MILES = (miles: number): string => `${miles} mi`;

export const LAYERS = "Layers";
export const ALL = "All";
export const NONE = "None";
export const RESET = "Reset";
export const SIMPLE = "Simplify the line when zoomed far out";

export const GROUPS: Record<GroupId, string> = {
  line: "The IBX line",
  noise: "Noise and vibration, before any noise reduction measures",
  abatement: "Noise walls and decks",
  property: "Property the IBX would need",
  construction: "Bridges and construction",
  tunnels: "Tunnels",
  existing: "Existing subway and LIRR",
  places: "Places near the line",
  industry: "Industry and freight",
  base: "Streets and surroundings",
};

export const ABATEMENT_OPTION = "Noise abatement option";

export const SWITCHES: Record<SwitchId, string> = {
  streets: "Streets",
  parks: "Parks and open space",
  yard: "Operations facility and storage yard",
  buildings: "Buildings",
  platforms: "IBX platforms",
  "property-full": "Full acquisition",
  "property-partial": "Partial fee acquisition",
  "property-easement": "Sublease, lease, or permanent easement",
  "property-air": "Air rights",
  "eny-tunnel": "East New York Tunnel",
  "existing-boxes": "Station outlines",
  "existing-platforms": "Platforms",
  "existing-subway": "Subway tracks and station names",
  "existing-lirr": "LIRR tracks and station names",
  "bus-routes": "Bus routes with ridership forecasts",
  "vibration-impacts": "Groundborne noise and vibration impact",
  "noise-impacts": "Groundborne noise impact",
  "study-area": "Study area",
  "freight-tracks": "Freight tracks",
  "ibx-tracks": "IBX tracks",
  ventilation: "Ventilation buildings",
  substations: "Power substations",
  "no-impact": "No impact",
  moderate: "Moderate impact",
  severe: "Severe impact",
  indoor: "Indoor impact",
  "ibx-stations": "IBX stations",
  labels: "Street and station names",
  "existing-entrances": "Subway entrances",
  "existing-elevators": "Subway elevators",
  "tunnel-works": "Proposed tunnel walls (2023 drawing)",
  "tunnel-buildings": "Building or abutment work (2023 drawing)",
  "tunnel-tracks": "IBX tracks (2023 drawing)",
  "study-tracks": "IBX tracks from the 2022 study (approximate)",
  "eny-tracks": "Tracks in the East New York Tunnel (approximate)",
  "estimated-platforms": "Atlantic Av and Myrtle Av platforms (approximate)",
  pel: "2022 study's tracks and platforms",
  "speed-limit": "50 mph speed limit",
  "option-1": "Option 1",
  "option-2": "Option 2",
  "option-1-deck": "Deck structure",
  "option-1-reflective": "Reflective wall",
  "option-1-absorptive": "Absorptive wall",
  "option-1-cantilever": "Cantilever wall",
  "option-1-names": "Wall and deck names",
  "temporal-separation": "Temporal Separation Alternative",
  "curve-radii": "Estimated curve radii",
  staging: "Possible staging areas (approximate)",
  "bridges-new": "New bridge",
  "bridges-replace": "Bridge to be replaced",
  "bridges-parallel": "Partial demolition or new parallel bridge",
  "bridges-modify": "Bridge to be modified",
  "industrial-zones": "Industrial Business Zones (IBZs)",
  "freight-customers": "Freight customers and sidings, 2020",
  "places-ferry": "Ferry landings",
  "places-hospital": "Hospitals",
  "places-college": "Colleges and universities",
  "places-library": "Libraries",
  "places-museum": "Museums",
  "places-shopping": "Malls and shopping centers",
};

export const SAVE = "Save";
export const SAVE_VIEW = "Save what you see now, with the layers you've turned on.";
export const SAVE_SVG = "Save SVG";
export const SAVE_PNG = "Save PNG";
export const PNG_SIZE = "PNG size";
export const PIXELS = (width: number, height: number): string =>
  `${width.toLocaleString("en-US")} × ${height.toLocaleString("en-US")} pixels`;
export const SAVING = "Saving…";
export const SAVED = (file: string): string => `Saved ${file}`;
export const SAVED_SMALLER = (file: string, width: number, height: number): string =>
  `Saved ${file} at ${PIXELS(width, height)}, the largest size this browser can make.`;
export const SAVE_FAILED = "The image couldn't be made. Try a smaller size.";
export const FULL_MAP = "Or download the whole map:";
export const FULL_SVG = "Full map (SVG)";
export const FULL_PNG = "Full map (PNG)";

export const ABOUT = "About";
/** What the map is, with the names that are links to the MTA's pages. */
export const SUMMARY = {
  before: "A combined map visualizing the ",
  ibx: "IBX",
  between: " ",
  deis: "DEIS",
  after: ".",
};
export const UNOFFICIAL = "This map is unofficial. The MTA did not make or endorse it.";
export const SOURCES = "Sources";
/** Before the links to what a layer or number comes from. */
export const SOURCE = (count: number): string => (count === 1 ? "Source: " : "Sources: ");
export const CITED = (name: string, page?: number): string =>
  page === undefined ? name : `${name}, PDF page ${page}`;
/** Between two links in a list, before the one at `i`. */
export const BETWEEN = (i: number, count: number): string =>
  i === 0 ? "" : count === 2 ? " and " : i === count - 1 ? ", and " : ", ";
/** Around the date that links to an archived copy. */
export const ARCHIVED = { before: "(archived ", after: ")" };
export const ARCHIVED_COPY = (title: string, date: string): string =>
  `Archived copy of ${title}, saved by the Wayback Machine on ${date}`;
/** One line, with a link to each of the two documents. */
export const SOURCE_MTA = {
  before: "MTA: ",
  deis: "IBX Draft Environmental Impact Statement (DEIS)",
  between: " and ",
  pel: "Planning and Environmental Linkages (PEL) study",
};
export const SOURCE_OSM = "© OpenStreetMap contributors";
export const SOURCE_PLUTO = "NYC: MapPLUTO tax lot data";
export const SOURCE_BRIDGES = "NYC: Planimetric Database, transportation structures";
export const SOURCE_EDC = "NYC Economic Development Corporation: Industrial Business Zones";
export const CODE = "Code on GitHub";
export const DATA = "About the data and how to use it";

export const EXPORT_CREDIT =
  "Unofficial. Data: MTA IBX DEIS and PEL study, © OpenStreetMap contributors, NYC MapPLUTO, NYCEDC";

export const IBX_STATION = (name: string): string => `${name} (IBX)`;
export const TRANSFERS = "IBX and subway transfers";
export const TRANSFERS_NOTE =
  "These are people changing between the IBX and each subway direction in the busiest hour, if the IBX is built.";
export const CROWDING = "Crowding in the station";
export const THIS_ENTRANCE = "Crowding at this entrance";
export const CROWDING_NOTE =
  "Each bar compares the busiest 15 minutes with what that stair, escalator, or row of turnstiles is designed to handle, today, without the IBX, and with it. Past the 100% line, it's over that design limit. Letters are grades from the MTA's Draft Environmental Impact Statement, from A (free-flowing) to F (most crowded).";
export const CROWDING_CODES =
  "Codes such as S1/M1 or P2/P4 are the MTA's own names for each stair. The DEIS doesn't say where in the station each one is.";
export const LIKELY_ENTRANCE =
  "The DEIS doesn't say where its stairs are, so we matched this entrance to this stair ourselves. The match is likely but not certain.";
export const TRAINS = "Riders on subway lines";
export const TRAINS_NOTE =
  "This is the most riders aboard each line in one direction at any point during the busiest hour. That point may be far from this station.";
export const BUSES = "Riders on nearby buses";
export const BUSES_NOTE =
  "This is the most riders aboard each bus route in one direction in the busiest hour, maybe far from here. It covers routes the DEIS studied that stop within a quarter mile of the IBX station.";
export const STREET_BUSES = "Riders on buses on this street";
export const STREET_BUSES_NOTE =
  "The DEIS's forecasts of the most riders on board each route's buses at once during the busiest hour, in each direction, without the IBX and with it.";
export const Q35_NOTE =
  "The DEIS's 2050 numbers for the Q35 bus appear to have eastbound and westbound swapped. We show them as printed.";
export const NO_FORECASTS = "The DEIS has no forecast of subway transfers at this station.";
export const CLICK_HINT =
  "Choose a station, subway entrance, or bus route near the IBX to see the DEIS's ridership numbers for it.";
export const CLICK_FOR_RIDERSHIP = "Click to see ridership";
export const SEE_RIDERSHIP = "See ridership";
export const RIDERSHIP_FAILED =
  "The forecasts didn't load. Please check your connection and try again.";
export const WEEKDAY = (riders: number): string =>
  `Average weekday riders in 2024: ${riders.toLocaleString("en-US")}`;
export const LIRR_TOTAL = (riders: number): string =>
  `2024 annual ridership: ${riders.toLocaleString("en-US")}`;
export const LIRR_TOTAL_NOTE =
  "The DEIS doesn't say what period this number covers, but its size suggests that it is a total for the whole year. That means it can't be compared directly with the average weekday numbers shown for subway stations.";
export const LIRR_NO_FORECAST =
  'The DEIS doesn\'t forecast ridership for this station, with or without the IBX. It says LIRR stations "were not projected to exceed 200 passengers during the peak hour and were not analyzed".';
export const PAGES = (count: number): string =>
  `Source: DEIS Appendix 5D, PDF page${count === 1 ? "" : "s"} `;
export const TODAY = "Today";
export const WITHOUT = "Without IBX";
export const WITH = "With IBX";
export const YEAR = "Forecast year";
export const PEAK = "Rush hour";
export const PEAKS: Record<Peak, string> = { am: "Morning", pm: "Evening" };
export const WHEN = (year: string, peak: Peak): string => `${year} ${PEAKS[peak].toLowerCase()}`;
export const SHOW_NUMBERS = "Show numbers";
export const FULL = "100%"; // all that a stair or row of turnstiles is designed for
export const IN_AND_OUT = (ins: string, outs: string): string => `${ins} in, ${outs} out`;
export const DIRECTIONS: Record<Load["direction"], string> = {
  N: "Northbound",
  S: "Southbound",
  E: "Eastbound",
  W: "Westbound",
};
/** A stair or row of turnstiles, by the MTA's code for it, unless the DEIS describes it instead. */
export const WAY = (kind: Way["kind"], code: string): string =>
  code.includes(" ") ? code : `${WAYS[kind]} ${code}`;
const WAYS: Record<Way["kind"], string> = {
  stairs: "Stairs",
  escalator: "Escalator",
  turnstiles: "Turnstiles",
};
/** Where a stair goes, with the DEIS's abbreviations written out. */
export const LEADS = (leads: string): string => {
  const whole = leads
    .replace(/\bNB\b/, "northbound")
    .replace(/\bSB\b/, "southbound")
    .replace("-Man", " (Manhattan)")
    .replace("-Jam", " (Jamaica)");
  return whole.charAt(0).toUpperCase() + whole.slice(1);
};

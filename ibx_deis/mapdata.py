"""The map as data: what the Python half of the build makes, and the TypeScript half draws.

Everything is in map pixels, with y pointing down.
Nothing here says how a thing looks: colors, line widths, symbols, and the legend are all in `map/`.
`python -m ibx_deis.schema` writes these types as TypeScript.
"""

from typing import Literal, NotRequired, TypedDict

type Point = tuple[float, float]

# Layers drawn as shapes, in no particular order.
type ShapeLayer = Literal[
    # What's around the DEIS maps.
    "land", "other-streets", "water",
    # The DEIS maps' own base map.
    "ground", "streets", "parks", "yard", "buildings", "platforms", "platforms-estimated",
    # The DEIS maps' own symbols. An `-under` layer is where something else covers the tracks.
    "park-dots", "vibration-impacts", "noise-impacts", "study-area",
    "freight-tracks", "freight-tracks-under", "ibx-tracks", "ibx-tracks-under",
    "platform-dots", "ventilation",
    "substations", "no-impact", "moderate", "severe", "indoor",
    # From the DEIS's tables and drawings.
    "property-full", "property-partial", "property-easement", "property-air",
    "tunnel-works", "tunnel-buildings", "tunnel-tracks", "study-tracks", "study-freight",
    "pel-tracks", "pel-platforms", "pel-curve-radii",
    "eny-tunnel", "eny-tunnel-walls", "eny-tracks", "eny-freight", "eny-platform",
    "speed-limit", "curve-radii",
    "option-1-deck", "option-1-reflective", "option-1-absorptive", "option-1-cantilever",
    "option-2-deck", "option-2-reflective", "option-2-absorptive", "option-2-cantilever",
    # The bridges in the DEIS's table that are there today.
    "bridges-replace", "bridges-parallel", "bridges-modify",
    # What is there today.
    "existing-boxes", "existing-platforms",
    "existing-subway", "existing-subway-under", "existing-lirr", "existing-lirr-under",
    "industrial-zones", "freight-sidings", "bus-routes",
]  # fmt: skip

# Layers drawn as a symbol or a word at a point.
type MarkLayer = Literal[
    "moderate", "severe", "staging",
    "bridges-new", "bridges-replace", "bridges-parallel", "bridges-modify",
    "option-1-names", "option-2-names", "speed-limit",
    "existing-entrances", "existing-elevators",
    "freight-customers",
    "places-ferry", "places-hospital", "places-college",
    "places-library", "places-museum", "places-shopping",
]  # fmt: skip


type PlaceKind = Literal["ferry", "hospital", "college", "library", "museum", "shopping"]


class Shape(TypedDict):
    """A shape or line, as SVG path data. Holes count as holes (`fill-rule="evenodd"`)."""

    d: str
    title: NotRequired[str]  # hover text, if it has its own rather than its layer's
    approximate: NotRequired[bool]
    routes: NotRequired[list[str]]  # the trains that use a track, or the LIRR line that it's of


class Mark(TypedDict):
    at: Point
    title: NotRequired[str]
    label: NotRequired[str]  # words or a number to draw
    routes: NotRequired[list[str]]  # the subway lines that an entrance is for
    radius: NotRequired[float]
    approximate: NotRequired[bool]


class Label(TypedDict):
    """A name printed on the DEIS maps, placed to fit the lettering it replaces."""

    text: str
    at: Point  # the left end of its baseline
    angle: float  # degrees clockwise
    size: float
    length: float
    bold: bool  # the DEIS prints station names in bold


class Station(TypedDict):
    """A proposed IBX station."""

    name: str
    at: Point
    optional: bool


class Stop(TypedDict):
    """An existing station."""

    name: str
    at: Point
    system: Literal["subway", "lirr"]
    routes: list[str]


class Curve(TypedDict):
    lines: list[str]  # path data of each track
    middle: Point
    text: str
    offset: Point  # from the middle of the curve to the middle of its label
    size: float


class Stretch(TypedDict):
    """The part of the line that a proposal covers."""

    line: list[Point]
    starts: str  # the streets at its ends
    ends: str


type Year = Literal["2035", "2050"]
type Peak = Literal["am", "pm"]


class Load(TypedDict):
    """The most people on a bus or subway line at once, in one direction, over a peak hour."""

    route: str  # as on its sign, such as `B44+`
    direction: Literal["N", "S", "E", "W"]
    riders: dict[Year, dict[Peak, tuple[int, int]]]  # without the IBX, and with it
    pages: dict[Year, int]  # of the PDF that has the numbers


class Transfers(TypedDict):
    """People changing between the IBX and one subway line's station in a peak hour."""

    station: str  # as the DEIS writes it
    routes: list[str]
    direction: Literal["N", "S"]
    riders: dict[Year, dict[Peak, int]]
    pages: dict[Year, int]


class Use(TypedDict):
    """How busy a stair or a row of turnstiles is in the busiest 15 minutes of a peak hour."""

    ins: int
    outs: int
    ratio: float  # of the people who use it to the most that it's meant for
    grade: str  # its level of service, from A to F


class Way(TypedDict):
    """A stair, an escalator, or a row of turnstiles, by the MTA's code for it."""

    code: str
    leads: NotRequired[str]  # the platform it goes to, as the DEIS writes it
    kind: Literal["stairs", "escalator", "turnstiles"]
    today: NotRequired[dict[Peak, Use]]  # unless it isn't built yet
    without: dict[Year, dict[Peak, Use]]
    built: dict[Year, dict[Peak, Use]]  # with the IBX
    pages: dict[Year, int]


class Doorway(TypedDict):
    """An entrance whose stair is one that the DEIS counted."""

    at: Point
    code: str
    certain: bool  # whether it could be no other


class Studied(TypedDict):
    """An existing subway station that the DEIS has forecasts for."""

    name: str
    names: list[str]  # how the hover text of what's in it starts
    at: list[Point]
    routes: list[str]
    ibx: str  # the IBX station beside it
    weekday: int  # riders on an average weekday in 2024
    transfers: list[Transfers]
    ways: list[Way]
    doorways: list[Doorway]


class LirrRiders(TypedDict):
    """An LIRR station that the DEIS has ridership for, though no forecasts."""

    name: str
    riders: int  # in 2024, over a period that the DEIS doesn't say


class Forecasts(TypedDict):
    """What the DEIS expects of buses and the subway, without the IBX and with it."""

    stations: list[Studied]
    lirr: list[LirrRiders]
    subway: list[Load]
    buses: list[Load]
    near: dict[str, list[str]]  # the bus routes that stop near each IBX station


class MapData(TypedDict):
    width: int
    height: int
    feet_per_pixel: float
    shapes: dict[ShapeLayer, list[Shape]]
    marks: dict[MarkLayer, list[Mark]]
    labels: list[Label]
    stations: list[Station]
    sheets: list[tuple[float, float, float, float]]  # each App. 11C map: left, top, right, bottom
    stops: list[Stop]
    curves: list[Curve]  # with radii measured from the DEIS's maps
    study_curves: list[Curve]  # with radii stated by the 2022 study
    temporal_separation: Stretch
    corridor: list[Point]  # points along the freight line, for names to keep off
    forecasts: Forecasts

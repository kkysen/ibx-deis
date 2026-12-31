"""The map as data: what the Python half of the build makes, and the TypeScript half draws.

Everything is in map pixels, with y pointing down.
Nothing here says how a thing looks: colors, line widths, symbols, and the legend are all in `map/`.
`python -m ibx_deis.schema` writes these types as TypeScript.
"""

from typing import Literal, NotRequired, TypedDict

type Point = tuple[float, float]

# Layers drawn as shapes, in no particular order.
type ShapeLayer = Literal[
    # The DEIS maps' own base map.
    "ground", "streets", "parks", "yard", "buildings", "platforms", "platforms-estimated",
    # The DEIS maps' own symbols. An `-under` layer is where something else covers the tracks.
    "park-dots", "vibration-impacts", "noise-impacts", "study-area", "other-lines",
    "freight-tracks", "freight-tracks-under", "ibx-tracks", "ibx-tracks-under",
    "platform-dots", "ventilation",
    "substations", "no-impact", "moderate", "severe", "indoor",
    # From the DEIS's tables and drawings.
    "property-full", "property-partial", "property-easement", "property-air",
    "tunnel-works", "tunnel-buildings", "tunnel-tracks", "study-tracks", "study-freight",
    "eny-tunnel", "eny-tunnel-walls", "eny-tracks", "eny-freight", "eny-platform",
    "speed-limit", "curve-radii",
    "option-1-deck", "option-1-reflective", "option-1-absorptive", "option-1-cantilever",
    "option-2-deck", "option-2-reflective", "option-2-absorptive", "option-2-cantilever",
    # What is there today.
    "existing-boxes", "existing-platforms",
    "existing-subway", "existing-subway-under", "existing-lirr", "existing-lirr-under",
    "industrial-zones",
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


class Mark(TypedDict):
    at: Point
    title: NotRequired[str]
    label: NotRequired[str]  # words or a number to draw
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
    lines: list[str]  # path data of each measured track
    middle: Point
    text: str
    offset: Point  # from the middle of the curve to the middle of its label
    size: float


class Stretch(TypedDict):
    """The part of the line that a proposal covers."""

    line: list[Point]
    starts: str  # the streets at its ends
    ends: str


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
    curves: list[Curve]
    temporal_separation: Stretch
    corridor: list[Point]  # points along the freight line, for names to keep off

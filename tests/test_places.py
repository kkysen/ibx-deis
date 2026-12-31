"""Points of interest, industrial zones, and freight customers go where they should."""

from pathlib import Path

import numpy as np
import pytest

from ibx_deis.existing import buses, freight, places, zones
from ibx_deis.files import load_toml
from ibx_deis.geometry import Affine, rings
from ibx_deis.sources import bus_routes
from ibx_deis.sources.osm import Way, WayKind
from ibx_deis.sources.places import kind_of

DATA = Path(__file__).parent.parent / "data"
SAME = Affine(np.array([[1.0, 0, 0], [0, 1, 0]]))
LINE = np.array([[float(x), 5000.0] for x in range(0, 20000, 25)])
PAGE = (20000, 12000)


@pytest.mark.parametrize(
    ("tags", "kind"),
    [
        ({"amenity": "hospital", "name": "Elmhurst Hospital"}, "hospital"),
        ({"amenity": "hospital"}, None),
        ({"shop": "mall", "name": "Rentar Plaza"}, "shopping"),
        ({"amenity": "marketplace", "name": "New York Process Service"}, None),
        # It carries rail cars.
        ({"amenity": "ferry_terminal", "name": "65th Street Transfer Bridge"}, None),
    ],
)
def test_kinds(tags: dict[str, str], kind: str | None) -> None:
    assert kind_of(tags) == kind


def test_only_places_near_the_line_and_on_the_page() -> None:
    marks = places.near(
        [
            {"kind": "library", "name": "Near", "xy": (9000, 6000)},
            {"kind": "library", "name": "Far", "xy": (9000, 11000)},
            {"kind": "hospital", "name": "Off the page", "xy": (9000, -100)},
        ],
        LINE,
        SAME,
        PAGE,
    )
    assert marks["places-library"] == [{"at": (9000, 6000), "title": "Near"}]
    assert marks["places-hospital"] == []


def test_zones_keep_their_holes_and_stop_at_the_page() -> None:
    def square(left: float, top: float, side: float) -> list[tuple[float, float]]:
        right, bottom = left + side, top + side
        return [(left, top), (right, top), (right, bottom), (left, bottom), (left, top)]

    shapes = zones.near(
        [
            {"name": "Here", "rings": [square(-1000, 5000, 3000), square(500, 6000, 400)]},
            {"name": "Far", "rings": [square(5000, 11000, 500)]},
        ],
        LINE,
        SAME,
        PAGE,
    )
    [shape] = shapes
    assert shape.get("title", "").startswith("Here Industrial Business Zone")
    outer, hole = rings(shape["d"])
    assert outer[:, 0].min() == 0 and outer[:, 0].max() == 2000
    assert np.ptp(hole[:, 0]) == 400


def way(kind: WayKind, name: str, *xy: tuple[float, float]) -> Way:
    return {"kind": kind, "id": 0, "tags": {"name": name}, "xy": list(xy)}


def test_customers_are_measured_along_the_line() -> None:
    ways = [
        way("track", "Bay Ridge Branch", (0, 0), (4000, 4000)),
        way("street", "First Street", (1000, 0), (1000, 2000)),
        way("street", "Second Street", (3000, 2000), (3000, 4000)),
    ]
    customers: list[freight.Customer] = [
        {
            "number": 1,
            "name": "",
            "about": "",
            "streets": ["First Street"],
            "along": 500,
            "side": "left",
        },
        {
            "number": 2,
            "name": "",
            "about": "",
            "streets": ["First Street"],
            "along": -500,
            "side": "right",
        },
        {
            "number": 3,
            "name": "",
            "about": "",
            "streets": ["First Street", "Second Street"],
            "along": 0,
            "side": "on",
        },
    ]
    one, two, three = (at for _, at in freight.marks(customers, ways))
    on, aside = 500 / np.sqrt(2), freight.BESIDE / np.sqrt(2)
    assert np.allclose(one, (1000 + on - aside, 1000 + on + aside), atol=1)
    assert np.allclose(two, (1000 - on + aside, 1000 - on - aside), atol=1)
    assert np.allclose(three, (2000, 2000), atol=1)


def test_customers_are_all_there() -> None:
    customers = load_toml(DATA / "freight-customers.toml", freight.Customers)["customer"]
    assert [each["number"] for each in customers] == list(range(1, 11))
    without = [each["number"] for each in customers if "tracks" not in each]
    assert without == [3, 6, 7, 8]


def test_a_customers_track_has_to_be_mapped() -> None:
    track: Way = {"kind": "track", "id": 5, "tags": {}, "xy": [(0, 0), (9, 0)]}
    [found] = freight.tracks_of([track], [5])
    assert found.tolist() == [[0, 0], [9, 0]]
    with pytest.raises(ValueError, match="6"):
        freight.tracks_of([track], [5, 6])


def test_routes_on_one_street_are_one_line() -> None:
    def going(route: str, *spots: tuple[float, float]) -> bus_routes.Pattern:
        lines: bus_routes.Lines = {"type": "MultiLineString", "coordinates": [list(spots)]}
        return {"route_id": route, "geometry": lines}

    a, b, c, d = (-74.0, 40.6), (-73.99, 40.6), (-73.98, 40.6), (-73.98, 40.61)
    found = bus_routes.stretches([going("B6", a, b, c), going("B11", c, b), going("B11", c, d)])
    assert [(each["routes"], len(each["lines"])) for each in found] == [
        (["B11"], 1),
        (["B11", "B6"], 1),
        (["B6"], 1),
    ]


def test_routes_are_named_once_where_they_are_closest() -> None:
    assert buses.title(["B6"]) == "B6 bus"
    assert buses.title(["B11", "B6"]) == "B6 and B11 buses"
    assert buses.title(["Q53+", "B44+", "B44"]) == "B44, B44+, and Q53+ buses"
    far, near = np.array([(0.0, 0), (1000, 0)]), np.array([(1000.0, 0), (1000, 4000)])
    line = np.array([(500.0, 5000), (1500, 5000)])
    [mark] = buses.names([(["B6", "B11"], [far]), (["B6", "B11"], [near])], line)
    assert mark == {"at": (1000, 4000), "label": "B6, B11", "title": "B6 and B11 buses"}

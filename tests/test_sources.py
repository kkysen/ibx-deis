"""Downloads are checked against their pins, and OpenStreetMap's tags are read correctly."""

import hashlib
import json
from pathlib import Path

import pytest

from ibx_deis.sources import fetch
from ibx_deis.sources.osm import KINDS, WayKind, kind_of
from ibx_deis.sources.pbf import fields, running_totals, runs_in, ways_of
from ibx_deis.sources.steps import sources
from ibx_deis.sources.text import tidy

DATA = Path(__file__).parent.parent / "data"


def fetched(folder: Path, urls: list[str], sha256: str) -> bytes:
    settings = folder / "settings.json"
    settings.write_text(json.dumps({"name": "file", "urls": urls, "sha256": sha256}))
    out = folder / "out"
    out.mkdir()
    fetch.run({"settings": settings}, out)
    return (out / "file").read_bytes()


def test_uses_the_next_link_when_a_file_has_changed(tmp_path: Path) -> None:
    changed = tmp_path / "changed"
    changed.write_text("new")
    pinned = tmp_path / "pinned"
    pinned.write_text("old")
    sha256 = hashlib.sha256(b"old").hexdigest()
    assert fetched(tmp_path, [changed.as_uri(), pinned.as_uri()], sha256) == b"old"


def test_refuses_a_file_that_is_not_the_pinned_one(tmp_path: Path) -> None:
    changed = tmp_path / "changed"
    changed.write_text("new")
    with pytest.raises(RuntimeError, match="a different file"):
        fetched(tmp_path, [changed.as_uri()], "0" * 64)
    assert list((tmp_path / "out").iterdir()) == []


def test_tidy_keeps_columns_apart() -> None:
    assert tidy("  Curve   \n\n A \t  600 ft\n") == " Curve\n A 600 ft"


@pytest.mark.parametrize(
    ("tags", "kind"),
    [
        ({"railway": "subway"}, "track"),
        ({"railway": "abandoned"}, None),
        ({"public_transport": "platform"}, "platform"),
        ({"public_transport": "platform", "bus": "yes"}, None),
        ({"railway": "platform_edge"}, "platform_edge"),
        ({"building": "train_station"}, "station"),
        ({"highway": "residential"}, "street"),
        ({"highway": "footway"}, None),
    ],
)
def test_kind_of(tags: dict[str, str], kind: WayKind | None) -> None:
    assert kind_of(tags) == kind
    # What isn't looked at has to be of no kind.
    looked_at = any(key.encode() in KINDS for key in tags) or "building" in tags
    assert kind is None or looked_at


def test_reads_numbers_stored_as_changes() -> None:
    # 1, 1 - 2, and 1 - 2 + 150, whose sign is in the lowest bit.
    assert running_totals(bytes([2, 3, 0xAC, 2])).tolist() == [1, -1, 149]


def test_reads_fields() -> None:
    # The first field is the number 150, and the second is two bytes.
    assert list(fields(b"\x08\x96\x01\x12\x02hi")) == [(1, 150, b""), (2, 0, b"hi")]


def test_reads_ways() -> None:
    # Way 5 has two tags and the nodes 150, 151, and 149; way 300 has no tags and the node 7.
    first = b"\x08\x05\x12\x02\x01\x02\x1a\x02\x03\x04\x42\x04\xac\x02\x02\x03"
    second = b"\x08\xac\x02\x42\x01\x0e"
    ways = ways_of(b"".join(bytes([0x1A, len(way)]) + way for way in (first, second)))
    assert ways.ids.tolist() == [5, 300]
    assert ways.first_nodes().tolist() == [150, 7]
    nodes = ways.nodes()
    assert nodes.numbers.tolist() == [150, 151, 149, 7]
    assert nodes.lengths.tolist() == [3, 1]
    keys = runs_in(ways.raw, ways.keys)
    assert keys.numbers.tolist() == [1, 2]
    assert keys.lengths.tolist() == [2, 0]


def test_every_source_is_pinned() -> None:
    assert sources(DATA).documents.keys() == {
        "114891",
        "229756",
        "229816",
        "229841",
        "229956",
        "229991",
        "230061",
    }

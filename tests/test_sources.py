"""Downloads are checked against their pins, and OpenStreetMap's tags are read correctly."""

import hashlib
import json
from pathlib import Path

import pytest

from ibx_deis.sources import fetch
from ibx_deis.sources.osm import TAGS, WayKind, kind_of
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
    # What osmium skips has to be of no kind.
    assert kind is None or any(tag in TAGS for tag in tags.items())


def test_osmium_keeps_only_tags_with_a_kind() -> None:
    assert all(kind_of({key: value}) for key, value in TAGS)


def test_every_source_is_pinned() -> None:
    assert sources(DATA).documents.keys() == {
        "114891",
        "229756",
        "229816",
        "229841",
        "229991",
        "230061",
    }

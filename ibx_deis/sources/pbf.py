"""Nodes, ways, and relations, straight from an OpenStreetMap extract.

The usual libraries hand over every node or way as an object of its own, or keep the places
of every node in the file, which takes a gigabyte for the state.
This reads a block of a few thousand at a time into arrays instead,
so what isn't wanted is dropped before it costs anything.
The format is at https://wiki.openstreetmap.org/wiki/PBF_Format: protocol buffers,
whose fields each start with a number that says which one it is and how it's stored.
"""

import zlib
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import BinaryIO, NamedTuple

import numpy as np
from numpy.typing import NDArray

type Whole = NDArray[np.int64]
type Octets = NDArray[np.uint8]
type Which = NDArray[np.bool_]

UNITS = 1e-9  # degrees
PADDING = bytes(16)  # so that reading a number at the end of a block stays inside it
WAY = 3 << 3 | 2  # the byte that starts a way in a group
RELATION = 4 << 3 | 2  # and a relation
ID, KEYS, VALUES, REFS = 1, 2, 3, 8  # the fields of a way


class Nodes(NamedTuple):
    ids: Whole
    lons: NDArray[np.float64]
    lats: NDArray[np.float64]


class Runs(NamedTuple):
    """Many short lists of numbers, one after another."""

    numbers: Whole
    lengths: Whole


class Spans(NamedTuple):
    """Where each of some pieces of a block starts and ends."""

    starts: Whole
    ends: Whole

    def where(self, which: Which) -> "Spans":
        return Spans(self.starts[which], self.ends[which])


class Ways(NamedTuple):
    """Some ways of a block, whose tags and nodes aren't read until they're asked for."""

    raw: Octets
    ids: Whole
    keys: Spans
    values: Spans
    refs: Spans

    def where(self, which: Which) -> "Ways":
        spans = (span.where(which) for span in (self.keys, self.values, self.refs))
        return Ways(self.raw, self.ids[which], *spans)

    def first_nodes(self) -> Whole:
        return signed(numbers_at(self.raw, self.refs.starts)[0])

    def nodes(self) -> Runs:
        changes, lengths = runs_in(self.raw, self.refs)
        totals = np.cumsum(signed(changes))
        # Each way's first number is its first node, not the change from the last way's.
        before = np.concatenate(([0], totals))[np.cumsum(lengths) - lengths]
        return Runs(totals - np.repeat(before, lengths), lengths)


class Block(NamedTuple):
    strings: list[bytes]
    size: float  # of the unit of its places, in degrees
    nodes: list[Mapping[int, bytes]]  # the fields of each group of them
    ways: list[bytes]


def varint(data: bytes, at: int) -> tuple[int, int]:
    """A number stored seven bits to a byte, and where the next thing starts."""
    value = shift = 0
    while True:
        byte = data[at]
        at += 1
        value |= (byte & 0x7F) << shift
        if byte < 0x80:
            return value, at
        shift += 7


def fields(data: bytes) -> Iterator[tuple[int, int, bytes]]:
    """Each field's number, and its value: a number, or else some bytes."""
    at = 0
    while at < len(data):
        key, at = varint(data, at)
        if key & 7 == 0:
            value, at = varint(data, at)
            yield key >> 3, value, b""
        elif key & 7 == 2:
            size, at = varint(data, at)
            yield key >> 3, 0, data[at : at + size]
            at += size
        else:
            raise ValueError(f"a field of kind {key & 7}")


def numbers_in(raw: Octets) -> tuple[Whole, Whole]:
    """Numbers that are stored one after another, and where each one's last byte is."""
    ends = np.flatnonzero(raw < 0x80)
    starts = np.concatenate(([0], ends[:-1] + 1))
    sizes = ends - starts + 1
    values = (raw[starts] & 0x7F).astype(np.int64) if len(ends) else np.zeros(0, np.int64)
    for i in range(1, int(sizes.max(initial=0))):
        longer = np.flatnonzero(sizes > i)
        part = (raw[starts[longer] + i] & 0x7F).astype(np.int64)
        values[longer] |= part << (7 * i)
    return values, ends


def numbers_at(raw: Octets, starts: Whole) -> tuple[Whole, Whole]:
    """The number that starts at each place, and where the next thing does."""
    byte = raw[starts]
    values = (byte & 0x7F).astype(np.int64)
    ends = starts + 1
    more = np.flatnonzero(byte >= 0x80)
    shift = 7
    while len(more):
        byte = raw[ends[more]]
        values[more] |= (byte & 0x7F).astype(np.int64) << shift
        ends[more] += 1
        more = more[byte >= 0x80]
        shift += 7
    return values, ends


def runs_in(raw: Octets, spans: Spans) -> Runs:
    """The numbers in each of some pieces of a block."""
    sizes = spans.ends - spans.starts
    last = np.cumsum(sizes)
    packed = raw[np.arange(sizes.sum()) + np.repeat(spans.starts - (last - sizes), sizes)]
    numbers, ends = numbers_in(packed)
    return Runs(numbers, np.diff(np.searchsorted(ends, last), prepend=0))


def signed(numbers: Whole) -> Whole:
    """Numbers whose lowest bit is their sign."""
    return (numbers >> 1) ^ -(numbers & 1)


def running_totals(data: bytes) -> Whole:
    """Numbers that are each stored as the change from the one before."""
    return np.cumsum(signed(numbers_in(np.frombuffer(data, np.uint8))[0]))


def unpacked(file: BinaryIO) -> Iterator[bytes]:
    """The data blocks of an extract."""
    while size := file.read(4):
        header = {
            key: (value, data) for key, value, data in fields(file.read(int.from_bytes(size)))
        }
        blob = file.read(header[3][0])
        if header[1][1] != b"OSMData":
            continue
        for key, _, data in fields(blob):
            if key == 3:
                yield zlib.decompress(data)
            elif key == 1:
                yield data


def blocks(extract: Path) -> Iterator[Block]:
    """The nodes and ways of an extract. It has all of its nodes before anything else."""
    with extract.open("rb") as file:
        for data in unpacked(file):
            strings: list[bytes] = []
            nodes: list[Mapping[int, bytes]] = []
            ways: list[bytes] = []
            size = 100
            for key, value, part in fields(data):
                if key == 1:
                    strings = [string for _, _, string in fields(part)]
                elif key == 2 and part[0] == WAY:
                    ways.append(part)
                elif key == 2 and part[0] == 2 << 3 | 2:
                    dense = next(inner for _, _, inner in fields(part))
                    nodes.append({k: d for k, _, d in fields(dense)})
                elif key == 17:
                    size = value
                elif key in (19, 20) and value:
                    raise ValueError("this extract's places start from somewhere else than zero")
            yield Block(strings, size * UNITS, nodes, ways)


def ways_of(group: bytes) -> Ways:
    """The ways in a group."""
    starts: list[int] = []
    ends: list[int] = []
    at = 0
    while at < len(group):
        if group[at] != WAY:
            raise ValueError("a group of ways with something else in it")
        size, at = varint(group, at + 1)
        starts.append(at)
        at += size
        ends.append(at)
    raw = np.frombuffer(group + PADDING, np.uint8)
    here, stop = np.array(starts, np.int64), np.array(ends, np.int64)
    ids = np.zeros(len(here), np.int64)
    found = {
        field: Spans(np.zeros(len(here), np.int64), np.zeros(len(here), np.int64))
        for field in (KEYS, VALUES, REFS)
    }
    # Every way at once: the next field of each, until none has any left.
    left = np.arange(len(here))
    while len(left):
        key = raw[here[left]]
        value, after = numbers_at(raw, here[left] + 1)
        ids[left[key == ID << 3]] = value[key == ID << 3]
        for field, span in found.items():
            its = key == field << 3 | 2
            span.starts[left[its]] = after[its]
            span.ends[left[its]] = after[its] + value[its]
        here[left] = np.where(key & 7 == 2, after + value, after)
        left = left[here[left] < stop[left]]
    return Ways(raw, ids, found[KEYS], found[VALUES], found[REFS])


class Relation(NamedTuple):
    tags: dict[str, str]
    ways: list[int]  # the ids of those in it


def relation_of(data: bytes, strings: list[bytes]) -> Relation:
    parts = {key: np.frombuffer(part, np.uint8) for key, _, part in fields(data) if part}
    lists = {key: numbers_in(part)[0] for key, part in parts.items() if key in (2, 3, 9, 10)}
    none = np.zeros(0, np.int64)
    pairs = zip(lists.get(2, none).tolist(), lists.get(3, none).tolist(), strict=True)
    ids, kinds = np.cumsum(signed(lists.get(9, none))), lists.get(10, none)
    return Relation(
        {strings[k].decode(): strings[v].decode() for k, v in pairs}, ids[kinds == 1].tolist()
    )


def relations(extract: Path, having: bytes) -> Iterator[Relation]:
    """The relations of an extract in the blocks that have a string, which are after all else."""
    with extract.open("rb") as file:
        for data in unpacked(file):
            groups = [part for key, _, part in fields(data) if key == 2 and part[0] == RELATION]
            if not groups:
                continue
            strings = next(
                [s for _, _, s in fields(part)] for key, _, part in fields(data) if key == 1
            )
            if having in strings:
                for group in groups:
                    yield from (relation_of(each, strings) for _, _, each in fields(group))

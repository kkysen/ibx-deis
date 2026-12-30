"""What a step's code depends on, down to single definitions."""

import sys
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from ibx_deis import code

A = """
from sample import b, d
from sample.c import used
import pytest

LIMIT = 3

def run():
    return b.helper() + used(LIMIT) + d.value + pytest.approx(1)

def other():
    return b.unrelated()
"""
B = """
SIZE = 1

def helper(size: int = 0) -> int:
    '''Help.'''
    return SIZE

def unrelated():
    return 2
"""
C = """
from sample.d import value as named
print("on import")

def used(number):
    return Later(number, named)

class Later:
    pass
"""

type Write = Callable[[str, str], None]


@pytest.fixture
def write(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Write]:
    package = tmp_path / "sample"
    package.mkdir()
    monkeypatch.syspath_prepend(tmp_path)

    def put(module: str, text: str) -> None:
        (package / f"{module}.py").write_text(text)

    for module, text in {"__init__": "", "a": A, "b": B, "c": C, "d": "value = 1\n"}.items():
        put(module, text)
    yield put
    sys.modules.pop("sample", None)


def found() -> dict[str, str]:
    for cached in (code.folder_of, code.source_of, code.read, code.code_of):
        cached.cache_clear()
    return code.code_of("sample.a", "run")


def test_follows_names_to_their_definitions(write: Write) -> None:
    assert set(found()) == {
        *("sample.a:run", "sample.a:LIMIT", "sample.b:helper", "sample.b:SIZE"),
        *("sample.c:", "sample.c:used", "sample.c:Later", "sample.d:value", "pytest"),
    }


@pytest.mark.parametrize(
    ("module", "old", "new", "changed"),
    [
        ("d", "1", "2", {"sample.d:value"}),
        ("b", "SIZE = 1", "SIZE = 5", {"sample.b:SIZE"}),
        ("c", '"on import"', '"again"', {"sample.c:"}),
        # What doesn't change what the code does.
        ("a", "b.unrelated()", "4", set[str]()),
        ("b", "'''Help.'''", "# Help.", set[str]()),
        ("b", "size: int = 0", "size: float = 0", set[str]()),
    ],
)
def test_changes(write: Write, module: str, old: str, new: str, changed: set[str]) -> None:
    before = found()
    source = {"a": A, "b": B, "c": C, "d": "value = 1\n"}[module]
    assert old in source
    write(module, source.replace(old, new))
    after = found()
    assert {name for name in before if before[name] != after.get(name)} == changed

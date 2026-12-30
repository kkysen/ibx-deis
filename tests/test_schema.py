from typing import Literal

import pytest

from ibx_deis import schema
from ibx_deis.mapdata import Point


def test_committed_types_are_current() -> None:
    assert schema.OUT.read_text(encoding="utf-8") == schema.generate(), (
        "run `python -m ibx_deis.schema`"
    )


@pytest.mark.parametrize(
    ("hint", "expected"),
    [
        (Point, "Point"),
        (tuple[float, int], "[number, number]"),
        (list[Literal["a", "b"]], '("a" | "b")[]'),
        (dict[str, list[bool]], "Partial<Record<string, boolean[]>>"),
    ],
)
def test_typescript(hint: object, expected: str) -> None:
    assert schema.typescript(hint) == expected


def test_unknown_types_are_refused() -> None:
    with pytest.raises(TypeError):
        schema.typescript(set[str])

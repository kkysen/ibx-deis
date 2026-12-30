"""Read data files as the types they should hold, and refuse any that don't."""

import tomllib
from pathlib import Path

from pydantic import TypeAdapter


def load_toml[T](path: Path, kind: type[T]) -> T:
    return TypeAdapter(kind).validate_python(tomllib.loads(path.read_text()))


def load_json[T](path: Path, kind: type[T]) -> T:
    return TypeAdapter(kind).validate_json(path.read_bytes())

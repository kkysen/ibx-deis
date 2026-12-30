"""Write the types in `mapdata.py` as TypeScript: `python -m ibx_deis.schema`."""

from pathlib import Path
from types import GenericAlias
from typing import (
    Literal,
    NotRequired,
    TypeAliasType,
    get_args,
    get_origin,
    get_type_hints,
    is_typeddict,
)

from ibx_deis import mapdata

OUT = Path(__file__).resolve().parent.parent / "map" / "mapdata.ts"
HEADER = "// Written by `python -m ibx_deis.schema` from `ibx_deis/mapdata.py`. Don't edit.\n"
BASIC: dict[object, str] = {str: "string", int: "number", float: "number", bool: "boolean"}


def typescript(hint: object) -> str:
    """A Python type hint as a TypeScript type."""
    if hint in BASIC:
        return BASIC[hint]
    if isinstance(hint, TypeAliasType) or (isinstance(hint, type) and is_typeddict(hint)):
        return hint.__name__
    args: tuple[object, ...] = get_args(hint)
    origin = get_origin(hint)
    if origin is Literal:
        return " | ".join(f'"{value}"' for value in args)
    inner = [typescript(arg) for arg in args]
    if origin is list:
        return f"({inner[0]})[]" if "|" in inner[0] else f"{inner[0]}[]"
    if origin is tuple:
        return f"[{', '.join(inner)}]"
    if origin is dict:
        return f"Partial<Record<{inner[0]}, {inner[1]}>>"  # a `dict` need not have every key
    raise TypeError(f"no TypeScript for {hint}")


def comment(text: str | None, indent: str = "") -> str:
    lines = [line.strip() for line in (text or "").strip().splitlines()]
    if not lines:
        return ""
    if len(lines) == 1:
        return f"{indent}/** {lines[0]} */\n"
    body = "".join(f"{indent} *{' ' + line if line else ''}\n" for line in lines)
    return f"{indent}/**\n{body}{indent} */\n"


def alias(name: str, value: object) -> str:
    """A type alias. Names of layers are also a list, to check at run time that none is missed."""
    if get_origin(value) is not Literal:
        return f"export type {name} = {typescript(value)};\n"
    constant = "".join("_" + c if c.isupper() else c.upper() for c in name).lstrip("_") + "S"
    values = "".join(f'  "{value}",\n' for value in get_args(value))
    return (
        f"export const {constant} = [\n{values}] as const;\n"
        f"export type {name} = (typeof {constant})[number];\n"
    )


def interface(record: type) -> str:
    fields: list[str] = []
    for name, hint in get_type_hints(record, include_extras=True).items():
        optional = get_origin(hint) is NotRequired
        kind = typescript(get_args(hint)[0] if optional else hint)
        fields.append(f"  {name}{'?' if optional else ''}: {kind};\n")
    body = "".join(fields)
    return f"{comment(record.__doc__)}export interface {record.__name__} {{\n{body}}}\n"


def generate() -> str:
    parts = [HEADER + comment(mapdata.__doc__)]
    for name, value in vars(mapdata).items():
        if isinstance(value, TypeAliasType):
            parts.append(alias(name, value.__value__))
        elif (
            isinstance(value, type) and not isinstance(value, GenericAlias) and is_typeddict(value)
        ):
            parts.append(interface(value))
    return "\n".join(parts)


def main() -> None:
    OUT.write_text(generate(), encoding="utf-8")


if __name__ == "__main__":
    main()

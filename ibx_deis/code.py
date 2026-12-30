"""Find the code that a function's result depends on, down to single definitions.

Starting from the function, this follows every name it uses to where that is defined,
in this package's modules, and on to the names used there.
So what this finds stays the same if something that the function doesn't use changes,
or a comment, a docstring, or a function's annotations do.
Of other packages, it finds the versions.
"""

import ast
import hashlib
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from functools import cache
from importlib.metadata import packages_distributions, version
from importlib.util import find_spec
from pathlib import Path
from typing import override

type Definition = tuple[str, str]  # a module, and a name at its top; no name is all of the module

FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


@cache
def folder_of(package: str) -> Path | None:
    spec = find_spec(package)
    folders = spec.submodule_search_locations if spec else None
    return Path(folders[0]) if folders else None


@cache
def source_of(module: str) -> Path | None:
    """The file of a module, or none if there isn't one. This doesn't import it."""
    package, _, inner = module.partition(".")
    folder = folder_of(package)
    if folder is None:
        spec = find_spec(package)
        alone = spec and spec.has_location and spec.origin and not inner
        return Path(spec.origin) if spec and spec.origin and alone else None
    path = folder.joinpath(*inner.split(".")) if inner else folder
    options = (path / "__init__.py", path.with_suffix(".py"))
    return next((option for option in options if option.is_file()), None)


class Meaning(ast.NodeTransformer):
    """Leaves out what doesn't change what code does: docstrings, and functions' annotations."""

    def in_body[T: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef | ast.Module](
        self, node: T
    ) -> T:
        if ast.get_docstring(node, clean=False) is not None:
            node.body = node.body[1:] or [ast.Pass()]
        return node

    @override
    def visit_Module(self, node: ast.Module) -> ast.AST:
        return self.generic_visit(self.in_body(node))

    @override
    def visit_ClassDef(self, node: ast.ClassDef) -> ast.AST:
        return self.generic_visit(self.in_body(node))

    @override
    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.AST:
        node.returns = None
        for each in ast.walk(node):
            if isinstance(each, ast.arg):
                each.annotation = None
            elif isinstance(each, ast.AnnAssign) and each.value is not None:
                each.annotation = ast.Constant(None)
        return self.generic_visit(self.in_body(node))


@dataclass(frozen=True)
class Module:
    name: str
    definitions: dict[str, list[ast.stmt]]
    always: list[ast.stmt]  # what runs on import without defining anything
    imports: dict[str, Definition]  # what each imported name is


def defined_by(statement: ast.stmt) -> set[str]:
    """The names that a statement at the top of a module defines."""
    if isinstance(statement, (*FUNCTIONS, ast.ClassDef)):
        return {statement.name}
    names = {
        node.id
        for node in ast.walk(statement)
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store)
    }
    return names | {
        node.name for node in ast.walk(statement) if isinstance(node, (*FUNCTIONS, ast.ClassDef))
    }


def imports_of(tree: ast.Module, module: str, *, is_package: bool) -> dict[str, Definition]:
    """Every name that is imported, wherever in the file the import is."""
    out: dict[str, Definition] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                whole = alias.name if alias.asname else alias.name.partition(".")[0]
                out[alias.asname or whole] = (whole, "")
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parts = module.split(".")
                keep = parts[: len(parts) - node.level + is_package]
                base = ".".join([*keep, base] if base else keep)
            for alias in node.names:
                inner = f"{base}.{alias.name}"
                out[alias.asname or alias.name] = (
                    (inner, "") if source_of(inner) else (base, alias.name)
                )
    return out


@cache
def read(module: str) -> Module:
    path = source_of(module)
    if path is None:
        raise ModuleNotFoundError(module)
    tree = ast.parse(path.read_text())
    imports = imports_of(tree, module, is_package=path.name == "__init__.py")
    tree = ast.fix_missing_locations(Meaning().visit(tree))
    definitions: dict[str, list[ast.stmt]] = {}
    always: list[ast.stmt] = []
    for statement in tree.body:
        if isinstance(statement, (ast.Import, ast.ImportFrom, ast.Pass)):
            continue
        names = defined_by(statement)
        for name in names:
            definitions.setdefault(name, []).append(statement)
        if not names:
            always.append(statement)
    return Module(module, definitions, always, imports)


def used_in(statement: ast.stmt, within: Module) -> Iterator[Definition]:
    """What the names in a statement stand for."""
    inside: dict[int, str] = {}  # the attribute that is taken of a name, by the name's node
    for node in ast.walk(statement):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            inside[id(node.value)] = node.attr
    for node in ast.walk(statement):
        if isinstance(node, ast.Name):
            name = node.id
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            name = node.value  # an annotation can name a type in quotes
        else:
            continue
        if name in within.definitions:
            yield within.name, name
        elif name in within.imports:
            module, value = within.imports[name]
            yield module, value or inside.get(id(node), "")


@cache
def code_of(module: str, name: str) -> dict[str, str]:
    """Hashes of our own definitions that one depends on, and versions of the packages."""
    package = module.partition(".")[0]
    found: dict[str, str] = {}
    others: set[str] = set()
    seen: set[Definition] = set()
    todo: list[Definition] = [(module, name)]

    def follow(label: str, statements: list[ast.stmt], within: Module) -> None:
        dumped = "\n".join(ast.dump(statement) for statement in statements)
        found[label] = hashlib.sha256(dumped.encode()).hexdigest()
        for statement in statements:
            todo.extend(used_in(statement, within))

    while todo:
        here, wanted = todo.pop()
        if (here, wanted) in seen:
            continue
        seen.add((here, wanted))
        if here.partition(".")[0] != package:
            others.add(here.partition(".")[0])
            continue
        source = read(here)
        if (here, "import") not in seen:
            seen.add((here, "import"))
            if source.always:
                follow(f"{here}:", source.always, source)
        if wanted in source.imports:
            todo.append(source.imports[wanted])
        elif wanted in source.definitions:
            follow(f"{here}:{wanted}", source.definitions[wanted], source)
        elif not wanted:
            todo.extend((here, each) for each in source.definitions)
        elif source_of(f"{here}.{wanted}"):
            todo.append((f"{here}.{wanted}", ""))
        else:
            raise NameError(f"{here} doesn't define {wanted}")
    installed = packages_distributions()
    versions = {
        dist: version(dist)
        for name in others - sys.stdlib_module_names
        for dist in installed.get(name, [])
    }
    return found | versions

"""Steps rerun when something they depend on changes, and only then."""

import json
import sys
import time
from pathlib import Path

import pytest

from ibx_deis import cache
from ibx_deis.cache import Build, Inputs, Step


def upper(inputs: Inputs, out: Path) -> None:
    (out / "text").write_text(inputs["source"].read_text().upper())


def twice(inputs: Inputs, out: Path) -> None:
    times = json.loads(inputs["settings"].read_text())["times"]
    (out / "text").write_text((inputs["upper"] / "text").read_text() * times)


def broken(inputs: Inputs, out: Path) -> None:
    (out / "half").write_text("half")
    raise RuntimeError("stopped")


def quiet(_: str) -> None:
    pass


def build(root: Path, source: Path, times: int = 2) -> tuple[str, list[str]]:
    first = Step("upper", upper, {"source": source})
    second = Step("twice", twice, {"upper": first}, {"times": times})
    with Build(root, quiet) as run:
        return (run(second) / "text").read_text(), run.ran


def test_reruns_only_what_changed(tmp_path: Path) -> None:
    source = tmp_path / "source"
    root = tmp_path / "cache"
    source.write_text("ab")
    assert build(root, source) == ("ABAB", ["upper", "twice"])
    assert build(root, source) == ("ABAB", [])
    assert build(root, source, 3) == ("ABABAB", ["twice"])
    # `upper` reruns, but makes the same file, so `twice` needn't.
    source.write_text("Ab")
    assert build(root, source) == ("ABAB", ["upper"])
    source.write_text("c")
    assert build(root, source) == ("CC", ["upper", "twice"])


def test_failed_step_leaves_nothing(tmp_path: Path) -> None:
    with Build(tmp_path, quiet) as run, pytest.raises(RuntimeError, match="stopped"):
        run(Step("broken", broken))
    assert list((tmp_path / "broken").iterdir()) == []


def test_refuses_functions_the_cache_cannot_follow(tmp_path: Path) -> None:
    with Build(tmp_path, quiet) as run, pytest.raises(TypeError):
        run(Step("lambda", lambda inputs, out: None))


def test_prune_keeps_what_was_used(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.write_text("a")
    root = tmp_path / "cache"
    build(root, source, 3)
    with Build(root, quiet) as run:
        kept = run(Step("upper", upper, {"source": source}))
    run.prune()
    assert (kept / "text").exists()
    assert list((root / "twice").iterdir()) == []


def test_code_follows_imports(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    package = tmp_path / "sample"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "a.py").write_text("from . import b\nimport pytest\n")
    (package / "b.py").write_text("from sample.c import value\n")
    (package / "c.py").write_text("value = 1\n")
    (package / "unused.py").write_text("")
    monkeypatch.syspath_prepend(tmp_path)

    def code() -> dict[str, str]:
        cache.code_of.cache_clear()
        cache.source_of.cache_clear()
        return cache.code_of("sample.a")

    before = code()
    assert set(before) == {"sample", "sample.a", "sample.b", "sample.c", "pytest"}
    (package / "c.py").write_text("value = 2\n")
    after = code()
    assert {name for name in before if before[name] != after[name]} == {"sample.c"}
    sys.modules.pop("sample", None)


def test_big_outputs_are_remade_only_when_read(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.write_text("ab")
    root = tmp_path / "cache"
    build(root, source)
    first = Step("upper", upper, {"source": source})
    with Build(root, quiet) as run:
        run(Step("twice", twice, {"upper": first}, {"times": 2}))
    run.prune(biggest=1)
    assert not run.out(first).exists()
    # Only the output that was asked for is remade, though what it reads has to be too.
    assert build(root, source) == ("ABAB", ["upper", "twice"])
    run.prune(biggest=3)
    assert run.out(first).exists()
    assert build(root, source, 3) == ("ABABAB", ["twice"])


def meet(inputs: Inputs, out: Path) -> None:
    """Finishes only if the other one is running too."""
    names = json.loads(inputs["settings"].read_text())
    (inputs["place"] / names["mine"]).touch()
    until = time.monotonic() + 20
    while not (inputs["place"] / names["other"]).exists():
        if time.monotonic() > until:
            raise TimeoutError("ran alone")
        time.sleep(0.01)
    (out / "text").write_text(names["mine"])


def both(inputs: Inputs, out: Path) -> None:
    (out / "text").write_text("".join((inputs[n] / "text").read_text() for n in ("a", "b")))


def test_steps_run_at_once(tmp_path: Path) -> None:
    place = tmp_path / "place"
    place.mkdir()
    a, b = (
        Step(mine, meet, {"place": place}, {"mine": mine, "other": other})
        for mine, other in (("a", "b"), ("b", "a"))
    )
    with Build(tmp_path / "cache", quiet) as run:
        assert (run(Step("both", both, {"a": a, "b": b})) / "text").read_text() == "ab"
    assert sorted(run.ran) == ["a", "b", "both"]

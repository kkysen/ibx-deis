"""Steps rerun when something they depend on changes, and only then."""

import json
import os
import signal
import time
from pathlib import Path

import pytest

from ibx_deis.apart import OURS
from ibx_deis.cache import Build
from ibx_deis.step import Inputs, Step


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


def note(inputs: Inputs, out: Path) -> None:
    """Note when it started and ended."""
    log = inputs["place"] / json.loads(inputs["settings"].read_text())["name"]
    started = time.monotonic()
    time.sleep(0.2)
    log.write_text(json.dumps([started, time.monotonic()]))
    (out / "text").write_text("")


def nothing(_: Inputs, out: Path) -> None:
    (out / "text").write_text("")


def test_steps_wait_for_memory(tmp_path: Path) -> None:
    place = tmp_path / "place"
    place.mkdir()
    # Two of these fit, but not three, and one is too big for all of the room.
    sizes = {"a": 40, "b": 40, "c": 40, "d": 500}
    steps = {
        name: Step(name, note, {"place": place}, {"name": name}, memory=size)
        for name, size in sizes.items()
    }
    with Build(tmp_path / "cache", quiet, memory=OURS + 100) as run:
        run(Step("all", nothing, steps))
    times: list[tuple[float, int]] = []
    for name, size in sizes.items():
        started, ended = json.loads((place / name).read_text())
        times += [(started, size), (ended, -size)]
    used = peak = 0
    for _, change in sorted(times):
        used += change
        peak = max(peak, used)
    assert peak == 500


def killed(_: Inputs, out: Path) -> None:
    (out / "half").write_text("half")
    os.kill(os.getpid(), signal.SIGKILL)


def test_says_when_a_step_is_killed(tmp_path: Path) -> None:
    with Build(tmp_path, quiet) as run, pytest.raises(RuntimeError, match="exit code -9"):
        run(Step("killed", killed))

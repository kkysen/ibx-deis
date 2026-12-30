"""Runs each step in a process of its own, and only as many at once as fit in memory.

The processes are copies of one that has already imported everything,
so starting one takes milliseconds, and they share the memory that the imports take.
What a step used is given back when its process ends.
"""

import os
import time
from collections.abc import Generator
from contextlib import contextmanager
from multiprocessing import get_context
from multiprocessing.connection import Connection
from pathlib import Path
from threading import Condition
from typing import NamedTuple

import cv2

from ibx_deis.step import Inputs, Run

MB = 1024**2
OURS = 250  # MB: what the build itself takes, with everything that's imported


class Used(NamedTuple):
    seconds: float
    megabytes: int  # at the most


class StoppedError(Exception):
    """A step that never started, since another one failed."""


class Room:
    """Memory for steps to run in, in MB, and cores.

    The biggest step that's waiting goes first, and no smaller one may start before it:
    otherwise there would always be a few small ones in its way,
    and it's the big ones that most other steps wait for.
    One that's bigger than all of the room runs alone.
    """

    def __init__(self, megabytes: int) -> None:
        self.free = self.all = megabytes
        self.cores = len(os.sched_getaffinity(0))
        self.running = 0
        self.waiting: list[int] = []
        self.closed = False
        self.changed = Condition()

    def fits(self, megabytes: int) -> bool:
        if megabytes < max(self.waiting) or self.running >= self.cores:
            return False
        return megabytes <= self.free or self.running == 0

    @contextmanager
    def take(self, megabytes: int) -> Generator[None]:
        with self.changed:
            self.waiting.append(megabytes)
            self.changed.wait_for(lambda: self.closed or self.fits(megabytes))
            self.waiting.remove(megabytes)
            if self.closed:
                raise StoppedError
            self.free -= megabytes
            self.running += 1
            self.changed.notify_all()
        try:
            yield
        finally:
            with self.changed:
                self.free += megabytes
                self.running -= 1
                self.changed.notify_all()

    def close(self) -> None:
        """Start nothing more."""
        with self.changed:
            self.closed = True
            self.changed.notify_all()


def peak() -> int:
    """The most memory this process has had, in MB, without the files that it has mapped."""
    lines = Path("/proc/self/status").read_text().splitlines()
    sizes = {name: value for name, value in (line.split(":", 1) for line in lines)}
    return (int(sizes["VmHWM"].split()[0]) - int(sizes["RssFile"].split()[0])) // 1024


def work(run: Run, inputs: Inputs, out: Path, answer: Connection) -> None:
    cv2.setNumThreads(1)  # other steps are using the other cores
    started = time.perf_counter()
    try:
        run(inputs, out)
    except BaseException as error:
        answer.send(error)
        raise
    answer.send(Used(time.perf_counter() - started, peak()))


def run_apart(run: Run, inputs: Inputs, out: Path) -> Used:
    """Run a step in a new process, and say what it took."""
    context = get_context("forkserver")
    context.set_forkserver_preload(["ibx_deis.build"])
    ours, theirs = context.Pipe(duplex=False)
    process = context.Process(target=work, args=(run, inputs, out, theirs))
    process.start()
    theirs.close()
    try:
        answer: Used | BaseException = ours.recv()
    except EOFError:
        process.join()
        raise RuntimeError(
            f"{run.__module__} was stopped (exit code {process.exitcode}), maybe for its memory"
        ) from None
    process.join()
    if isinstance(answer, BaseException):
        raise answer
    return answer

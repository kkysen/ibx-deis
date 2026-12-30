"""`python -m ibx_deis` builds the map and its page."""

import argparse
from pathlib import Path

from ibx_deis.build import build
from ibx_deis.cache import MEMORY

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m ibx_deis", description=__doc__)
    parser.add_argument(
        "--prune",
        action="store_true",
        help="then delete cached files that this build didn't use, and the biggest ones",
    )
    parser.add_argument(
        "--memory",
        type=int,
        default=MEMORY,
        metavar="MB",
        help="how much memory to use: more runs more at once (default: %(default)s)",
    )
    options = parser.parse_args()
    for path in build(ROOT, prune=options.prune, memory=options.memory):
        print(path)


if __name__ == "__main__":
    main()

"""`python -m ibx_deis` builds the map and its page."""

import argparse
from pathlib import Path

from ibx_deis.build import build

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m ibx_deis", description=__doc__)
    parser.add_argument(
        "--prune",
        action="store_true",
        help="then delete cached files that this build didn't use, and the biggest ones",
    )
    for path in build(ROOT, prune=parser.parse_args().prune):
        print(path)


if __name__ == "__main__":
    main()

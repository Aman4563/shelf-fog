"""Write the log of a SIMULATED shop, for ``shelffog run`` to read.

Usage: uv run python eval/shop_log.py [--out FILE]

The shop has this project's stock and orders. What people want there are the recorded weekly sales
of VN2 up to the week of 11 April 2022, the year in which the settings were chosen. Later weeks are
for comparing planners, and an example needs none of them. The log holds what such a shop would
know, and no more.
"""

import argparse
import sys
from pathlib import Path

if __name__ == "__main__":  # so that this file can be run by its path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eval.grid import CACHE, loader
from eval.periods import TUNE
from eval.studies import Study, StudyError
from shelffog.batch import PLANNER
from shelffog.cli import LOG
from shelffog.data import DataError, sources
from shelffog.logfile import save_log
from shelffog.settings import LOST
from shelffog.shop import replay_with_notes


def write(study: Study, out: Path) -> None:
    shop, log = study.open(TUNE, LOST[0], all_sales_shown=False)
    done = replay_with_notes(shop, PLANNER, log).log
    source = sources()["vn2"]
    what = (
        f"a SIMULATED shop with the weekly sales of {source.source} ({source.licence}) as demand "
        f"and the orders of {PLANNER}"
    )
    save_log(out, done, study.past(TUNE), what)


def main() -> int:
    parser = argparse.ArgumentParser(description="Write the log of a simulated shop.")
    parser.add_argument("--out", type=Path, default=LOG)
    parser.add_argument("--cache", type=Path, default=CACHE)
    asked = parser.parse_args()
    try:
        write(loader(asked.cache)("vn2"), asked.out)
    except (DataError, StudyError) as error:
        print(f"shop_log: {error}", file=sys.stderr)
        return 2
    print(f"{asked.out} holds the log of a simulated shop")
    return 0


if __name__ == "__main__":
    sys.exit(main())

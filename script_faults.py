"""Plants faults in the script, lets it write the file, and lists the Python tests that notice."""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(sys.argv[1])
SCRIPT, FILE = ROOT / "scripts/make_bundle.py", ROOT / "web/bundle/study.json"
FAULTS = [
    ("weeks without a record count as sold 0", "total / history.weight.sum(axis=0)", "total / len(study.rows)"),
    ("each planner reads its record as if it believed it", "planner.view, in_force", '"none", in_force'),
    ("the averages come from the 12 rows", "{view: kept for view, (kept, _) in found.items()}",
     "{view: kept for view, (kept, _) in learned_together(subset(study, chosen)).items()}"),
    ("the averages lack the last week that a planner knew", '"averages": last.tolist()', '"averages": last[:-1].tolist()'),
    ("the levels are those of the first week", '"levels": planner.levels}, shop', '"levels": [START_LEVEL] * GAME.periods}, shop'),
    # The sums over all shelves of the first morning.
    ("stock left over in weeks without a record is counted, though it costs nothing",
     "np.where(seen, ledger.left, 0)[rows]", "ledger.left[rows]"),
    ("the sums are over all 599 rows, also those that opened later",
     "opened = study.open(GAME, LOST[0], all_sales_shown=False)[0].open_now", "opened = np.ones(len(study.rows), bool)"),
    ("the same order every week is one pack more than the average", "usual = np.where(shop.open_now, shop.stock.transit[:, 0], 0)",
     "usual = np.where(shop.open_now, shop.stock.transit[:, 0] + 1, 0)"),
    ("what was missed in the last week is left out", "ledger.lost[rows].sum()", "ledger.lost[:, :-1][rows].sum()"),
    ("without the season, the level stays where it started", "Noted(levels)", "Noted([START_LEVEL] * GAME.periods)"),
    ("without the season, each level comes an order late", "iter(levels[1:])", "iter(levels)"),
    ("without the season, the third planner isn't shown the missed sales", "        if log.all_sales_shown:\n", "        if False:\n"),
    ("a product gets the numbers of the row after it", "np.array([i])", "np.array([i + 1])"),
    ("the planners without a season stand where the page's own belong",
     "for view, shop in planners.items()},", "for view, shop in flat.items()},"),
]
script, file = SCRIPT.read_text(), FILE.read_text()
try:
    for name, old, new in FAULTS if len(sys.argv) < 3 else FAULTS[int(sys.argv[2]) :: int(sys.argv[3])]:
        assert script.count(old) == 1, name
        SCRIPT.write_text(script.replace(old, new))
        made = subprocess.run(["uv", "run", "python", "scripts/make_bundle.py"], cwd=ROOT, capture_output=True, text=True)
        if made.returncode:
            print(f"NOTICED {name}\n          the script itself stops: {made.stderr.strip().splitlines()[-1]}")
            continue
        assert FILE.read_text() != file, f"{name}: the file is the same"
        found = subprocess.run(["uv", "run", "pytest", "-q", "tests/data/test_bundle.py"], cwd=ROOT, capture_output=True, text=True).stdout
        red = sorted({re.sub(r"\[.*", "", line.split("::")[1].split(" ")[0]) for line in found.splitlines() if line.startswith("FAILED")})
        print(f"{'NOTICED' if red else 'MISSED '} {name}\n" + "\n".join(f"          test_bundle.py › {one}" for one in red))
finally:
    SCRIPT.write_text(script)
    FILE.write_text(file)

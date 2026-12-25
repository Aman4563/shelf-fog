"""Both judges on the rehearsal's own files, and the cause of question 1 on made-up numbers.

Usage: python check/same.py FOLDER      Prints counts, no cost.
"""

import json
import subprocess
import sys
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(HERE)]
import my_judge as mine
from eval import gate_final as theirs
from eval.rule import read_rule
from support.final import PRODUCTS, ROWS, STORES

RULE = read_rule()
FOLDER = Path(sys.argv[1])


def rehearsal():
    told = subprocess.run([sys.executable, "eval/gate_final.py", str(FOLDER)], cwd=ROOT, capture_output=True,
                          text=True, check=False)  # fmt: skip
    printed = (ROOT / "docs/results/rehearsal/judge.txt").read_text()
    print("their judge prints the published file, word for word:", told.stdout == printed, told.returncode)
    cost, one = {}, None
    for cell in RULE.cells():
        if cell.study == "vn2":
            one = json.loads((FOLDER / f"{cell.key}.json").read_text())
            assert one["scored_to"] == "2023-04-10"
            cost[(str(cell.arm).replace("YARDSTICK ", ""), cell.level, cell.weeks)] = np.array(one["cost"])
    found = mine.judge(cost, one["products"], one["stores"])
    words = {"dearer": "DEARER", "cheaper": "CHEAPER", "not_shown": "NOT SHOWN"}
    said = [line.rsplit("? ", 1)[1] for line in printed.splitlines() if line[:3] == "   " and "? " in line
            and line.rsplit("? ", 1)[1] in words.values()][:5]  # fmt: skip
    print("my judge gives the same five answers:", [words[a.outcome] for a in found] == said, said)


def cause():
    rng = np.random.default_rng(5)
    clusters = {"product": PRODUCTS, "store": STORES}
    seen, differs = Counter(), 0
    for number in range(600):
        gaps, holding, extra = [], [], []
        for level in mine.STARTS:
            base = rng.integers(500, 900, (4, ROWS))
            one = base + rng.integers(0, 60, (4, ROWS))
            more = int(one.sum() - base.sum())
            # Lost units so that holding is just below, at, or above one half of the extra cost.
            half = round(more / 20) + int(rng.integers(-1, 6))
            if number % 3 == 0 and more % 20:  # the tie has to be possible
                one[0, 0] += 20 - more % 20
                more = int(one.sum() - base.sum())
                half = more // 20 + int(rng.integers(0, 2))
            gaps.append(theirs.Gap(level, one, base, (1000 + half, 1000), clusters, RULE))
            holding.append(more - 10 * half)
            extra.append(more)
        base = rng.integers(500, 900, (4, ROWS))
        kind = number % 4
        push = rng.normal(0.01, 0.05, len(set(PRODUCTS)))[np.unique(PRODUCTS, return_inverse=True)[1]]
        one = base.copy() if kind == 0 else np.rint(base * (1 + push)).astype(int)
        fixed = theirs.Gap(1.375, one, base, (0, 0), clusters, RULE)
        low = []
        for labels in (PRODUCTS, STORES):
            names, where = np.unique(np.asarray(labels), return_inverse=True)
            picks = np.random.default_rng(1).integers(0, len(names), (4000, len(names)))
            a, b = (np.bincount(where, x.sum(axis=0)) for x in (one, base))
            low.append(np.percentile(a[picks].sum(axis=1) / b[picks].sum(axis=1) - 1, 2.5))
        outcome = ("dearer", "dearer", "dearer", "cheaper", "not_shown")[number % 5]
        its = theirs.cause(SimpleNamespace(outcome=outcome, gaps=gaps), fixed)
        own, _ = mine.cause(outcome, holding, extra, low)
        seen[own] += 1
        differs += its != own
    print("the cause of question 1 on made-up numbers:", dict(seen), "different:", differs)


if __name__ == "__main__":
    rehearsal()
    cause()

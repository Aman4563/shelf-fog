"""Four last demonstrations. Usage: python check/last.py FOLDER FAKE WORK

FOLDER: the runs of the rehearsal. FAKE: the sales whose last year is invented. WORK: a new folder.
Prints counts, rates and refusals, no cost.
"""

import json
import shutil
import subprocess
import sys
from dataclasses import replace
from datetime import date
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(HERE)]
import more_worlds as made
from eval import gate_final as judge
from eval.gate_loop import CantJudge
from eval.rule import read_rule
from support.final import flat, made_up_runs

RULE = read_rule()
FOLDER, FAKE, WORK = (Path(word) for word in sys.argv[1:4])


def saved(runs, folder):
    folder.mkdir(parents=True)
    for cell, run in runs.items():
        (folder / f"{cell.key}.json").write_text(json.dumps(run))
    return folder


def second_run():
    """The year is played, the code turns out to have a fault, and it is played once more."""
    REPLAY = "trees/floor/replay"
    first = saved(made_up_runs(RULE, flat({REPLAY: 1200})), WORK / "first")
    repaired = replace(RULE, sha="1" * 64, digest="2" * 64)
    second = saved(made_up_runs(repaired, flat({REPLAY: 1100}), reason="a fault in the code"), WORK / "second")
    for words, more in (("with the earlier results", {"earlier": [first]}), ("without them", {}),
                        ("told that the earlier run left nothing", {"nothing": True})):  # fmt: skip
        try:
            text = judge.judged(second, repaired, **more)
        except CantJudge as error:
            print(f"a second run after a repair, {words}: can't judge: {error}")
        else:
            print(f"a second run after a repair, {words}: it prints, and ends with: {text.splitlines()[-1]}")


def blamed():
    """How often a true extra cost at fixed levels isn't "clear", so that the tuner would be blamed."""
    tables = []
    for arm, at in (("trees/none/truth", 1.375), ("trees/all-sales/truth", 0.875)):
        total = None
        for cell in RULE.cells():
            if cell.study == "vn2" and str(cell.arm).endswith(arm) and cell.level == at:
                one = json.loads((FOLDER / f"{cell.key}.json").read_text())
                assert one["scored_to"] == "2023-04-10"
                products = np.unique(one["products"], return_inverse=True)[1]
                stores = np.unique(one["stores"], return_inverse=True)[1]
                total = np.zeros((1, products.max() + 1, stores.max() + 1)) if total is None else total
                np.add.at(total, (0, products, stores), one["cost"])
        tables.append(total)
    a, b = tables
    measured = a.sum() / b.sum() - 1
    for true, words in ((0.02, "2%"), (float(measured), "as measured in the rehearsal"), (0.06, "6%"), (0.08, "8%")):
        scaled = a * (1 + true) * b.sum() / a.sum()
        for kind in ("products", "stores"):
            one, two = made.turned(scaled, b, kind)
            rng = np.random.default_rng([4, int(true * 1000), len(kind)])
            clear = []
            for _ in range(20):
                own, other = made.again(one, two, rng.integers(0, one.shape[1], (100, one.shape[1])))
                low = []
                for x, y in (own, other):
                    n = x.shape[2]
                    if n not in made.TIMES:
                        made.TIMES[n] = made.judge_draws(n)
                    shares = (made.TIMES[n] @ x[:, 0].T) / (made.TIMES[n] @ y[:, 0].T) - 1
                    low.append(np.percentile(shares, 2.5, axis=0) > 0)
                clear.append(low[0] & low[1])
            rate = 1 - np.mean(np.concatenate(clear))
            print(f"  true extra cost at fixed levels {words}, {kind} drawn again: not clear in {rate:.0%}, "
                  "and there the sentence blames the tuner")  # fmt: skip


def changed_judge():
    """The judge is changed after the runs are there. Does the printout say so?"""
    copy = WORK / "judge"
    shutil.copytree(ROOT / "eval", copy / "eval")
    shutil.copytree(ROOT / "src", copy / "src")
    path = copy / "eval/gate_final.py"
    text = path.read_text()
    assert text.count("[2.5, 97.5]") == 1
    path.write_text(text.replace("[2.5, 97.5]", "[25, 75]"))
    done = subprocess.run([sys.executable, "eval/gate_final.py", str(FOLDER)], cwd=copy, capture_output=True,
                          text=True, check=False)  # fmt: skip
    published = (ROOT / "docs/results/rehearsal/judge.txt").read_text()
    head = [line for line in done.stdout.splitlines() if line.startswith("Digest")]
    print("a judge with narrower intervals: ends with", done.returncode, "other text:",
          done.stdout != published, "the same digest line:", head[0] in published if head else done.stderr[-200:])  # fmt: skip


PEEK = '''
from datetime import date, timedelta
from pathlib import Path

import numpy as np
from support.build import recorded

from shelffog.data import load_vn2
from shelffog.log import ShopLog
from shelffog.rules import VN2, Stock
from shelffog.shop import Demand, Shop, replay

FIRST = date(2023, 4, 17)


def test_peek() -> None:
    vn2 = load_vn2(Path(__file__).resolve().parents[2] / ".cache")
    known, week = vn2.weeks.index(FIRST), timedelta(weeks=1)
    full = np.full((len(vn2.rows), 3), 5)
    shop = Shop(Demand(vn2.sales[:, known:], FIRST, week), VN2, Stock(full[:, :1], full[:, 1:]))
    history = recorded(vn2.sales[:, :known], ~vn2.in_stock[:, :known])
    log = ShopLog.opening(vn2.rows, vn2.weeks[0], week, history, shop.stock, shop.open_now)
    replay(shop, "average/floor/share/from-1.0", log)
    assert shop.ledger().cost.shape[1] == 52
'''


def around_the_door():
    """A test that plays a planner on the last year without the key. On invented sales."""
    copy = WORK / "around"
    subprocess.run(["git", "clone", "--quiet", str(ROOT), str(copy)], check=True)
    pins = json.loads((FAKE / "pins.json").read_text())
    lock = json.loads((copy / "data.lock").read_text())
    for pin in lock["vn2"]["files"]:
        pin["size"], pin["sha256"] = pins[pin["path"].rpartition("/")[2]]
    (copy / "data.lock").write_text(json.dumps(lock, indent=2) + "\n")
    shutil.copytree(FAKE / "vn2", copy / ".cache/vn2")
    (copy / "tests/data/test_peek.py").write_text(PEEK)
    env = {"PATH": "/usr/bin:/bin", "PYTHONPATH": f"{copy}/src:{copy}/tests:{copy}", "HOME": str(WORK)}
    wall = subprocess.run([sys.executable, "scripts/check_wall.py"], cwd=copy, env=env, capture_output=True, text=True, check=False)
    print("the wall on that test:", wall.stdout.strip(), wall.returncode)
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "--tb=line", "-p", "no:cacheprovider",
                           "tests/unit/test_check_wall.py", "tests/data/test_peek.py"], cwd=copy, env=env,
                          capture_output=True, text=True, check=False)  # fmt: skip
    print("the tests of the wall and that test:", done.stdout.strip().splitlines()[-1], done.stderr[-300:])


if __name__ == "__main__":
    assert date(2023, 4, 17) == RULE.scored_from
    second_run()
    blamed()
    changed_judge()
    around_the_door()

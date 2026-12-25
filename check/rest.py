"""Sections 5 to 11 of the printout once more, from the result files alone, and what lies in those files
about dead rows and the dashboard once more, from the raw sales and the orders.

Usage: python check/rest.py FOLDER      FOLDER: the runs of the rehearsal. Prints counts, no cost.
"""

import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(ROOT), str(HERE)]
FOLDER = Path(sys.argv[1])
PRINTED = (ROOT / "docs/results/rehearsal/judge.txt").read_text().split("\n")
LEVELS, WEEKS = ((1.0, "1"), (1.5, "1.5"), (2.0, "2")), (0, 3, 6, 9)
SHOWN, YARD = "all-sales", "YARDSTICK "


def result(study, arm, level, weeks):
    """arm: forecaster/view/tuner, with /every-4 behind it or not."""
    forecaster, view, tuner, *way = arm.split("/")
    ways = "-".join([*way, *([f"late-{weeks}"] if weeks else [])])
    start = f"{tuner}@{level}" if tuner == "truth" else f"{tuner}.from-{level}"
    mark = YARD.strip() + "." if view == SHOWN or tuner == "truth" else ""
    name = f"{mark}{study}.{forecaster}.{view}.{start}{'.' + ways if ways else ''}.json"
    if name not in KNOWN:
        KNOWN[name] = json.loads((FOLDER / name).read_text())
        assert KNOWN[name]["scored_to"] == "2023-04-10"
    return KNOWN[name]


KNOWN = {}


def called(arm):
    return (YARD if arm.split("/")[1] == SHOWN or arm.split("/")[2] == "truth" else "") + arm


def cost(study, arm, level):
    """Per row, over the four calendars."""
    return sum(np.array(result(study, arm, level, weeks)["cost"]) for weeks in WEEKS)


def total(arm, level, what):
    return sum(sum(result("vn2", arm, level, weeks)[what]) for weeks in WEEKS)


def euros(tenths):
    return f"€{tenths / 40:,.1f}"


def pair(asks, arm, against, study="vn2"):
    lines = [f"   {asks} {called(arm)} against {called(against)}"]
    one = result(study, arm, 1.0, 0)
    for level, word in LEVELS:
        a, b = cost(study, arm, level), cost(study, against, level)
        ends = []
        for kind, labels in (("product", one["products"]), ("store", one["stores"])):
            names, where = np.unique(np.array(labels), return_inverse=True)
            table = np.zeros((2, len(names)))
            np.add.at(table[0], where, a)
            np.add.at(table[1], where, b)
            picks = np.random.default_rng(1).integers(0, len(names), (4000, len(names)))
            shares = np.sort(table[0][picks].sum(axis=1) / table[1][picks].sum(axis=1) - 1)
            low, high = (shares[int(at)] + (at % 1) * (shares[int(at) + 1] - shares[int(at)])
                         for at in (0.025 * 3999, 0.975 * 3999))  # fmt: skip
            ends.append(f"by {kind} {low:+.1%} to {high:+.1%}")
        lines.append(f"      from level {word}: {', '.join(ends)}; measured {a.sum() / b.sum() - 1:+.1%}: "
                     f"{euros(a.sum())} against {euros(b.sum())}")  # fmt: skip
    return lines


ASKS = ("Does believing the record cost money?", "Does the simple repair pay?", "Are trees worth it?",
        "Does learning anew every 4 weeks pay?", "Does tuning by a replay of the shop's own log pay?")  # fmt: skip


def three(tuner):
    return [("trees/none/" + tuner, "trees/all-sales/" + tuner), ("trees/floor/" + tuner, "trees/none/" + tuner),
            ("trees/floor/" + tuner, "average/floor/" + tuner)]  # fmt: skip


def sections():
    share = three("share")
    share += [("trees/floor/share/every-4", "trees/floor/share"), ("trees/floor/replay", "trees/floor/share")]
    made = {6: [line for tuner in ("replay", "adaptive") for asks, two in zip(ASKS, three(tuner)) for line in pair(asks, *two)]}
    made[7] = pair(ASKS[0], "average/none/share", "average/all-sales/share")
    made[7] += pair(ASKS[1], "average/floor/share", "average/none/share")
    made[11] = [line for asks, two in zip(ASKS, share, strict=True) for line in pair(asks, *two, "vn2-zeros")]
    starts = {n: next(i for i, line in enumerate(PRINTED) if line.startswith(f"{n}. ")) for n in range(1, 13)}
    told = {n: PRINTED[starts[n] + 1 : starts[n + 1] - 1] for n in range(5, 12)}
    made[5], made[10] = [], []
    for line in told[5]:
        arm = line.strip().replace(YARD, "").split(":")[0]
        some = {"trees/none/truth": ((1.375, "1.375"),), "trees/all-sales/truth": ((0.875, "0.875"),)}.get(arm, LEVELS)
        parts = []
        for level, word in some:
            each = [sum(result("vn2", arm, level, weeks)["cost"]) for weeks in WEEKS]
            parts.append(f"at level {word} " + ", ".join(f"{x / each[0] - 1:+.1%}" for x in each[1:]))
        made[5].append(f"   {called(arm)}: {'; '.join(parts)}")
        if "truth" not in arm:
            both = [f"{total(arm, level, 'dead') / 4:g} and {total(arm, level, 'dead_but_wanted') / 4:g}" for level, _ in LEVELS]
            made[10].append(f"   {called(arm)}, from the levels 1, 1.5 and 2: {'; '.join(both)}")
    made[8], made[9] = [], []
    for name, word in (("trees", "trees"), ("average", "average (partly SEEN BEFORE)")):
        away = []
        for level, _ in LEVELS:
            none, floor, full = (total(f"{name}/{view}/share", level, "cost") for view in ("none", "floor", SHOWN))
            away.append(f"{(none - floor) / (none - full):.0%}" if none > full else "no damage")
        made[8].append(f"   {word}, from the levels 1, 1.5 and 2: {', '.join(away)}")
        for level, at in LEVELS:
            seen = {}
            for view in ("none", "drop", "floor"):
                arm = f"{name}/{view}/share"
                seen[view] = (total(arm, level, "forecast_error") / total(arm, level, "own_sales"), total(arm, level, "cost"))
            pick, best = min(seen, key=lambda v: seen[v][0]), min(seen, key=lambda v: seen[v][1])
            each = ", ".join(f"{v} {e:.1%} and {euros(c)}" for v, (e, c) in seen.items())
            made[9].append(f"   {word}, from level {at}: {each}; it picks {pick}, which costs "
                           f"{seen[pick][1] / seen[best][1] - 1:+.1%} against the cheapest, {best}")  # fmt: skip
    for n in range(5, 12):
        same = sum(a == b for a, b in zip(told[n], made[n], strict=False))
        print(f"section {n}: {same} of {len(told[n])} lines are the same, {len(made[n])} made")


def raw_parts():
    import costs  # the raw sales, read by my own code
    from eval.periods import VALIDATE
    from eval.studies import load_study
    from shelffog.shop import replay_with_notes

    sales, seen = costs.raw()
    study = load_study("vn2", ROOT / ".cache")
    first, last = 53, 104
    for name in ("average/none/share/from-1.0", "average/drop/share/from-1.5", "average/floor/share/from-2.0",
                 "trees/drop/share/from-1.0", "trees/none/share/from-1.0", "trees/floor/share/from-2.0"):  # fmt: skip
        shop, log = study.open(VALIDATE, 10, False)
        done = replay_with_notes(shop, name, log)
        file = json.loads((FOLDER / f"vn2.{name.replace('/', '.')}.json").read_text())
        good = {"own_sales": 0, "forecast_error": 0, "dead": 0, "dead_but_wanted": 0}
        for r, (wanted, known) in enumerate(zip(sales, seen, strict=True)):
            orders, issued = done.log.ordered[r], done.planner.issued[r]
            live, opened, began, stock, coming, later = [], None, False, 0, 0, 0
            sold, bare, lost = [0] * (last + 1), [False] * (last + 1), [0] * (last + 1)
            for week in range(last + 1):
                if opened is None and len(live) >= 13:
                    mean = sum(live[-13:]) / 13
                    opened, stock = week, costs.half_even(1.5 * mean)
                    coming = later = costs.half_even(mean)
                if opened is not None:
                    stock += coming
                    coming, later = later, int(orders[week])
                    bare[week] = stock == 0
                    if known[week]:
                        sold[week] = min(stock, wanted[week])
                        lost[week] = wanted[week] - sold[week]
                        stock -= sold[week]
                if known[week]:
                    began = began or wanted[week] > 0
                    if began:
                        live.append(wanted[week])
            error, hit = 0.0, 0
            for week in range(first, last - 3 + 2):
                if opened is not None and week >= opened and all(known[week : week + 3]):
                    hit += sum(sold[week : week + 3])
                    error += abs(issued[week] - sum(sold[week : week + 3]))
            end = range(last - 12, last + 1)
            dead = (opened is not None and opened <= last - 12 and all(bare[w] or not known[w] for w in end)
                    and any(known[w] for w in end) and not any(orders[w] for w in end))  # fmt: skip
            good["own_sales"] += hit == file["own_sales"][r]
            good["forecast_error"] += abs(error - file["forecast_error"][r]) < 1e-6
            good["dead"] += dead == file["dead"][r]
            good["dead_but_wanted"] += (dead and any(lost[w] for w in end)) == file["dead_but_wanted"][r]
        print(f"{name}: rows of 599 that agree:", good)


if __name__ == "__main__":
    sections()
    sys.argv = [sys.argv[0], str(FOLDER)]
    raw_parts()

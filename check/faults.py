"""Plant one fault at a time in the rule, the judge, the calendars, the door and the wall, and see which
test notices it.

Usage: python check/faults.py PART      PART: k/n, or "count" to see whether each fault can be planted

Without a fault all these tests pass, which is checked first. The test that compares the digest is left
out, because it notices any change at all.
"""

import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RULE, JUDGE, DOOR, WALL = "eval/final.yaml", "eval/gate_final.py", "eval/final.py", "scripts/check_wall.py"
T_RULE, T_JUDGE, T_DOOR, T_WALL, T_PLANNER, T_PERIODS, T_ROSTER, T_PACK = (
    f"tests/unit/test_{name}.py"
    for name in ("final_rule", "gate_final", "final", "check_wall", "planner", "periods", "roster", "pack")
)
NEW = [
    # The three ways through the door.
    ("with a typed reason, the door opens where nobody can see the run", DOOR,
     "    if not facts.public:\n", "    if not facts.public and not reason:\n", [T_DOOR]),
    ("a branch runs/FINAL-1 counts as one of runs/final-*", DOOR,
     'public=f"/{WORKFLOW}@refs/heads/{BRANCHES}" in where,',
     'public=f"/{WORKFLOW}@refs/heads/{BRANCHES}" in where.replace("FINAL", "final"),', [T_DOOR]),
    ("a run on runs/FINAL-1 leaves no trace for the next one", DOOR,
     'if str(run["head_branch"]).lower().startswith(BRANCHES)', 'if str(run["head_branch"]).startswith(BRANCHES)',
     [T_DOOR]),
    # The judge of the commit that played.
    ("any commit may judge", DOOR, 'if git("rev-parse", "HEAD").decode().strip() != commit:', "if not commit:", [T_DOOR]),
    ("a judge with narrower intervals passes", DOOR, ', "digest": code_digest()}', "}", [T_DOOR]),
    ("another door passes", DOOR, '"door": digest(Path(__file__).read_bytes()), "digest": code_digest()}',
     '"digest": code_digest()}', [T_DOOR]),
    ("another rule passes, as far as the front goes", DOOR, 'mine = {"rule": rule.sha, ', "mine = {", [T_DOOR]),
    ("what other code played is judged here", DOOR, "        if differs(its):\n", "        if not its:\n", [T_DOOR]),
    ("a run that left results may be said to have left nothing", DOOR,
     "    if left_nothing and left:\n", "    if left_nothing and not left:\n", [T_DOOR]),
    ("a successful run isn't taken for one with results", DOOR, ' or ", success" in one]', "]", [T_DOOR]),
    ("results of two commits pass as one run", DOOR, 'if len({one["commit"] for one in found}) != 1:',
     "if not found:", [T_DOOR]),
    ("a first run may speak of an earlier one", DOOR,
     '    if by_other_code and not door["reason"]:\n', "    if by_other_code and not door:\n", [T_DOOR]),
    ("nothing is said about answers that differ", DOOR, "    if earlier or by_other_code:\n", "    if False:\n", [T_DOOR]),
    # The causes.
    ("the tuner is blamed because nothing is shown", RULE,
     "So no cause is shown: it may be the tuner, which", "So the cause is the tuner, which", [T_RULE]),
    ("hidden demand is called the cause", RULE,
     "So not seeing hidden demand cost money\n    there too, where no tuner moves the level.",
     "So the cause is hidden demand in the\n    forecast.", [T_RULE]),
    ("hidden demand from one interval instead of both", JUDGE,
     "if all(fixed.interval(kind)[0] > 0", "if any(fixed.interval(kind)[0] > 0", [T_JUDGE]),
    # The numbers.
    ("3% taken from the rounded number", JUDGE, "100 * abs(one.more) >= self.rule.least * one.costs[1]",
     "round(100 * abs(one.share), 1) >= self.rule.least", [T_JUDGE]),
    ("the smallest and the largest are turned", JUDGE,
     "{min(sizes):.1%} to {max(sizes):.1%}", "{max(sizes):.1%} to {min(sizes):.1%}", [T_JUDGE]),
    ("the three numbers in another order", JUDGE,
     "{listed(map(percent, shares))}", "{listed(map(percent, shares[::-1]))}", [T_JUDGE]),
    # The wall.
    ("the wall doesn't read the tests", WALL, 'OTHERS = (ROOT / "scripts", ROOT / "tests")',
     'OTHERS = (ROOT / "scripts",)', [T_WALL]),
    ("the wall reads scripts and tests, and says nothing", WALL,
     "                found += other_problems(name, path.read_text(encoding=\"utf-8\"))\n",
     "                other_problems(name, path.read_text(encoding=\"utf-8\"))\n", [T_WALL]),
    ("any test may read the sales", WALL, "    if taken in READS and name not in READERS:\n",
     "    if taken in READS and not name:\n", [T_WALL]),
    ("whoever reads the sales may play them", WALL, "    if taken in SEALED and name in READERS - PLAYERS:\n",
     "    if taken in SEALED and not name:\n", [T_WALL]),
    ("any script may take the key", WALL, 'if taken in ("Key", "opened_by", DOOR) and',
     'if taken in ("opened_by", DOOR) and', [T_WALL]),
]  # fmt: skip
BEFORE = [
    ("an arm missing: the yardstick is not played", "eval/rule.py",
     "for arm in (one.arm, one.against)]\n        arms += [(STUDY, Arm(",
     "for arm in (one.arm, one.against) if arm.view != SHOWN]\n        arms += [(STUDY, Arm(", [T_RULE]),
    ("a 'seen before' answer counted among the five", JUDGE,
     "    parts = zip(rule.questions, found, values, holm(values), strict=True)",
     "    more = [max(one.p for one in gaps(results, rule, q)) for q in rule.seen_before]\n"
     "    held = holm([*values, *more])[: len(values)]\n"
     "    parts = zip(rule.questions, found, values, held, strict=True)", [T_JUDGE]),
    ("a start missing in the judge", JUDGE,
     "runs(question.against, level))\n        for level in rule.starts\n",
     "runs(question.against, level))\n        for level in rule.starts[1:]\n", [T_JUDGE]),
    ("a start missing in the rule", RULE, "starts: [1, 1.5, 2]", "starts: [1.5, 2]", [T_RULE]),
    ("a calendar counted twice", JUDGE,
     "return [results[Cell(study, arm, level, weeks)] for weeks in rule.calendars]",
     "return [results[Cell(study, arm, level, weeks)] for weeks in (*rule.calendars[:3], 0)]", [T_JUDGE]),
    ("planners paired on different calendars", JUDGE,
     "runs(question.arm, level), runs(question.against, level))",
     "runs(question.arm, level), runs(question.against, level)[::-1])", [T_JUDGE]),
    ("the tuner's dates left where they were", "src/shelffog/planner.py",
     "falls_due(asked, self.tuner.every, self.late)", "falls_due(asked, self.tuner.every)", [T_PLANNER]),
    ("the judge doesn't look at the tuner's dates", JUDGE,
     '        "tuned": dates(moves, cell.weeks, moves, periods)[1:],\n', "", [T_JUDGE]),
    ("the sign turned in the difference", JUDGE,
     "return self.costs[0] - self.costs[1]", "return self.costs[1] - self.costs[0]", [T_JUDGE]),
    ("the sign turned in the verdict", JUDGE, 'return "dearer" if self.signs[0] else "cheaper"',
     'return "cheaper" if self.signs[0] else "dearer"', [T_JUDGE]),
    ("products drawn by row", JUDGE, "np.unique(np.asarray(clusters), return_inverse=True)",
     "np.unique(np.arange(len(clusters)), return_inverse=True)", [T_JUDGE]),
    ("Holm in the wrong order", JUDGE,
     "key=values.__getitem__)):", "key=values.__getitem__, reverse=True)):", [T_JUDGE]),
    ("one kind of draws is enough", JUDGE,
     "return max(p_value(shares) for shares", "return min(p_value(shares) for shares", [T_JUDGE]),
    ("eleven equal signs of twelve are enough", JUDGE,
     "return len(self.rule.starts) * len(self.rule.calendars) in self.signs",
     "return max(self.signs) >= len(self.rule.starts) * len(self.rule.calendars) - 1", [T_JUDGE]),
    ("2.5% rounded up to 3%", JUDGE, "100 * abs(one.more) >= self.rule.least * one.costs[1]",
     "round(100 * abs(one.share)) >= self.rule.least", [T_JUDGE]),
    ("'not shown' said as 'no difference'", RULE, "shown all sales. That is no finding that it costs nothing.",
     "shown all sales. So believing the record makes no difference.", [T_RULE]),
    ("a rule changed by one letter passes the door", DOOR,
     "strange=tuple(name for name in APART if on_main(name) != (ROOT / name).read_bytes()),", "strange=(),", [T_DOOR]),
    ("runs under another rule pass the judge", JUDGE,
     'if one["door"]["rule"] != rule.sha:', 'if not one["door"]["rule"]:', [T_JUDGE]),
    ("runs by other code pass the judge", JUDGE,
     'if one["door"]["digest"] != rule.digest:', 'if not one["door"]["digest"]:', [T_JUDGE]),
    ("other code passes the door", DOOR, "if facts.digest != rule.digest:", "if not facts.digest:", [T_DOOR]),
    ("a changed file passes the door", DOOR, "changed=len(ignored) < len(beside),", "changed=False,", [T_DOOR]),
    ("a result that is there already is overlooked", DOOR,
     "if (ROOT / PUBLISHED).exists() or on_main(PUBLISHED) is not None:", "if not PUBLISHED:", [T_DOOR]),
    ("an earlier run that failed is overlooked", DOOR, 'if str(run["head_branch"]).lower().startswith(BRANCHES) and',
     'if run["conclusion"] == "success" and str(run["head_branch"]).lower().startswith(BRANCHES) and', [T_DOOR]),
    ("a commit that isn't on main passes the door", DOOR,
     'merged=not git("rev-list", "--max-count=1", "FETCH_HEAD..HEAD"),', "merged=True,", [T_DOOR]),
    ("a stray ignored module passes the door", DOOR,
     "strays=tuple(name for name in ignored if name not in BESIDE),", "strays=(),", [T_DOOR]),
    ("a rehearsal gets the key", DOOR,
     "return Year(VALIDATE, None, rule, door)", "return Year(VALIDATE, Key(), rule, door)", [T_DOOR]),
    ("another module takes the key", "eval/grid.py",
     "from eval.periods import VALIDATE\n", "from eval.periods import VALIDATE, Key\n", [T_WALL]),
    ("a span reaches the closed year without the key", "eval/periods.py",
     "return LAST if isinstance(key, Key) else LAST_OPEN", "return LAST", [T_PERIODS]),
    ("the demand isn't asked for the key again", "eval/periods.py",
     "    if span.end > last_day(span.opened_by):\n", "    if span.end > LAST:\n", [T_PERIODS]),
    ("the chances look at one direction only", JUDGE, "sign = 1 if true > 0 else -1", "sign = 1", [T_JUDGE]),
    ("the chances forget the twelve signs", JUDGE,
     "np.max([*reach, -np.min(apart, axis=1)], axis=0)", "np.max(reach, axis=0)", [T_JUDGE]),
    ("the printout calls the dearer one cheaper", JUDGE,
     '("cheaper", -true / 100)', '("cheaper", true / 100)', [T_JUDGE]),
    # Others that the judge, the calendars and the door have to stand.
    ("p counts one side only", JUDGE, "2 * (1 + smaller)", "(1 + smaller)", [T_JUDGE]),
    ("no draw is added above and below the line", JUDGE, "2 * (1 + smaller) / (len(shares) + 1)",
     "2 * smaller / len(shares)", [T_JUDGE]),
    ("draws of exactly zero count for neither side", JUDGE, "(shares <= 0).sum()), int((shares >= 0)",
     "(shares < 0).sum()), int((shares > 0)", [T_JUDGE]),
    ("3% of the dearer planner, not of the one compared with", JUDGE,
     "self.rule.least * one.costs[1]", "self.rule.least * max(one.costs)", [T_JUDGE]),
    ("3% from one level is enough", JUDGE, "return all(100 * abs", "return any(100 * abs", [T_JUDGE]),
    ("a calendar with no difference counts as the same sign", JUDGE,
     "sum(more > 0 for more in found), sum(more < 0", "sum(more >= 0 for more in found), sum(more < 0", [T_JUDGE]),
    ("the two planners get other draws", JUDGE, "mine, its = totals[:, picks].sum(axis=2)",
     "mine, its = totals[0, picks].sum(axis=1), totals[1, picks[::-1]].sum(axis=1)", [T_JUDGE]),
    ("the p of the first level only", JUDGE, "max(one.p for one in some)", "some[0].p", [T_JUDGE]),
    ("Holm without the running maximum", JUDGE,
     "highest = max(highest, min((len(values) - done) * values[place], 1.0))",
     "highest = min((len(values) - done) * values[place], 1.0)", [T_JUDGE]),
    ("intervals of 90%", JUDGE, "[2.5, 97.5]", "[5, 95]", [T_JUDGE]),
    ("the cause: holding cost from all levels, not from any", JUDGE,
     "if any(one.mostly_holding", "if all(one.mostly_holding", [T_JUDGE]),
    ("holding and lost sales are turned", JUDGE,
     "return self.holding > self.lost_sales", "return self.holding < self.lost_sales", [T_JUDGE]),
    ("a run of another commit is taken", JUDGE, '("code", "commit", "libraries"', '("code", "libraries"', [T_JUDGE]),
    ("an earlier run is not asked for", JUDGE, "if again and not (earlier or nothing)", "if False", [T_JUDGE]),
    ("the last date of the first year moves too", "src/shelffog/trigger.py",
     "late if asked > YEAR", "late if asked >= YEAR", [T_PLANNER, "tests/unit/test_trigger.py", T_ROSTER]),
    ("the refits stay where they were", "src/shelffog/roster.py",
     "return Calendar(every, weeks % every)", "return Calendar(every, 0)", [T_ROSTER, T_PLANNER, T_DOOR]),
    ("6 weeks later is 5", "src/shelffog/roster.py",
     'LATE = {f"late-{weeks}": (USUAL, weeks) for weeks in (3, 6, 9)}',
     'LATE = {f"late-{weeks}": (USUAL, 5 if weeks == 6 else weeks) for weeks in (3, 6, 9)}', [T_ROSTER, T_PLANNER]),
    ("scoring begins a week late", "eval/periods.py",
     "return slice((self.score_from - self.play_from) // WEEK, self.periods)",
     "return slice((self.score_from - self.play_from) // WEEK + 1, self.periods)", [T_PERIODS]),
    ("the rule scores from a week later", RULE, "scored_from: 2023-04-17", "scored_from: 2023-04-24", [T_RULE]),
    ("with a reason the digest doesn't matter", DOOR, "if facts.digest != rule.digest:",
     "if facts.digest != rule.digest and not reason:", [T_DOOR]),
    ("a second attempt is a first run", DOOR, 'if attempt != "1":', "if False:", [T_DOOR]),
    ("a run with one file missing gets out", "eval/pack.py",
     "    if missing:\n", "    if len(missing) > 1:\n", [T_PACK, T_DOOR]),
]  # fmt: skip
FAULTS = [*NEW, *BEFORE]


def failed(tests: list[str]) -> list[str]:
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-x", "--tb=no", "-p", "no:cacheprovider",
         "--deselect", f"{T_DOOR}::test_the_rule_names_this_code", *tests],
        cwd=ROOT, capture_output=True, text=True, timeout=900, check=False,
    )  # fmt: skip
    found = re.findall(r"^(?:FAILED|ERROR) (\S+)", done.stdout, re.MULTILINE)
    assert bool(found) is bool(done.returncode), done.stdout[-600:]
    return found


def main() -> int:
    for name, file, old, _, _ in FAULTS:
        times = (ROOT / file).read_text(encoding="utf-8").count(old)
        assert times == 1, f"{name}: the text is there {times} times"
    if sys.argv[1] == "count":
        print(f"{len(NEW)} faults of this round and {len(BEFORE)} others can be planted")
        return 0
    part, parts = map(int, sys.argv[1].split("/"))
    chosen = list(enumerate(FAULTS, 1))[part - 1 :: parts]
    every = sorted({test for _, fault in chosen for test in fault[4]})
    assert failed(every) == [], "a test fails without any fault"
    unseen, began = 0, time.monotonic()
    for number, (name, file, old, new, tests) in chosen:
        path = ROOT / file
        text = path.read_text(encoding="utf-8")
        try:
            path.write_text(text.replace(old, new), encoding="utf-8")
            noticed = failed(tests)
        finally:
            path.write_text(text, encoding="utf-8")
        unseen += not noticed
        said = ", ".join(one.partition("::")[2] for one in noticed)
        print(f"{number:2} {'noticed' if noticed else 'NOT NOTICED'} | {name} | {said}", flush=True)
    print(f"{len(chosen)} faults, {unseen} not noticed, {time.monotonic() - began:.0f} s")
    return int(unseen > 0)


if __name__ == "__main__":
    sys.exit(main())

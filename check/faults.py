"""Plant one fault at a time in the judge, the calendars and the door, and see which test notices it.

Usage: python check/faults.py     The test that compares the digest is left out: it notices any change.
"""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JUDGE = "eval/gate_final.py"
FOR = {
    JUDGE: ["tests/unit/test_gate_final.py", "tests/unit/test_final_rule.py", "tests/unit/test_final.py"],
    "eval/rule.py": ["tests/unit/test_final_rule.py", "tests/unit/test_gate_final.py"],
    "eval/final.yaml": ["tests/unit/test_final_rule.py", "tests/unit/test_gate_final.py"],
    "eval/final.py": ["tests/unit/test_final.py"],
    "eval/pack.py": ["tests/unit/test_pack.py", "tests/unit/test_final.py"],
    "eval/periods.py": ["tests/unit/test_periods.py", "tests/unit/test_final.py"],
    "eval/measure.py": ["tests/unit/test_measure.py", "tests/unit/test_periods.py"],
    "src/shelffog/trigger.py": ["tests/unit/test_planner.py", "tests/unit/test_trigger.py",
                                "tests/unit/test_roster.py", "tests/unit/test_final.py"],
    "src/shelffog/planner.py": ["tests/unit/test_planner.py", "tests/unit/test_roster.py"],
    "src/shelffog/roster.py": ["tests/unit/test_roster.py", "tests/unit/test_planner.py",
                               "tests/unit/test_final_rule.py", "tests/unit/test_final.py"],
}  # fmt: skip
FAULTS = [
    # The judge.
    ("p counts one side only", JUDGE, "2 * (1 + smaller)", "(1 + smaller)"),
    ("draws of exactly zero count for neither side", JUDGE, "(shares <= 0).sum()), int((shares >= 0)",
     "(shares < 0).sum()), int((shares > 0)"),
    ("3% of the dearer planner, not of the one compared with", JUDGE,
     "self.rule.least * one.costs[1]", "self.rule.least * max(one.costs)"),
    ("3% from one level is enough", JUDGE, "return all(100 * abs", "return any(100 * abs"),
    ("3% on the printed number", JUDGE, "100 * abs(one.more) >= self.rule.least * one.costs[1]",
     "round(100 * abs(one.share), 1) >= self.rule.least"),
    ("a calendar with no difference counts as the same sign", JUDGE,
     "sum(more > 0 for more in found), sum(more < 0", "sum(more >= 0 for more in found), sum(more < 0"),
    ("the two planners get other draws", JUDGE, "mine, its = totals[:, picks].sum(axis=2)",
     "mine, its = totals[0, picks].sum(axis=1), totals[1, picks[::-1]].sum(axis=1)"),
    ("products are drawn twice, stores never", JUDGE, '"store": "stores"', '"store": "products"'),
    ("the p of the first level only", JUDGE, "max(one.p for one in some)", "some[0].p"),
    ("Holm without the running maximum", JUDGE,
     "highest = max(highest, min((len(values) - done) * values[place], 1.0))",
     "highest = min((len(values) - done) * values[place], 1.0)"),
    ("compared with the first level of the other planner", JUDGE,
     "runs(question.against, level))", "runs(question.against, rule.starts[0]))"),
    ("the smallest and largest are turned", JUDGE, "{min(sizes):.1%} to {max(sizes):.1%}",
     "{max(sizes):.1%} to {min(sizes):.1%}"),
    ("the three numbers in another order", JUDGE, "each=f\"{listed(map(percent, shares))}",
     "each=f\"{listed(map(percent, shares[::-1]))}"),
    ("intervals of 90%", JUDGE, "[2.5, 97.5]", "[5, 95]"),
    ("the cause: holding from all levels, not any", JUDGE, "if any(one.mostly_holding",
     "if all(one.mostly_holding"),
    ("the cause: one of the two intervals is enough", JUDGE, "if all(fixed.interval(kind)[0] > 0",
     "if any(fixed.interval(kind)[0] > 0"),
    ("holding and lost sales are turned", JUDGE, "return self.holding > self.lost_sales",
     "return self.holding < self.lost_sales"),
    ("the judge counts the first year as 53 weeks", JUDGE, "USUAL, FAST, YEAR = 13, 4, 52",
     "USUAL, FAST, YEAR = 13, 4, 53"),
    ("a run of the wrong commit is taken", JUDGE, '("code", "commit", "libraries"', '("code", "libraries"'),
    ("an earlier run is not asked for", JUDGE, "if again and not (earlier or nothing)", "if False"),
    # The calendars.
    ("the last date of the first year moves too", "src/shelffog/trigger.py", "late if asked > YEAR",
     "late if asked >= YEAR"),
    ("the calendar of the refits begins a week early", "src/shelffog/trigger.py",
     "return (asked - YEAR - self.shift) % self.every == 0",
     "return (asked - YEAR - self.shift + 1) % self.every == 0"),
    ("the refits stay where they were", "src/shelffog/roster.py", "return Calendar(every, weeks % every)",
     "return Calendar(every, 0)"),
    ("the level's dates stay where they were", "src/shelffog/roster.py",
     "late = LATE[way][1] if way in LATE else 0", "late = 0"),
    ("6 weeks later is 5", "src/shelffog/roster.py",
     'LATE = {f"late-{weeks}": (USUAL, weeks) for weeks in (3, 6, 9)}',
     'LATE = {f"late-{weeks}": (USUAL, 5 if weeks == 6 else weeks) for weeks in (3, 6, 9)}'),
    ("every 4 weeks on a later calendar is every 13", "src/shelffog/roster.py",
     'f"every-4-late-{weeks}": (4, weeks)', 'f"every-4-late-{weeks}": (USUAL, weeks)'),
    ("the planner forgets the later dates of its level", "src/shelffog/planner.py",
     "falls_due(asked, self.tuner.every, self.late)", "falls_due(asked, self.tuner.every, 0)"),
    ("two calendars have one name", "eval/rule.py", 'f"late-{weeks}" if weeks else ""',
     'f"late-{max(weeks, 6)}" if weeks else ""'),
    # The weeks.
    ("scoring begins a week late", "eval/periods.py",
     "return slice((self.score_from - self.play_from) // WEEK, self.periods)",
     "return slice((self.score_from - self.play_from) // WEEK + 1, self.periods)"),
    ("the rule scores from a week later", "eval/final.yaml", "scored_from: 2023-04-17",
     "scored_from: 2023-04-24"),
    # The door.
    ("any commit is one of main", "eval/final.py",
     'merged=not git("rev-list", "--max-count=1", "FETCH_HEAD..HEAD")', "merged=True"),
    ("a cancelled run leaves no trace", "eval/final.py", 'if str(run["head_branch"]).startswith(BRANCHES)',
     'if run["conclusion"] != "cancelled" and str(run["head_branch"]).startswith(BRANCHES)'),
    ("with a reason the digest doesn't matter", "eval/final.py", "if facts.digest != rule.digest:",
     "if facts.digest != rule.digest and not reason:"),
    ("a second attempt is a first run", "eval/final.py", 'if attempt != "1":', "if False:"),
    ("a rehearsal gets the key", "eval/final.py", "return Year(VALIDATE, None, rule, door)",
     "return Year(VALIDATE, Key(), rule, door)"),
    ("a run with one file missing gets out", "eval/pack.py", "    if missing:\n", "    if len(missing) > 1:\n"),
]  # fmt: skip


def main():
    unseen = 0
    for name, file, old, new in FAULTS:
        path = ROOT / file
        text = path.read_text()
        if text.count(old) != 1:
            print(f"NOT PLANTED | {name}: found {text.count(old)} times")
            unseen += 1
            continue
        path.write_text(text.replace(old, new))
        noticed = []
        try:
            for tests in FOR[file]:
                done = subprocess.run(
                    [sys.executable, "-m", "pytest", "-q", "-x", "--tb=no", "-p", "no:cacheprovider",
                     "--deselect", "tests/unit/test_final.py::test_the_rule_names_this_code", tests],
                    cwd=ROOT, capture_output=True, text=True, timeout=900,
                )  # fmt: skip
                noticed += re.findall(r"^(?:FAILED|ERROR) (\S+)", done.stdout, re.MULTILINE)
                if noticed:
                    break
        finally:
            path.write_text(text)
        unseen += not noticed
        print(f"{'noticed' if noticed else 'NOT NOTICED'} | {name} | {', '.join(noticed)}", flush=True)
    print(len(FAULTS), "faults,", unseen, "not noticed or not planted")


if __name__ == "__main__":
    main()

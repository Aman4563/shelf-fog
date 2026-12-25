"""Try the door of the final test on a copy of the repository in which the closed year is invented.

Usage: python check/door.py WORK CACHE COMMIT      WORK: a new folder. CACHE: made by check/invent.py

The copy has an origin of its own, whose main is COMMIT with the hashes of the invented sales. It prints
whether the door opens, and the shape of the log with every digit hidden. No cost is printed.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1]
WORK, FAKE, COMMIT = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
MAIN, HERE = WORK / "main", WORK / "here"
KNOWN_RUN = "51848398556"  # a rehearsal, so it is in GitHub's list of runs
WHO = ["-c", "user.name=nobody", "-c", "user.email=nobody@example.org", "-c", "core.hooksPath=/dev/null"]
ON_GITHUB = {
    "GITHUB_REPOSITORY": "Aman4563/shelf-fog",
    "GITHUB_RUN_ID": KNOWN_RUN,
    "GITHUB_RUN_ATTEMPT": "1",
    "GITHUB_WORKFLOW_REF": "Aman4563/shelf-fog/.github/workflows/runs.yml@refs/heads/runs/final-1",
}
DRIVER = """
import json, os, sys
sys.path.insert(0, os.getcwd())
from eval import final
from eval.rule import read_rule
runs = os.environ.get("MADE_UP_RUNS")
ask = (lambda address: json.loads(runs)) if runs else final.fetched
try:
    year = final.enter("final", read_rule(), sys.argv[1], final.look(ask))
except final.Shut as error:
    print("SHUT:", error)
else:
    print("OPEN:", year.span.name, "with the key" if year.key else "without the key")
"""


def run(words, cwd, **more):
    env = {name: value for name, value in os.environ.items() if not name.startswith("GITHUB_")}
    env |= {"PYTHONDONTWRITEBYTECODE": "1", "OMP_WAIT_POLICY": "passive"}
    if "GITHUB_TOKEN" in os.environ:
        env["GITHUB_TOKEN"] = os.environ["GITHUB_TOKEN"]
    return subprocess.run(words, cwd=cwd, env=env | more, capture_output=True, text=True, check=False)


def git(folder, *words):
    done = run(["git", *WHO, *words], folder)
    if done.returncode:
        raise SystemExit(f"git {words[0]}: {done.stderr[-300:]}")
    return done.stdout.strip()


def python(folder, *words, **more):
    return run([str(HERE / ".venv/bin/python"), *words], folder, **more)


def set_digest(folder):
    """What the rule has to name, once the rest is as it should be."""
    made = python(folder, "eval/final.py", "digest").stdout.strip()
    assert re.fullmatch(r"[0-9a-f]{64}", made), made
    rule = folder / "eval/final.yaml"
    rule.write_text(re.sub(r"(?m)^digest: \w+$", f"digest: {made}", rule.read_text()))


def prepare():
    WORK.mkdir(parents=True)
    git(WORK, "clone", "--quiet", str(SOURCE), str(MAIN))
    git(MAIN, "switch", "--quiet", "-C", "main", COMMIT)
    git(WORK, "clone", "--quiet", str(MAIN), str(HERE))
    done = run(["uv", "sync", "--locked", "--quiet"], HERE)
    assert done.returncode == 0, done.stderr[-500:]
    made = python(MAIN, "eval/final.py", "digest").stdout.strip()
    print("the digest that the rule names is that of the code:", f"digest: {made}\n" in (MAIN / "eval/final.yaml").read_text())
    pins = json.loads((FAKE / "pins.json").read_text())
    lock = json.loads((MAIN / "data.lock").read_text())
    for pin in lock["vn2"]["files"]:
        pin["size"], pin["sha256"] = pins[pin["path"].rpartition("/")[2]]
    (MAIN / "data.lock").write_text(json.dumps(lock, indent=2) + "\n")
    shutil.copy(MAIN / "data.lock", HERE / "data.lock")
    asked = (
        "import os, sys; sys.path.insert(0, os.getcwd())\n"
        "from pathlib import Path\nfrom eval.periods import Key\nfrom eval.studies import load_study\n"
        "for name in ('vn2', 'vn2-zeros'): print(load_study(name, Path(sys.argv[1]), Key()).digest)"
    )
    known = python(HERE, "-c", asked, str(FAKE)).stdout.split()
    pack = MAIN / "eval/pack.py"
    text = pack.read_text()
    closed = re.findall(r"[0-9a-f]{64}", text[text.index("CLOSED = {") :])[:2]
    assert len(known) == 2 and not set(known) & set(closed), "the closed year is not an invented one"
    for old, new in zip(closed, known, strict=True):
        text = text.replace(old, new)
    pack.write_text(text)
    git(HERE, "checkout", "--quiet", "--", "data.lock")
    set_digest(MAIN)
    git(MAIN, "commit", "--quiet", "--all", "--message=Invented sales")
    return git(MAIN, "rev-parse", "HEAD")


def fresh(base):
    git(MAIN, "switch", "--quiet", "main")
    git(MAIN, "reset", "--quiet", "--hard", base)
    git(HERE, "fetch", "--quiet", "origin")
    for word in ("--no-assume-unchanged", "--no-skip-worktree"):
        git(HERE, "update-index", word, "eval/measure.py", "README.md")
    git(HERE, "reset", "--quiet", "--hard")
    git(HERE, "clean", "--quiet", "-fd")
    git(HERE, "switch", "--quiet", "-C", "runs/final-1", base)
    (HERE / ".git/info/exclude").write_text("")


def put(folder, name, text):
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def change(folder, name, old=None, new=None):
    path = folder / name
    text = path.read_text()
    assert old is None or old in text, (name, old)
    path.write_text(text + "\n" if old is None else text.replace(old, new, 1))


def commit(folder, message="Two"):
    git(folder, "add", "--all")
    git(folder, "commit", "--quiet", f"--message={message}")


def tries(base):
    def door(name, expected, reason="", **more):
        done = python(HERE, "-c", DRIVER, reason, **(ON_GITHUB | more))
        said = (done.stdout.strip() or done.stderr.strip()[-200:]).replace(str(WORK), "")
        right = said.startswith(expected)
        print(f"{'as expected' if right else 'SURPRISE   '} | {name} | {said[:260]}", flush=True)

    fresh(base)
    door("a clean checkout of main on runs/final-1", "OPEN")
    door("the same with a reason, but no earlier run", "SHUT", "to be sure")
    door("a second attempt of the same run", "SHUT", GITHUB_RUN_ATTEMPT="2")
    door("on no machine of GitHub, without a reason", "SHUT", GITHUB_WORKFLOW_REF="", GITHUB_RUN_ID="")
    door("on no machine of GitHub, with a reason", "SHUT", "just a look", GITHUB_WORKFLOW_REF="", GITHUB_RUN_ID="")
    odd = ON_GITHUB["GITHUB_WORKFLOW_REF"].replace("runs/final-1", "runs/FINAL-1")
    door("started by hand on a branch runs/FINAL-1, without a reason", "SHUT", GITHUB_WORKFLOW_REF=odd)
    door("started by hand on a branch runs/FINAL-1, with a reason", "SHUT", "just a look", GITHUB_WORKFLOW_REF=odd)
    door("from another workflow on runs/final-1", "SHUT",
         GITHUB_WORKFLOW_REF=ON_GITHUB["GITHUB_WORKFLOW_REF"].replace("runs.yml", "ci.yml"))  # fmt: skip
    this = {"id": int(KNOWN_RUN), "head_branch": "runs/final-1", "status": "in_progress", "conclusion": None,
            "created_at": "2026-12-26T00:00:00Z"}  # fmt: skip

    def listed(branch, conclusion):
        other = this | {"id": 7, "head_branch": branch, "status": "completed", "conclusion": conclusion}
        return json.dumps({"total_count": 2, "workflow_runs": [this, other]})

    door("an earlier run on runs/final-0", "SHUT", MADE_UP_RUNS=listed("runs/final-0", "failure"))
    door("an earlier run on runs/FINAL-1, which played the year", "SHUT", MADE_UP_RUNS=listed("runs/FINAL-1", "success"))

    commit_one = put(HERE, "docs/one.md", "words")
    door("a file that is in no commit", "SHUT")
    commit(HERE)
    door("a commit that is not on main", "SHUT")
    door("a commit that is not on main, with a reason", "SHUT", "again", MADE_UP_RUNS=listed("runs/final-0", "failure"))
    assert commit_one.exists()
    fresh(base)
    change(HERE, "README.md")
    door("a changed file", "SHUT")
    fresh(base)
    change(HERE, "eval/final.yaml", "least: 3 ", "least: 2 ")
    git(HERE, "update-index", "--assume-unchanged", "eval/final.yaml")
    door("a changed rule that git was told not to look at", "SHUT")
    git(HERE, "update-index", "--no-assume-unchanged", "eval/final.yaml")
    fresh(base)
    change(HERE, "eval/measure.py")
    git(HERE, "update-index", "--assume-unchanged", "eval/measure.py")
    door("changed code that git was told not to look at", "SHUT")
    fresh(base)
    change(HERE, "eval/final.yaml", "least: 3 ", "least: 2 ")
    commit(HERE)
    door("another rule, not on main", "SHUT")

    for name in ("eval/truth.json", "src/shelffog/settings.json", "uv.lock", "data.lock", "pyproject.toml",
                 ".python-version", ".github/workflows/runs.yml", "eval/gate_final.py", "eval/arms.yaml"):  # fmt: skip
        fresh(base)
        change(MAIN, name)
        commit(MAIN)
        git(HERE, "fetch", "--quiet", "origin")
        git(HERE, "reset", "--quiet", "--hard", "origin/main")
        door(f"main has another {name} than the rule names", "SHUT")
    fresh(base)
    put(MAIN, "tests/data/test_more.py", "def test_nothing():\n    pass\n")
    commit(MAIN)
    git(HERE, "fetch", "--quiet", "origin")
    door("an older commit of main, main has gone on", "OPEN")

    fresh(base)
    (HERE / ".git/info/exclude").write_text("eval/colorsys.py\n")
    put(HERE, "eval/colorsys.py", "")
    door("a module that git ignores, eval/colorsys.py", "SHUT")
    (HERE / "eval/colorsys.py").unlink()
    put(HERE, "colorsys.pyc", "")
    door("compiled code that git ignores, colorsys.pyc", "SHUT")
    (HERE / "colorsys.pyc").unlink()
    put(HERE, "eval/__pycache__/measure.cpython-312.pyc", "")
    door("compiled code in eval/__pycache__", "SHUT")
    shutil.rmtree(HERE / "eval/__pycache__")
    (site,) = (HERE / ".venv/lib").glob("python*/site-packages")
    extra = put(site, "zz_more.pth", "import sys; sys.stderr.write('')\n")
    door("a .pth file in the environment, which runs at every start", "OPEN")
    extra.unlink()

    put(HERE, ".cache/final/one.json", "{}")
    door("a result on this machine", "SHUT")
    shutil.rmtree(HERE / ".cache/final")
    put(MAIN, "docs/results/final/manifest.json", "{}")
    commit(MAIN)
    door("a result on main that this checkout doesn't have", "SHUT")
    fresh(base)
    (MAIN / "eval/final.yaml").rename(MAIN / "eval/other.yaml")
    commit(MAIN)
    door("no rule on main", "SHUT")
    fresh(base)


def whole_way():
    """By the commands of the workflow. The log is kept in a file, and only its shape is shown."""
    shutil.copytree(FAKE / "vn2", HERE / ".cache/vn2")
    out, log = WORK / "out", ""
    steps = [("final", "--reason", ""), ("final", "--reason", ""), ("final", "--reason", "once more")]
    for number, words in enumerate(steps, 1):
        done = python(HERE, "eval/final.py", *words, **ON_GITHUB)
        log += done.stdout + done.stderr
        print(f"final.py, call {number}: ends with {done.returncode}: {done.stderr.strip()[:200]}", flush=True)
        if number == 1:
            packed = python(HERE, "eval/pack.py", "final", str(out), **ON_GITHUB)
            log += packed.stdout + packed.stderr
            print("pack.py: ends with", packed.returncode, packed.stderr.strip()[:200])
            shapes = {re.sub(r"\d+(\.\d+)?", "#", line) for line in log.splitlines()}
            shapes = {re.sub(r"(done in # s: ).*", r"\1<name of a run>", line) for line in shapes}
            print("every kind of line in the log, digits hidden:")
            for line in sorted(shapes):
                print("   ", line[:160])
    print("a euro sign or the word cost in the log:", "€" in log or "cost" in log.lower())
    for step in ("grid", "rehearsal", "refits", "alarms"):
        folder = HERE / ".cache" / step
        shutil.copytree(HERE / ".cache/final", folder)
        done = python(HERE, "eval/pack.py", step, str(WORK / f"out-{step}"), **ON_GITHUB)
        shutil.rmtree(folder)
        print(f"the same results by the step {step}: ends with {done.returncode}: {done.stderr.strip()[:140]}")
    told = python(HERE, "eval/gate_final.py", str(out), **ON_GITHUB)
    text = told.stdout
    rule = (HERE / "eval/final.yaml").read_text()
    print("the judge ends with", told.returncode, told.stderr.strip()[:200])
    print("begins with the label:", text.startswith("Exploratory. Part of this year was seen"))
    print("sentences:", len(re.findall(r"^      Exploratory", text, re.MULTILINE)),
          "of the year from 17 April 2023:", text.count("the sales of the year from 17 April 2023"),
          "one of main:", "one of main" in text and "not one of main" not in text,
          "says it is not the first run:", "NOT THE FIRST RUN" in text, "a rule:", "digest:" in rule)  # fmt: skip
    (HERE / "check").mkdir()
    shutil.copy(SOURCE / "check/costs.py", HERE / "check/costs.py")
    done = python(HERE, "check/costs.py", str(out), "final", str(FAKE))
    print("costs of the last year, invented, worked out again:")
    print(done.stdout or done.stderr[-600:])


if __name__ == "__main__":
    first = prepare()
    tries(first)
    whole_way()

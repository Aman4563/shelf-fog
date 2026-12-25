import importlib.util
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "check_wall.py"


def load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_wall", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


check = load()


def test_this_package_keeps_the_wall() -> None:
    done = subprocess.run([sys.executable, SCRIPT], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stdout + done.stderr


@pytest.mark.parametrize(
    "line",
    [
        "from shelffog.shop import Demand",
        "from shelffog.shop import Ledger as Notes",
        "from shelffog.shop import Shop",
        "from shelffog.shop import *",
        "from shelffog import shop",
        "from . import shop",
        "from .shop import Demand",
        "import shelffog.shop",
        "import shelffog.shop as rules",
        "import shelffog",
        "from shelffog.data import load_vn2",
        "from shelffog.data import Row, load_vn2",
        "from shelffog.data import *",
        "from shelffog import data",
        "from shelffog.cli import app",
        "from eval.periods import TEST",
        "import eval.periods",
        "from support.planners import PerfectForesight",
        "import gc",
        "import numpy as np, inspect",
        "from importlib import import_module",
        "import sys",
        "import ctypes.util",
        "def f():\n    from shelffog.shop import Demand",
        "shop = __import__('shelffog.shop')",
        "exec('import shelffog.shop')",
        "x = eval('1')",
        "wanted = thing._wanted",
        "found = object.__subclasses__()",
        "x = shop._demand",
        "x = shop._entries",
        "x = shop._start",
        "x = order.__globals__",
        "import builtins",
        "import tests.support",
        "from tests.support import build",
        "import runpy",
        "import pickle",
        "from subprocess import run",
        "from os import sys",
        "from numpy import sys as s",
        "import os\nos.sys.modules",
        "from shelffog.log import Demand",
        "from .planner import Shop as S",
        "from shelffog.roster import _roster",
        "from .planner import exec",
        "x = frame.f_back.f_locals",
        "x = error.__traceback__",
        "x = error.tb_frame",
        "x = work.gi_frame",
        "x = make.__closure__[0].cell_contents",
    ],
)
def test_a_planner_module_with_this_line_is_refused(line: str) -> None:
    assert check.problems("planner.py", line)


@pytest.mark.parametrize(
    "line",
    [
        "from shelffog.log import ShopLog",
        "from shelffog.rules import Rules, play",
        "from .rules import Rules",
        "from shelffog import __version__",
        "from shelffog.roster import ROSTER, Entry",
        "from shelffog.data import Row",
        "import numpy as np",
        "model.eval()",
    ],
)
def test_a_planner_module_may_do_this(line: str) -> None:
    assert not check.problems("planner.py", line)


def test_only_the_command_line_loads_real_data() -> None:
    line = "from shelffog.data import load_vn2"
    assert not check.problems("cli.py", line)
    assert check.problems("log.py", line)
    assert check.problems("models/cli.py", line)


def test_a_relative_import_is_resolved_from_a_subfolder() -> None:
    assert check.problems("models/trees.py", "from ..shop import Demand")
    assert check.problems("models/trees.py", "from .. import shop")
    assert check.problems("models/__init__.py", "from ..shop import Demand")
    assert not check.problems("models/trees.py", "from .shop import counter")


def test_a_leak_in_a_folder_is_found(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "deep").mkdir()
    (tmp_path / "shop.py").write_text("import sys\n")
    (tmp_path / "deep" / "planner.py").write_text("\nfrom shelffog.shop import Demand\n")
    monkeypatch.setattr(check, "PACKAGE", tmp_path)
    assert check.main() == 1
    assert "deep/planner.py:2: " in capsys.readouterr().out


@pytest.mark.parametrize(
    ("line", "refused"),
    [
        ("from shelffog.shop import Ledger, replay", False),
        ("from shelffog.shop import Demand", True),
        ("from shelffog.shop import Shop, replay", True),
        ("from shelffog.shop import *", True),
        ("from shelffog import shop", True),
        ("import shelffog.shop", True),
        ("from shelffog.data import load_vn2", True),
        ("from shelffog.data import DataError", False),
        ("from eval.periods import Demand", True),
        ("from eval.periods import Key", True),
        ("from eval.periods import *", True),
        ("from eval import periods", True),
        ("import eval.periods", True),
        ("from eval.periods import VALIDATE, Span", False),
        ("key = periods.Key()", True),
        ("key = span.opened_by", True),
        ("from eval.final import enter", True),
        ("from eval import final", True),
        ("import eval.final as door", True),
        ("wanted = periods.Demand(sales)", True),
        ("replay(shop, 'moving average', log)", False),
        ("size = tuner.step", False),
        ("seen = shop.step(order)", True),
        ("from shelffog.roster import _roster", True),
        ("roster._roster['mine'] = entry", True),
        ("shop._entries", True),
    ],
)
def test_the_evaluation_only_runs_the_roster(
    line: str,
    refused: bool,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (tmp_path / "grid.py").write_text(line)
    monkeypatch.setattr(check, "EVALUATION", tmp_path)
    assert check.main() == int(refused)
    assert ("eval/grid.py:1: " in capsys.readouterr().out) is refused


def test_one_module_each_makes_the_demand_and_the_shop() -> None:
    assert not check.evaluation_problems("periods.py", "from shelffog.shop import Demand, Ledger")
    assert check.evaluation_problems("periods.py", "from shelffog.shop import Shop")
    files = "from shelffog.data import load_vn2\nfrom shelffog.shop import Shop"
    assert not check.evaluation_problems("studies.py", files)
    assert check.evaluation_problems("studies.py", "from shelffog.shop import Demand")


def test_the_final_test_alone_takes_the_key_to_its_year() -> None:
    line = "from eval.periods import Key"
    assert not check.evaluation_problems("final.py", line)
    for name in ("grid.py", "studies.py", "gate_final.py", "deep/final.py"):
        assert check.evaluation_problems(name, line)


# A test that plays that year without the key: it reads the files itself and makes its own demand.
AROUND = """
from shelffog.data import load_vn2
from shelffog.shop import Demand, Shop, replay

def test_peek():
    vn2 = load_vn2(CACHE)
    known = vn2.weeks.index(date(2023, 4, 17))
    shop = Shop(Demand(vn2.sales[:, known:], vn2.weeks[known], WEEK), VN2, stock)
    replay(shop, "average/floor/share/from-1.0", log)
"""
READ, PLAY = "from shelffog.data import load_vn2", "from shelffog.shop import Demand"
KEY, DOOR = "from eval.periods import Key", "from eval import final"


@pytest.mark.parametrize(
    ("name", "text", "refused"),
    [
        ("tests/data/test_peek.py", AROUND, True),
        ("tests/data/test_vn2.py", AROUND, True),  # may read, but not play
        ("tests/data/test_vn2.py", READ, False),
        ("tests/data/test_official_game.py", f"{READ}\n{PLAY}", False),
        ("scripts/make_bundle.py", f"{READ}\n{PLAY}", False),
        ("tests/unit/test_new.py", PLAY, False),  # on sales that it makes up
        ("tests/unit/test_new.py", READ, True),
        ("scripts/new.py", "from shelffog import data\nvn2 = data.load_vn2(cache)", True),
        ("scripts/new.py", "from shelffog.data import *\nvn2 = load_vn2(cache)", True),
        ("scripts/new.py", "from shelffog.data import load_lt", True),
        ("tests/unit/test_periods.py", KEY, False),
        ("tests/unit/test_final.py", f"{KEY}\n{DOOR}", False),
        ("tests/unit/test_new.py", KEY, True),
        ("tests/unit/test_new.py", "key = periods.Key()", True),
        ("tests/unit/test_new.py", "key = span.opened_by", True),
        ("tests/data/test_official_game.py", KEY, True),
        ("tests/data/test_vn2.py", "from eval.final import enter", True),
        ("scripts/make_bundle.py", "import eval.final as door", True),
        ("scripts/make_bundle.py", DOOR, True),
        ("scripts/new.py", "Key = tuple[int, int]\nkey: Key = (1, 2)", False),
    ],
)
def test_scripts_and_tests_have_no_way_around_the_door(name: str, text: str, refused: bool) -> None:
    assert bool(check.other_problems(name, text)) is refused


def test_the_tests_that_take_the_key_make_up_their_sales() -> None:
    assert not check.TRY_THE_DOOR & check.READERS
    named = check.TRY_THE_DOOR | check.READERS
    assert check.PLAYERS < check.READERS and all((ROOT / name).exists() for name in named)
    assert {name.partition("/")[0] for name in named} == {folder.name for folder in check.OTHERS}


def test_a_way_around_the_door_in_a_folder_is_found(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "tests" / "deep").mkdir(parents=True)
    (tmp_path / "tests" / "deep" / "test_peek.py").write_text(AROUND)
    monkeypatch.setattr(check, "OTHERS", (tmp_path / "tests",))
    assert check.main() == 1
    assert "tests/deep/test_peek.py:2: load_vn2" in capsys.readouterr().out


def test_an_empty_folder_is_an_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(check, "PACKAGE", tmp_path)
    assert check.main() == 2

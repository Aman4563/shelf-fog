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


def test_an_empty_folder_is_an_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(check, "PACKAGE", tmp_path)
    assert check.main() == 2

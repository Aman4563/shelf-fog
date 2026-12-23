#!/usr/bin/env python3
"""Let LightGBM find an OpenMP library on a Mac, inside this project's environment only.

Usage: uv run python scripts/link_openmp.py

LightGBM's package for macOS expects OpenMP from Homebrew. The scikit-learn package brings its own
copy, so this adds the folder of that copy to the places where LightGBM looks. Nothing outside the
environment changes. Run it again after LightGBM is installed anew. Other systems need nothing.
"""

import importlib.util
import subprocess
import sys
from pathlib import Path

FOLDER = "@loader_path/../../sklearn/.dylibs"


def installed(name: str) -> Path:
    spec = importlib.util.find_spec(name)
    if spec is None or spec.origin is None:
        raise FileNotFoundError(f"{name} is not installed: run 'uv sync'")
    return Path(spec.origin).parent


def main() -> int:
    if sys.platform != "darwin":
        print("nothing to do on this system")
        return 0
    try:
        library = installed("lightgbm") / "lib" / "lib_lightgbm.dylib"
        if not (installed("sklearn") / ".dylibs" / "libomp.dylib").is_file():
            raise FileNotFoundError("scikit-learn holds no OpenMP library")
        known = subprocess.run(["otool", "-l", library], capture_output=True, text=True, check=True)
        if FOLDER not in known.stdout:
            subprocess.run(["install_name_tool", "-add_rpath", FOLDER, library], check=True)
            subprocess.run(["codesign", "--force", "--sign", "-", library], check=True)
        subprocess.run([sys.executable, "-c", "import lightgbm"], check=True)
    except (OSError, subprocess.CalledProcessError) as error:
        print(f"link-openmp: {error}", file=sys.stderr)
        return 1
    print("LightGBM loads")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Write down which planner made which orders, from which data. A record is never changed."""

import hashlib
import json
import os
from collections.abc import Mapping
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any

import numpy as np

from shelffog.log import ShopLog


def fingerprint(log: ShopLog) -> str:
    """The same for two logs only if all they hold is the same."""
    found = hashlib.sha256(repr((type(log).__name__, log.rows, log.start, log.every)).encode())
    for field in fields(log):
        part = getattr(log, field.name)
        if isinstance(part, np.ndarray):
            found.update(repr((field.name, part.dtype.str, part.shape)).encode())
            found.update(part.tobytes())
    return found.hexdigest()


def write_whole(path: Path, text: str) -> None:
    """Write a file so that a reader finds all of it or none, even after a crash."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f"{path.name}.{os.getpid()}.part")
    part.write_text(text, encoding="utf-8")
    part.replace(path)


@dataclass(frozen=True)
class Version:
    """``planner`` is a name in the roster. ``data`` and ``log`` are hashes, ``commit`` is Git's."""

    planner: str
    data: str
    log: str
    settings: Mapping[str, Any]
    commit: str

    @property
    def text(self) -> str:
        return json.dumps(asdict(self), sort_keys=True, indent=1) + "\n"

    @property
    def id(self) -> str:
        return hashlib.sha256(self.text.encode()).hexdigest()[:16]


class Registry:
    """One file per version, named by its content."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def save(self, version: Version) -> str:
        """Write the version down and return its id. Saving it again changes nothing."""
        path = self.folder / f"{version.id}.json"
        if not path.exists():
            write_whole(path, version.text)
        elif path.read_text(encoding="utf-8") != version.text:
            raise ValueError(f"{path.name} was changed after it was saved")
        return version.id

    def load(self, version_id: str) -> Version:
        found = Version(**json.loads((self.folder / f"{version_id}.json").read_text("utf-8")))
        if found.id != version_id:
            raise ValueError(f"{version_id}.json was changed after it was saved")
        return found

"""One JSON line for everything that happens, so you can see why a run ended the way it did."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any


class Trace:
    def __init__(self, file: Path | None = None, show: Callable[[str], None] | None = None):
        self.file, self.show, self.events = file, show, []
        if file:
            file.parent.mkdir(parents=True, exist_ok=True)

    def add(self, kind: str, line: str = "", **data: Any) -> None:
        event = {"at": round(time.time(), 3), "kind": kind, **data}
        self.events.append(event)
        if self.file:
            with self.file.open("a") as f:
                f.write(json.dumps(event, ensure_ascii=False) + "\n")
        if self.show and line:
            self.show(line)

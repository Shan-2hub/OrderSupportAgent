from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any


class JsonlTracer:
    def __init__(self, path: str | Path = "traces/order_support.jsonl") -> None:
        self.path = Path(path)

    def emit(self, event: str, **fields: Any) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        record = {"ts": time.time(), "event": event, **fields}
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False, sort_keys=True, default=str) + "\n")

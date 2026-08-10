"""Idempotency keys for gate enforce / audit writes."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any


class IdempotencyConflict(RuntimeError):
    pass


class IdempotencyStore:
    """Filesystem-backed idempotency records (pilot-scale)."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        safe = "".join(ch if ch.isalnum() or ch in "-._" else "_" for ch in key)[:180]
        return self.root / f"{safe}.json"

    def begin(self, key: str, *, payload_hash: str) -> None:
        path = self._path(key)
        if path.exists():
            prev = json.loads(path.read_text(encoding="utf-8"))
            if prev.get("payload_hash") != payload_hash:
                raise IdempotencyConflict(
                    f"idempotency key {key!r} reused with different payload"
                )
            return
        path.write_text(
            json.dumps(
                {
                    "key": key,
                    "payload_hash": payload_hash,
                    "status": "started",
                    "started_at": time.time(),
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

    def complete(self, key: str, *, result: dict[str, Any]) -> None:
        path = self._path(key)
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"key": key}
        data["status"] = "completed"
        data["completed_at"] = time.time()
        data["result"] = result
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    def get(self, key: str) -> dict[str, Any] | None:
        path = self._path(key)
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

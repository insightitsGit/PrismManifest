"""Human-in-the-loop escalation queue for PASS_WITH_HUMAN manifests."""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from prismmanifest.schema import GateStatus, ParameterManifest


@dataclass
class EscalationRecord:
    escalation_id: str
    reason: str
    manifest: dict[str, Any]
    created_at_unix: int
    status: str = "pending"  # pending | approved | rejected
    reviewer_note: str = ""
    decided_at_unix: int = 0


class EscalationQueue:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._path = self.root / "queue.jsonl"

    def enqueue(self, manifest: ParameterManifest, *, reason: str) -> EscalationRecord:
        if manifest.gate is not GateStatus.PASS_WITH_HUMAN:
            raise ValueError("only PASS_WITH_HUMAN manifests enter the escalation queue")
        esc_id = f"esc-{manifest.attestation.signature_base64[:16] or int(time.time())}"
        rec = EscalationRecord(
            escalation_id=esc_id,
            reason=reason,
            manifest=manifest.to_dict(),
            created_at_unix=int(time.time()),
        )
        with self._path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(asdict(rec)) + "\n")
        return rec

    def list_pending(self) -> list[EscalationRecord]:
        return [r for r in self._all() if r.status == "pending"]

    def decide(self, escalation_id: str, *, approve: bool, note: str = "") -> EscalationRecord:
        rows = self._all()
        found = None
        for r in rows:
            if r.escalation_id == escalation_id:
                r.status = "approved" if approve else "rejected"
                r.reviewer_note = note
                r.decided_at_unix = int(time.time())
                found = r
        if found is None:
            raise KeyError(escalation_id)
        self._path.write_text(
            "\n".join(json.dumps(asdict(r)) for r in rows) + ("\n" if rows else ""),
            encoding="utf-8",
        )
        return found

    def _all(self) -> list[EscalationRecord]:
        if not self._path.exists():
            return []
        out = []
        for line in self._path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                out.append(EscalationRecord(**json.loads(line)))
        return out

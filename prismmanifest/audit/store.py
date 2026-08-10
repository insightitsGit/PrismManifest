"""Immutable audit log for ParameterManifests + calculation receipts."""

from __future__ import annotations

import json
import hashlib
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from prismmanifest.binary_codec import encode_manifest
from prismmanifest.schema import ParameterManifest


@dataclass
class AuditRecord:
    receipt_id: str
    manifest: dict[str, Any]
    manifest_sha256: str
    flatbuffer_sha256: str
    source_corpus_sha256: str
    result_receipt: dict[str, Any] = field(default_factory=dict)
    package_id: str = ""


class AuditStore:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._index = self.root / "index.jsonl"

    def persist(
        self,
        manifest: ParameterManifest,
        *,
        source_corpus: str,
        result_receipt: dict[str, Any] | None = None,
        package_id: str = "",
    ) -> AuditRecord:
        fb = encode_manifest(manifest)
        payload = manifest.to_dict()
        receipt_id = hashlib.sha256(fb + source_corpus.encode("utf-8")).hexdigest()[:32]
        record = AuditRecord(
            receipt_id=receipt_id,
            manifest=payload,
            manifest_sha256=hashlib.sha256(
                json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest(),
            flatbuffer_sha256=hashlib.sha256(fb).hexdigest(),
            source_corpus_sha256=hashlib.sha256(source_corpus.encode("utf-8")).hexdigest(),
            result_receipt=result_receipt or {},
            package_id=package_id,
        )
        # Write-once object
        path = self.root / f"{receipt_id}.json"
        if path.exists():
            raise FileExistsError(f"audit record already exists: {receipt_id}")
        path.write_text(json.dumps(asdict(record), indent=2, sort_keys=True) + "\n", encoding="utf-8")
        # Also store flatbuffer bytes
        (self.root / f"{receipt_id}.fbs").write_bytes(fb)
        (self.root / f"{receipt_id}.corpus.txt").write_text(source_corpus, encoding="utf-8")
        with self._index.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"receipt_id": receipt_id, "package_id": package_id}) + "\n")
        return record

    def load(self, receipt_id: str) -> AuditRecord:
        data = json.loads((self.root / f"{receipt_id}.json").read_text(encoding="utf-8"))
        return AuditRecord(**data)

    def list_ids(self) -> list[str]:
        if not self._index.exists():
            return []
        ids = []
        for line in self._index.read_text(encoding="utf-8").splitlines():
            if line.strip():
                ids.append(json.loads(line)["receipt_id"])
        return ids

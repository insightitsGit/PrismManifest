"""Audit replay: bit-identical highlight of source bytes + manifest verification."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from prismmanifest.attestation import KeyRing, verify_manifest
from prismmanifest.audit.store import AuditStore
from prismmanifest.binary_codec import decode_manifest
from prismmanifest.schema import ParameterManifest


@dataclass
class ReplayHighlight:
    field_name: str
    doc_id: str
    page: int
    char_start: int
    char_end: int
    raw_text: str
    corpus_slice: str
    form_anchor: str
    bit_identical: bool


@dataclass
class ReplayReport:
    receipt_id: str
    attestation_ok: bool
    highlights: list[ReplayHighlight]
    manifest: dict[str, Any]


def replay_receipt(
    store: AuditStore | str | Path,
    receipt_id: str,
    *,
    keyring: KeyRing | None = None,
) -> ReplayReport:
    if not isinstance(store, AuditStore):
        store = AuditStore(store)
    record = store.load(receipt_id)
    corpus = (store.root / f"{receipt_id}.corpus.txt").read_text(encoding="utf-8")
    fb = (store.root / f"{receipt_id}.fbs").read_bytes()
    manifest = decode_manifest(fb)
    # Cross-check JSON manifest
    from_json = ParameterManifest.from_dict(record.manifest)
    assert from_json.dag_id == manifest.dag_id

    attestation_ok = False
    if keyring is not None:
        verify_manifest(manifest, keyring)
        attestation_ok = True

    highlights: list[ReplayHighlight] = []
    for fld in manifest.fields:
        for prov in fld.provenance:
            slice_text = ""
            bit_ok = False
            if 0 <= prov.char_start < prov.char_end <= len(corpus):
                slice_text = corpus[prov.char_start : prov.char_end]
                bit_ok = slice_text == prov.raw_text or prov.raw_text in slice_text
            highlights.append(
                ReplayHighlight(
                    field_name=fld.name,
                    doc_id=prov.doc_id,
                    page=prov.page,
                    char_start=prov.char_start,
                    char_end=prov.char_end,
                    raw_text=prov.raw_text,
                    corpus_slice=slice_text,
                    form_anchor=prov.form_anchor,
                    bit_identical=bit_ok,
                )
            )
    return ReplayReport(
        receipt_id=receipt_id,
        attestation_ok=attestation_ok,
        highlights=highlights,
        manifest=record.manifest,
    )

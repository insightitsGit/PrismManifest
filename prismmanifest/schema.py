"""Parameter Manifest contract models (FlatBuffers-aligned, schema_version 2.2.0)."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any

SCHEMA_VERSION = "2.2.0"


class GateStatus(str, Enum):
    REFUSE = "REFUSE"
    PASS_WITH_HUMAN = "PASS_WITH_HUMAN"
    PASS = "PASS"

    def to_fbs_byte(self) -> int:
        return {
            GateStatus.REFUSE: 0,
            GateStatus.PASS_WITH_HUMAN: 1,
            GateStatus.PASS: 2,
        }[self]

    @classmethod
    def from_fbs_byte(cls, value: int) -> GateStatus:
        mapping = {
            0: cls.REFUSE,
            1: cls.PASS_WITH_HUMAN,
            2: cls.PASS,
        }
        try:
            return mapping[value]
        except KeyError as exc:
            raise ValueError(f"unknown GateStatus byte: {value}") from exc


@dataclass(slots=True)
class DocumentVersionTree:
    is_amended_return: bool = False
    amendment_sequence: int = 0
    root_form_type: str = ""
    superseded_doc_ids: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        return {
            "is_amended_return": self.is_amended_return,
            "amendment_sequence": int(self.amendment_sequence),
            "root_form_type": self.root_form_type,
            "superseded_doc_ids": list(self.superseded_doc_ids),
        }

    @classmethod
    def from_mapping(cls, data: dict | None) -> DocumentVersionTree:
        if not data:
            return cls()
        return cls(
            is_amended_return=bool(data.get("is_amended_return", False)),
            amendment_sequence=int(data.get("amendment_sequence") or 0),
            root_form_type=str(data.get("root_form_type") or ""),
            superseded_doc_ids=tuple(data.get("superseded_doc_ids") or ()),
        )


@dataclass(slots=True)
class ProvenanceSpan:
    doc_id: str
    page: int
    form_anchor: str
    tax_year: int
    char_start: int
    char_end: int
    raw_text: str
    ocr_confidence: float
    document_version_tree: DocumentVersionTree = field(default_factory=DocumentVersionTree)


@dataclass(slots=True)
class VerifyFlags:
    span_match: bool = False
    anchor_match: bool = False
    digit_match: bool = False
    dual_ocr_consensus: bool = False
    rule_ok: bool = False


@dataclass(slots=True)
class FieldClaim:
    name: str
    value_fixed: str
    value_fixed_micro: int
    unit: str
    digit_fingerprint: str
    provenance: list[ProvenanceSpan] = field(default_factory=list)
    method_votes: list[str] = field(default_factory=list)
    verify: VerifyFlags = field(default_factory=VerifyFlags)


@dataclass(slots=True)
class QuorumProof:
    required_votes: int
    obtained_votes: int
    disagreements: list[str] = field(default_factory=list)


@dataclass(slots=True)
class Attestation:
    algorithm: str = "Ed25519"
    key_id: str = ""
    signature_base64: str = ""
    signed_at_unix: int = 0


@dataclass(slots=True)
class ParameterManifest:
    dag_id: str
    dag_compatibility_hash: str
    fields: list[FieldClaim]
    quorum: QuorumProof
    gate: GateStatus
    attestation: Attestation = field(default_factory=Attestation)
    schema_version: str = SCHEMA_VERSION

    def signing_payload(self) -> dict[str, Any]:
        """Canonical dict used for Ed25519 signing (attestation signature excluded)."""
        return {
            "schema_version": self.schema_version,
            "dag_id": self.dag_id,
            "dag_compatibility_hash": self.dag_compatibility_hash,
            "fields": [_field_to_dict(f, include_version_tree=False) for f in self.fields],
            "quorum": {
                "required_votes": self.quorum.required_votes,
                "obtained_votes": self.quorum.obtained_votes,
                "disagreements": list(self.quorum.disagreements),
            },
            "gate": self.gate.value,
        }

    def to_dict(self) -> dict[str, Any]:
        payload = {
            "schema_version": self.schema_version,
            "dag_id": self.dag_id,
            "dag_compatibility_hash": self.dag_compatibility_hash,
            "fields": [_field_to_dict(f, include_version_tree=True) for f in self.fields],
            "quorum": {
                "required_votes": self.quorum.required_votes,
                "obtained_votes": self.quorum.obtained_votes,
                "disagreements": list(self.quorum.disagreements),
            },
            "gate": self.gate.value,
            "attestation": {
                "algorithm": self.attestation.algorithm,
                "key_id": self.attestation.key_id,
                "signature_base64": self.attestation.signature_base64,
                "signed_at_unix": self.attestation.signed_at_unix,
            },
        }
        return payload

    def to_json(self, *, indent: int | None = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent, sort_keys=True, separators=(",", ":"))

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ParameterManifest:
        att = data.get("attestation") or {}
        quorum = data["quorum"]
        fields = [_field_from_dict(f) for f in data["fields"]]
        return cls(
            schema_version=data.get("schema_version", SCHEMA_VERSION),
            dag_id=data["dag_id"],
            dag_compatibility_hash=data["dag_compatibility_hash"],
            fields=fields,
            quorum=QuorumProof(
                required_votes=int(quorum["required_votes"]),
                obtained_votes=int(quorum["obtained_votes"]),
                disagreements=list(quorum.get("disagreements") or []),
            ),
            gate=GateStatus(data["gate"]),
            attestation=Attestation(
                algorithm=att.get("algorithm", "Ed25519"),
                key_id=att.get("key_id", ""),
                signature_base64=att.get("signature_base64", ""),
                signed_at_unix=int(att.get("signed_at_unix") or 0),
            ),
        )


def _field_to_dict(claim: FieldClaim, *, include_version_tree: bool = True) -> dict[str, Any]:
    provenance = []
    for p in claim.provenance:
        row = {
            "doc_id": p.doc_id,
            "page": p.page,
            "form_anchor": p.form_anchor,
            "tax_year": p.tax_year,
            "char_start": p.char_start,
            "char_end": p.char_end,
            "raw_text": p.raw_text,
            # Stable JSON number for signing / FlatBuffer float64 round-trip.
            "ocr_confidence": round(float(p.ocr_confidence), 6),
        }
        if include_version_tree:
            row["document_version_tree"] = p.document_version_tree.to_dict()
        provenance.append(row)
    return {
        "name": claim.name,
        "value_fixed": claim.value_fixed,
        "value_fixed_micro": claim.value_fixed_micro,
        "unit": claim.unit,
        "digit_fingerprint": claim.digit_fingerprint,
        "method_votes": list(claim.method_votes),
        "provenance": provenance,
        "verify": asdict(claim.verify),
    }


def _field_from_dict(data: dict[str, Any]) -> FieldClaim:
    verify = data.get("verify") or {}
    provenance = []
    for p in data.get("provenance") or []:
        tree_data = p.get("document_version_tree")
        if tree_data is None and (
            "is_amended_return" in p or "amendment_sequence" in p
        ):
            tree_data = {
                "is_amended_return": p.get("is_amended_return", False),
                "amendment_sequence": p.get("amendment_sequence", 0),
                "root_form_type": p.get("root_form_type", ""),
                "superseded_doc_ids": p.get("superseded_doc_ids") or [],
            }
        provenance.append(
            ProvenanceSpan(
                doc_id=p["doc_id"],
                page=int(p["page"]),
                form_anchor=p["form_anchor"],
                tax_year=int(p["tax_year"]),
                char_start=int(p["char_start"]),
                char_end=int(p["char_end"]),
                raw_text=p["raw_text"],
                ocr_confidence=float(p["ocr_confidence"]),
                document_version_tree=DocumentVersionTree.from_mapping(tree_data),
            )
        )
    return FieldClaim(
        name=data["name"],
        value_fixed=data["value_fixed"],
        value_fixed_micro=int(data["value_fixed_micro"]),
        unit=data["unit"],
        digit_fingerprint=data["digit_fingerprint"],
        method_votes=list(data.get("method_votes") or []),
        provenance=provenance,
        verify=VerifyFlags(
            span_match=bool(verify.get("span_match", False)),
            anchor_match=bool(verify.get("anchor_match", False)),
            digit_match=bool(verify.get("digit_match", False)),
            dual_ocr_consensus=bool(verify.get("dual_ocr_consensus", False)),
            rule_ok=bool(verify.get("rule_ok", False)),
        ),
    )

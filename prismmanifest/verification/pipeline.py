"""End-to-end PrismManifest verification pipeline → signed ParameterManifest."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from prismmanifest.anchors.parser import FormLayoutAnchorParser
from prismmanifest.attestation import KeyRing, sign_manifest
from prismmanifest.keys.protocol import SigningBackend
from prismmanifest.audit.escalation import EscalationQueue, EscalationRecord
from prismmanifest.ingest.dual_ocr import DualOcrIngestor
from prismmanifest.ingest.evidence import EvidenceIndex
from prismmanifest.quorum import IMMATERIAL_DISAGREEMENT_MICRO, OCR_CONFIDENCE_FLOOR, max_disagreement_micro
from prismmanifest.schema import (
    FieldClaim,
    GateStatus,
    ParameterManifest,
    ProvenanceSpan,
    QuorumProof,
    VerifyFlags,
)
from prismmanifest.spans.pointers import SpanPointerExtraction
from prismmanifest.spans.resolver import ResolvedField, SpanGroundedResolver, SpanResolveError
from prismmanifest.verification.plausibility import PlausibilitySubDAG


@dataclass
class PipelineResult:
    manifest: ParameterManifest
    evidence: EvidenceIndex
    gate: GateStatus
    details: dict[str, Any] = field(default_factory=dict)
    escalation: EscalationRecord | None = None


class PrismManifestPipeline:
    """Group 2 ingest → Group 4b/4c verification → Group 4d attestation."""

    def __init__(
        self,
        keyring: KeyRing | SigningBackend,
        *,
        ingestor: DualOcrIngestor | None = None,
        anchor_parser: FormLayoutAnchorParser | None = None,
        plausibility: PlausibilitySubDAG | None = None,
        dag_id: str = "capital_gains_v3",
        dag_compatibility_hash: str = "a" * 64,
        escalation_queue: EscalationQueue | None = None,
        auto_escalate: bool = True,
    ) -> None:
        self.keyring = keyring
        self.ingestor = ingestor or DualOcrIngestor()
        self.anchor_parser = anchor_parser or FormLayoutAnchorParser()
        self.plausibility = plausibility or PlausibilitySubDAG()
        self.dag_id = dag_id
        self.dag_compatibility_hash = dag_compatibility_hash
        self.escalation_queue = escalation_queue
        self.auto_escalate = auto_escalate

    def run_on_pages(
        self,
        *,
        doc_id: str,
        pages: list[str],
        extraction: SpanPointerExtraction | dict[str, Any],
        form_type: str = "IRS_FORM_1040",
        tax_year: int = 2024,
        candidate_values_by_field: dict[str, list] | None = None,
        engine_b_noise: float = 0.0,
    ) -> PipelineResult:
        evidence = self.ingestor.ingest_text_package(
            doc_id=doc_id,
            pages=pages,
            form_type=form_type,
            tax_year=tax_year,
            engine_b_noise=engine_b_noise,
        )
        self.anchor_parser.assign_anchors(evidence)
        return self.run_on_evidence(
            evidence=evidence,
            extraction=extraction,
            candidate_values_by_field=candidate_values_by_field,
        )

    def run_on_evidence(
        self,
        *,
        evidence: EvidenceIndex,
        extraction: SpanPointerExtraction | dict[str, Any],
        candidate_values_by_field: dict[str, list] | None = None,
    ) -> PipelineResult:
        if isinstance(extraction, dict):
            extraction = SpanPointerExtraction.from_tool_args(extraction)

        resolver = SpanGroundedResolver(evidence, anchor_parser=self.anchor_parser)
        resolved: list[ResolvedField] = []
        resolve_errors: list[str] = []
        for name, pointer in extraction.fields.items():
            try:
                resolved.append(resolver.resolve(name, pointer))
            except SpanResolveError as exc:
                resolve_errors.append(str(exc))

        fields_micro = {r.name: r.value_fixed_micro for r in resolved}
        plaus = self.plausibility.evaluate(fields_micro)

        ocr_conf = min((r.span.ocr_confidence for r in resolved), default=0.0)
        dual_ok = all(r.span.dual_ocr_consensus for r in resolved) if resolved else False
        anchors_ok = all(r.anchor_match for r in resolved) if resolved else False
        span_ok = len(resolve_errors) == 0 and len(resolved) == len(extraction.fields)

        candidate_values_by_field = candidate_values_by_field or {}
        max_dis_micro = 0
        disagreements: list[str] = []
        for r in resolved:
            cands = list(candidate_values_by_field.get(r.name, []))
            cands.append(r.value_fixed)
            dis = max_disagreement_micro(cands) if len(cands) > 1 else 0
            max_dis_micro = max(max_dis_micro, dis)
            if dis > 0:
                disagreements.append(f"{r.name}:{dis}")

        effective_ocr = ocr_conf if dual_ok else min(ocr_conf, 0.5)
        gate = self._decide(
            max_dis_micro,
            effective_ocr,
            span_ok,
            anchors_ok,
            plaus.ok,
        )

        claims = [self._to_field_claim(r) for r in resolved]
        votes = max(1, len(resolved))
        manifest = ParameterManifest(
            dag_id=self.dag_id,
            dag_compatibility_hash=self.dag_compatibility_hash,
            fields=claims,
            quorum=QuorumProof(
                required_votes=1,
                obtained_votes=votes,
                disagreements=disagreements,
            ),
            gate=gate,
        )
        sign_manifest(manifest, self.keyring)
        escalation: EscalationRecord | None = None
        if (
            self.auto_escalate
            and self.escalation_queue is not None
            and gate is GateStatus.PASS_WITH_HUMAN
        ):
            reason_parts = []
            if max_dis_micro > 0:
                reason_parts.append(f"immaterial_disagreement_micro={max_dis_micro}")
            if effective_ocr < OCR_CONFIDENCE_FLOOR:
                reason_parts.append(f"ocr_below_floor={effective_ocr}")
            if not anchors_ok:
                reason_parts.append("anchors_unverified")
            if disagreements:
                reason_parts.append("disagreements=" + ",".join(disagreements))
            escalation = self.escalation_queue.enqueue(
                manifest,
                reason="; ".join(reason_parts) or "PASS_WITH_HUMAN",
            )
        return PipelineResult(
            manifest=manifest,
            evidence=evidence,
            gate=gate,
            escalation=escalation,
            details={
                "resolve_errors": resolve_errors,
                "plausibility": plaus.failures,
                "ocr_confidence": effective_ocr,
                "dual_ocr_consensus": dual_ok,
                "anchors_verified": anchors_ok,
                "max_disagreement_micro": max_dis_micro,
                "escalation_id": escalation.escalation_id if escalation else None,
            },
        )

    @staticmethod
    def _decide(
        disagreement_micro: int,
        ocr_confidence: float,
        span_grounded: bool,
        anchors_verified: bool,
        plausibility_ok: bool,
    ) -> GateStatus:
        if not span_grounded or not plausibility_ok:
            return GateStatus.REFUSE
        if disagreement_micro > IMMATERIAL_DISAGREEMENT_MICRO:
            return GateStatus.REFUSE
        if (
            disagreement_micro > 0
            or ocr_confidence < OCR_CONFIDENCE_FLOOR
            or not anchors_verified
        ):
            return GateStatus.PASS_WITH_HUMAN
        return GateStatus.PASS

    @staticmethod
    def _to_field_claim(r: ResolvedField) -> FieldClaim:
        s = r.span
        return FieldClaim(
            name=r.name,
            value_fixed=r.value_fixed,
            value_fixed_micro=r.value_fixed_micro,
            unit="USD",
            digit_fingerprint=r.digit_fingerprint,
            provenance=[
                ProvenanceSpan(
                    doc_id=s.doc_id,
                    page=s.page,
                    form_anchor=f"{s.form_type}, {s.line_item}",
                    tax_year=s.tax_year,
                    char_start=s.char_start,
                    char_end=s.char_end,
                    raw_text=s.raw_text,
                    ocr_confidence=round(float(s.ocr_confidence), 6),
                )
            ],
            method_votes=["span_resolver", "layout_parser", "dual_ocr"],
            verify=VerifyFlags(
                span_match=r.span_match,
                anchor_match=r.anchor_match,
                digit_match=r.digit_match,
                dual_ocr_consensus=s.dual_ocr_consensus,
                rule_ok=True,
            ),
        )

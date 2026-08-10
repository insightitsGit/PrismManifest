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
from prismmanifest.ops.metrics import get_metrics
from prismmanifest.policy import strict_anchors_enabled, strict_span_slice_enabled
from prismmanifest.quorum import (
    OCR_CONFIDENCE_FLOOR,
    QuorumInputs,
    decide_gate_status,
    max_disagreement_micro,
)
from prismmanifest.anchors.temporal import span_version_tree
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
        strict_anchors: bool | None = None,
        strict_span_slice: bool | None = None,
    ) -> None:
        self.keyring = keyring
        self.ingestor = ingestor or DualOcrIngestor()
        self.anchor_parser = anchor_parser or FormLayoutAnchorParser()
        self.plausibility = plausibility or PlausibilitySubDAG()
        self.dag_id = dag_id
        self.dag_compatibility_hash = dag_compatibility_hash
        self.escalation_queue = escalation_queue
        self.auto_escalate = auto_escalate
        self.strict_anchors = strict_anchors
        self.strict_span_slice = strict_span_slice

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

        evidence.apply_temporal_supersession()

        use_strict_anchors = strict_anchors_enabled(override=self.strict_anchors)
        use_strict_slice = strict_span_slice_enabled(override=self.strict_span_slice)

        resolver = SpanGroundedResolver(
            evidence,
            anchor_parser=self.anchor_parser,
            strict_span_slice=use_strict_slice,
        )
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
        from prismmanifest.ops.metrics_server import record_ocr_confidence

        for r in resolved:
            record_ocr_confidence(r.span.ocr_confidence)
        dual_ok = all(r.span.dual_ocr_consensus for r in resolved) if resolved else False
        anchors_ok = all(r.anchor_match for r in resolved) if resolved else False
        soft_fields = [r.name for r in resolved if r.corpus_slice_soft]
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
        form_type_label = next(
            (r.span.form_type for r in resolved if r.span.form_type),
            None,
        )
        gate = decide_gate_status(
            QuorumInputs(
                candidate_values=[r.value_fixed for r in resolved] or ["0"],
                ocr_confidence=effective_ocr,
                span_grounded=span_ok,
                anchors_verified=anchors_ok,
                plausibility_ok=plaus.ok,
                corpus_slice_soft=bool(soft_fields),
            ),
            strict_anchors=use_strict_anchors,
            disagreement_micro=max_dis_micro,
            dag_id=self.dag_id,
            form_type=form_type_label,
        )

        metrics = get_metrics()
        metrics.incr("pipeline.runs")
        # Pipeline-scoped series (decide_gate_status already emits gate.*).
        metrics.incr(f"pipeline.gate.{gate.value.lower()}")
        unverified_fields: list[dict[str, Any]] = []
        for r in resolved:
            if r.anchor_match:
                continue
            field_type = r.span.line_item or r.name
            form_type = r.span.form_type or "unknown"
            unverified_fields.append(
                {
                    "field": r.name,
                    "field_type": field_type,
                    "form_type": form_type,
                    "tax_year": r.span.tax_year,
                }
            )
            metrics.incr("anchors_unverified")
            metrics.incr(f"anchors_unverified_field:{r.name}")
            metrics.incr(f"anchors_unverified_type:{form_type}:{field_type}")
            metrics.incr(f"gate.anchors_unverified.field:{r.name}")
            metrics.incr(f"gate.anchors_unverified.type:{form_type}:{field_type}")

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
        if gate is GateStatus.PASS_WITH_HUMAN:
            if self.auto_escalate and self.escalation_queue is not None:
                reason_parts = []
                if max_dis_micro > 0:
                    reason_parts.append(f"immaterial_disagreement_micro={max_dis_micro}")
                if effective_ocr < OCR_CONFIDENCE_FLOOR:
                    reason_parts.append(f"ocr_below_floor={effective_ocr}")
                if not anchors_ok:
                    reason_parts.append("anchors_unverified")
                if soft_fields:
                    reason_parts.append("corpus_slice_soft=" + ",".join(soft_fields))
                if disagreements:
                    reason_parts.append("disagreements=" + ",".join(disagreements))
                escalation = self.escalation_queue.enqueue(
                    manifest,
                    reason="; ".join(reason_parts) or "PASS_WITH_HUMAN",
                )
                self.escalation_queue.refresh_metrics()
            else:
                # Operational blind spot: PWH with no queue attached.
                metrics.incr("escalation.missing_queue")
                metrics.incr("pass_with_human_unqueued")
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
                "anchors_unverified_fields": unverified_fields,
                "corpus_slice_soft_fields": soft_fields,
                "max_disagreement_micro": max_dis_micro,
                "strict_anchors": use_strict_anchors,
                "strict_span_slice": use_strict_slice,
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
        *,
        corpus_slice_soft: bool = False,
        strict_anchors: bool = False,
    ) -> GateStatus:
        """Package-level decide (kept for callers/tests that pass micro directly)."""
        return decide_gate_status(
            QuorumInputs(
                candidate_values=["0"],
                ocr_confidence=ocr_confidence,
                span_grounded=span_grounded,
                anchors_verified=anchors_verified,
                plausibility_ok=plausibility_ok,
                corpus_slice_soft=corpus_slice_soft,
            ),
            strict_anchors=strict_anchors,
            disagreement_micro=disagreement_micro,
        )

    @staticmethod
    def _to_field_claim(r: ResolvedField) -> FieldClaim:
        s = r.span
        tree = span_version_tree(s)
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
                    document_version_tree=tree,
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

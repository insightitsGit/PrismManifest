"""Group 4a Intent Router — dispatch document packages to ingest + extractors."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable

from prismmanifest.ingest.dual_ocr import DualOcrIngestor
from prismmanifest.ingest.evidence import EvidenceIndex
from prismmanifest.spans.pointers import SpanPointer, SpanPointerExtraction


class WorkKind(str, Enum):
    EVIDENCE_INGEST = "evidence_ingest"
    EXTRACTOR = "extractor"


@dataclass(slots=True)
class DocumentPackage:
    """Inbound package for Group 4a routing."""

    doc_id: str
    pages: list[str]
    form_type: str = "IRS_FORM_1040"
    tax_year: int = 2024
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class IngestJob:
    kind: WorkKind
    package: DocumentPackage
    engine_b_noise: float = 0.0


@dataclass(slots=True)
class ExtractorJob:
    kind: WorkKind
    package: DocumentPackage
    """Optional prior evidence; router may attach after ingest completes."""
    evidence: EvidenceIndex | None = None
    hint_fields: list[str] = field(default_factory=lambda: ["agi_usd"])


@dataclass(slots=True)
class RoutedWork:
    ingest: IngestJob
    extractor: ExtractorJob


@dataclass(slots=True)
class RouterResult:
    evidence: EvidenceIndex
    extraction: SpanPointerExtraction
    work: RoutedWork


ExtractorFn = Callable[[DocumentPackage, EvidenceIndex], SpanPointerExtraction]


def default_span_extractor(package: DocumentPackage, evidence: EvidenceIndex) -> SpanPointerExtraction:
    """
    Baseline extractor: bind critical money fields to consensus spans by anchor.
    """
    fields: dict[str, SpanPointer] = {}
    agi_hits = evidence.find_by_anchor(package.form_type, package.tax_year, "Line_11_AGI")
    if not agi_hits:
        agi_hits = [s for s in evidence.spans if s.line_item == "Line_11_AGI"]
    if agi_hits:
        s = agi_hits[0]
        fields["agi_usd"] = SpanPointer(
            span_id=s.span_id,
            expected_anchor=f"{package.form_type}|{package.tax_year}|Line_11_AGI",
            expected_tax_year=package.tax_year,
        )
    return SpanPointerExtraction(fields=fields)


class IntentRouter:
    """
    Thin Group 4a router: document package → ingest job + extractor job.

    Architecture: 4a → 4b (extractors) / Group 2 (evidence ingest).
    """

    def __init__(
        self,
        *,
        ingestor: DualOcrIngestor | None = None,
        extractor: ExtractorFn | None = None,
    ) -> None:
        self.ingestor = ingestor or DualOcrIngestor()
        self.extractor = extractor or default_span_extractor

    def plan(self, package: DocumentPackage, *, engine_b_noise: float = 0.0) -> RoutedWork:
        ingest = IngestJob(
            kind=WorkKind.EVIDENCE_INGEST,
            package=package,
            engine_b_noise=engine_b_noise,
        )
        extractor = ExtractorJob(kind=WorkKind.EXTRACTOR, package=package)
        return RoutedWork(ingest=ingest, extractor=extractor)

    def run(
        self,
        package: DocumentPackage,
        *,
        engine_b_noise: float = 0.0,
    ) -> RouterResult:
        work = self.plan(package, engine_b_noise=engine_b_noise)
        evidence = self.ingestor.ingest_text_package(
            doc_id=package.doc_id,
            pages=package.pages,
            form_type=package.form_type,
            tax_year=package.tax_year,
            engine_b_noise=work.ingest.engine_b_noise,
        )
        work.extractor.evidence = evidence
        extraction = self.extractor(package, evidence)
        return RouterResult(evidence=evidence, extraction=extraction, work=work)

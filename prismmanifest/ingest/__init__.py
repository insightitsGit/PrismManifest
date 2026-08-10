"""Dual-OCR ingest & evidence indexing (Phase 1)."""

from prismmanifest.ingest.dual_ocr import DualOcrIngestor, IngestEngineResult
from prismmanifest.ingest.evidence import EvidenceIndex, EvidenceSpan

__all__ = [
    "DualOcrIngestor",
    "EvidenceIndex",
    "EvidenceSpan",
    "IngestEngineResult",
]

"""Dual-OCR ingest & evidence indexing (Phase 1)."""

from paramgate.ingest.dual_ocr import DualOcrIngestor, IngestEngineResult
from paramgate.ingest.evidence import EvidenceIndex, EvidenceSpan

__all__ = [
    "DualOcrIngestor",
    "EvidenceIndex",
    "EvidenceSpan",
    "IngestEngineResult",
]

"""Dual-OCR ingest & evidence indexing (Phase 1)."""

from prismmanifest.ingest.dual_ocr import DualOcrIngestor, IngestEngineResult
from prismmanifest.ingest.evidence import EvidenceIndex, EvidenceSpan
from prismmanifest.ingest.brokerage_table import BrokerageTableIngestor, reconstruct_table_from_boxes

__all__ = [
    "BrokerageTableIngestor",
    "DualOcrIngestor",
    "EvidenceIndex",
    "EvidenceSpan",
    "IngestEngineResult",
    "reconstruct_table_from_boxes",
]

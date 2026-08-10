"""Gemini-backed Pattern B extractor: document + evidence catalog → span pointers."""

from __future__ import annotations

import json
from typing import Any

from prismmanifest.ingest.evidence import EvidenceIndex
from prismmanifest.llm.gemini import GeminiClient
from prismmanifest.router.intent import DocumentPackage
from prismmanifest.spans.pointers import SpanPointer, SpanPointerExtraction

SYSTEM = (
    "You are a PrismManifest span extractor. "
    "You MUST bind money fields to evidence span_id values only. "
    "Never invent amounts. Never return generative numbers as field values. "
    "Respond with JSON only."
)


def evidence_catalog(evidence: EvidenceIndex, *, max_spans: int = 40) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for s in evidence.spans[:max_spans]:
        rows.append(
            {
                "span_id": s.span_id,
                "raw_text": s.raw_text,
                "line_item": s.line_item,
                "label_left": s.label_left,
                "tax_year": s.tax_year,
                "form_type": s.form_type,
                "page": s.page,
            }
        )
    return rows


class GeminiSpanExtractor:
    """Callable extractor compatible with IntentRouter.extractor."""

    def __init__(
        self,
        client: GeminiClient,
        *,
        field_names: list[str] | None = None,
        user_request: str = "Extract adjusted gross income (AGI) for the requested tax year.",
    ) -> None:
        self.client = client
        self.field_names = field_names or ["agi_usd"]
        self.user_request = user_request

    def __call__(self, package: DocumentPackage, evidence: EvidenceIndex) -> SpanPointerExtraction:
        catalog = evidence_catalog(evidence)
        valid_ids = {s.span_id for s in evidence.spans}
        prompt = (
            f"Document id: {package.doc_id}\n"
            f"Form type: {package.form_type}\n"
            f"Tax year: {package.tax_year}\n"
            f"User request: {self.user_request}\n\n"
            f"Document text:\n{chr(10).join(package.pages)}\n\n"
            f"Evidence catalog (ONLY these span_ids are valid):\n"
            f"{json.dumps(catalog, indent=2)}\n\n"
            f"Return JSON object mapping each of these fields to a span pointer:\n"
            f"{json.dumps(self.field_names)}\n"
            "Each value must be: "
            '{"span_id": <int>, "expected_anchor": "<FORM|YEAR|LINE>", '
            '"expected_tax_year": <int>}.\n'
            "If a field cannot be grounded, omit it."
        )
        raw = self.client.generate_json(prompt, system=SYSTEM)
        fields: dict[str, SpanPointer] = {}
        if not isinstance(raw, dict):
            return SpanPointerExtraction(fields=fields)
        for name in self.field_names:
            item = raw.get(name)
            if not isinstance(item, dict):
                continue
            try:
                ptr = SpanPointer.from_dict(item)
            except ValueError:
                continue
            if ptr.span_id not in valid_ids:
                continue
            fields[name] = ptr
        return SpanPointerExtraction(fields=fields)

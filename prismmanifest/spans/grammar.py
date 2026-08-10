"""Constrained generation: only valid evidence span_ids may be emitted."""

from __future__ import annotations

from prismmanifest.ingest.evidence import EvidenceIndex


class SpanIdGrammarMask:
    """
    Grammar / logit mask helper (Outlines / XGrammar compatible interface).

    Exposes the allowed span_id set and a regex / JSON schema fragment that
    constrained decoders can enforce.
    """

    def __init__(self, index: EvidenceIndex) -> None:
        self.index = index
        self.allowed_ids = sorted(index.valid_span_ids())

    def allows(self, span_id: int) -> bool:
        return span_id in self.allowed_ids

    def json_schema_fragment(self) -> dict:
        return {
            "type": "object",
            "additionalProperties": {
                "type": "object",
                "properties": {
                    "span_id": {"type": "integer", "enum": self.allowed_ids},
                    "expected_anchor": {"type": "string"},
                    "expected_tax_year": {"type": "integer"},
                },
                "required": ["span_id", "expected_anchor"],
                "additionalProperties": False,
            },
        }

    def regex_span_id(self) -> str:
        if not self.allowed_ids:
            return r"(?!)"  # match nothing
        return "(?:" + "|".join(str(i) for i in self.allowed_ids) + ")"

    def mask_logits_hint(self, vocab_span_token_ids: dict[int, int]) -> list[int]:
        """
        Return allowed token ids for span_id integers.

        `vocab_span_token_ids` maps span_id -> tokenizer token id.
        """
        return [vocab_span_token_ids[s] for s in self.allowed_ids if s in vocab_span_token_ids]

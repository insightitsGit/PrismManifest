"""Pattern B: span_id pointer schema (no generative numbers)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(slots=True)
class SpanPointer:
    span_id: int
    expected_anchor: str  # e.g. "IRS_FORM_1040|2024|Line_11_AGI" or "Form 1040 Line 11"
    expected_tax_year: int | None = None

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "span_id": self.span_id,
            "expected_anchor": self.expected_anchor,
        }
        if self.expected_tax_year is not None:
            d["expected_tax_year"] = self.expected_tax_year
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SpanPointer:
        if "span_id" not in data:
            raise ValueError("span pointer requires span_id; generative numbers are forbidden")
        if any(k in data for k in ("value", "amount", "income", "number")):
            raise ValueError("generative numeric fields are not allowed in span pointer schema")
        return cls(
            span_id=int(data["span_id"]),
            expected_anchor=str(data["expected_anchor"]),
            expected_tax_year=int(data["expected_tax_year"]) if data.get("expected_tax_year") is not None else None,
        )


@dataclass(slots=True)
class SpanPointerExtraction:
    """LLM/tool output: field name -> span pointer (never raw numbers)."""

    fields: dict[str, SpanPointer]

    def to_tool_args(self) -> dict[str, Any]:
        return {name: ptr.to_dict() for name, ptr in self.fields.items()}

    @classmethod
    def from_tool_args(cls, args: dict[str, Any]) -> SpanPointerExtraction:
        fields = {}
        for name, raw in args.items():
            if not isinstance(raw, dict):
                raise ValueError(f"field {name} must be a span pointer object")
            fields[name] = SpanPointer.from_dict(raw)
        return cls(fields=fields)

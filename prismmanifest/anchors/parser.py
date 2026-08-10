"""Map numeric spans to form anchors via labels, line numbers, and spatial neighbors."""

from __future__ import annotations

from dataclasses import dataclass

from prismmanifest.anchors.ontology import AnchorCatalog, FormAnchor
from prismmanifest.ingest.evidence import EvidenceIndex, EvidenceSpan


@dataclass(slots=True)
class AnchorMatch:
    span: EvidenceSpan
    anchor: FormAnchor
    score: float
    reasons: list[str]


class FormLayoutAnchorParser:
    def __init__(self, catalog: AnchorCatalog | None = None) -> None:
        self.catalog = catalog or AnchorCatalog.irs_1040_default()

    def assign_anchors(self, index: EvidenceIndex) -> list[AnchorMatch]:
        matches: list[AnchorMatch] = []
        for span in index.spans:
            match = self.match_span(span)
            if match is not None:
                # Write back ontology line/form; preserve document-derived tax_year.
                span.form_type = match.anchor.form_type or span.form_type
                if not span.tax_year:
                    span.tax_year = match.anchor.tax_year
                span.line_item = match.anchor.line_item or span.line_item
                matches.append(match)
        return matches

    def match_span(self, span: EvidenceSpan) -> AnchorMatch | None:
        best: AnchorMatch | None = None
        for anchor in self.catalog.anchors:
            # Catalog years are templates; prefer line/label match over year equality.
            # When span already has a document tax_year, do not reject on catalog year.
            score = 0.0
            reasons: list[str] = []
            if span.line_item and span.line_item == anchor.line_item:
                score += 0.6
                reasons.append("line_item_exact")
            if span.line_number_prefix and span.line_number_prefix == anchor.line_number_prefix:
                score += 0.25
                reasons.append("line_number_prefix")
            label = (span.label_left or "").lower()
            for alias in anchor.label_aliases:
                if alias.lower() in label or label in alias.lower():
                    score += 0.3
                    reasons.append(f"label:{alias}")
                    break
            if span.form_type and span.form_type == anchor.form_type:
                score += 0.1
                reasons.append("form_type")
            if score <= 0:
                continue
            candidate = AnchorMatch(span=span, anchor=anchor, score=score, reasons=reasons)
            if best is None or candidate.score > best.score:
                best = candidate
        return best if best and best.score >= 0.6 else None

    def verify_expected(
        self,
        span: EvidenceSpan,
        expected_form_type: str,
        expected_tax_year: int,
        expected_line_item: str,
    ) -> bool:
        """Strict schema requirement check (temporal + line-item + form)."""
        from prismmanifest.anchors.temporal import apply_version_tree_to_span, effective_form_type

        apply_version_tree_to_span(span)
        if span.tax_year != expected_tax_year or span.line_item != expected_line_item:
            return False
        if span.form_type == expected_form_type:
            return True
        # Amended 1040-X satisfies expected Form 1040 line for the same tax year.
        return effective_form_type(span) == expected_form_type and span.is_amended_return

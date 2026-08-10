"""Temporal document version trees — amended returns supersede originals."""

from __future__ import annotations

from prismmanifest.ingest.evidence import EvidenceSpan
from prismmanifest.ops.metrics import get_metrics
from prismmanifest.schema import DocumentVersionTree

# Forms that are amendments of a root return (same tax year / line items).
_AMENDED_FORMS = {
    "IRS_FORM_1040X": "IRS_FORM_1040",
    "IRS_FORM_1040_X": "IRS_FORM_1040",
    "FORM_1040X": "IRS_FORM_1040",
}


def version_tree_from_form_type(
    form_type: str, *, amendment_sequence: int | None = None
) -> DocumentVersionTree:
    root = _AMENDED_FORMS.get(form_type.upper().replace("-", "_"), "")
    if root:
        seq = 1 if amendment_sequence is None else max(1, int(amendment_sequence))
        return DocumentVersionTree(
            is_amended_return=True, amendment_sequence=seq, root_form_type=root
        )
    return DocumentVersionTree(
        is_amended_return=False, amendment_sequence=0, root_form_type=form_type or ""
    )


def apply_version_tree_to_span(span: EvidenceSpan) -> EvidenceSpan:
    """Stamp EvidenceSpan version fields from form_type when unset."""
    if span.is_amended_return or span.amendment_sequence:
        if not span.root_form_type and span.is_amended_return:
            span.root_form_type = _AMENDED_FORMS.get(
                span.form_type.upper().replace("-", "_"), "IRS_FORM_1040"
            )
        return span
    tree = version_tree_from_form_type(span.form_type)
    span.is_amended_return = tree.is_amended_return
    span.amendment_sequence = tree.amendment_sequence
    span.root_form_type = tree.root_form_type or span.form_type
    return span


def effective_form_type(span: EvidenceSpan) -> str:
    """Form type used for anchor expectation matching (root when amended)."""
    if span.is_amended_return and span.root_form_type:
        return span.root_form_type
    return span.form_type


def supersede_key(span: EvidenceSpan) -> tuple[int, str]:
    return (int(span.tax_year or 0), span.line_item or "")


def rank_span(span: EvidenceSpan) -> tuple[int, int, int]:
    return (
        int(span.amendment_sequence or 0),
        1 if span.is_amended_return else 0,
        int(span.span_id or 0),
    )


def select_superseding_span(candidates: list[EvidenceSpan]) -> EvidenceSpan | None:
    if not candidates:
        return None
    winner = max(candidates, key=rank_span)
    if len(candidates) > 1:
        get_metrics().incr("temporal.supersede.decisions")
        if winner.is_amended_return:
            get_metrics().incr("temporal.supersede.amended_wins")
    return winner


def apply_temporal_supersession(spans: list[EvidenceSpan]) -> list[EvidenceSpan]:
    """
    For each (tax_year, line_item) group, keep only the superseding span.

    Deterministic: amended returns with higher amendment_sequence win over
    originals for the same tax year and line item.
    """
    for s in spans:
        apply_version_tree_to_span(s)

    groups: dict[tuple[int, str], list[EvidenceSpan]] = {}
    passthrough: list[EvidenceSpan] = []
    for s in spans:
        key = supersede_key(s)
        if not key[1]:
            passthrough.append(s)
            continue
        groups.setdefault(key, []).append(s)

    kept: list[EvidenceSpan] = list(passthrough)
    for group in groups.values():
        winner = select_superseding_span(group)
        if winner is None:
            continue
        superseded = [s.doc_id for s in group if s.span_id != winner.span_id]
        winner.superseded_doc_ids = tuple(dict.fromkeys(superseded))
        kept.append(winner)
        dropped = len(group) - 1
        if dropped:
            get_metrics().incr("temporal.supersede.dropped", dropped)
    return kept


def span_version_tree(span: EvidenceSpan) -> DocumentVersionTree:
    apply_version_tree_to_span(span)
    return DocumentVersionTree(
        is_amended_return=span.is_amended_return,
        amendment_sequence=span.amendment_sequence,
        root_form_type=span.root_form_type,
        superseded_doc_ids=tuple(span.superseded_doc_ids),
    )

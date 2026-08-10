from prismmanifest.quorum import QuorumInputs, decide_gate_status, max_disagreement_micro
from prismmanifest.schema import GateStatus


def test_pass_exact_agreement():
    status = decide_gate_status(
        QuorumInputs(
            candidate_values=["450000", "$450,000.00"],
            ocr_confidence=0.99,
            span_grounded=True,
            anchors_verified=True,
        )
    )
    assert status is GateStatus.PASS


def test_pass_with_human_immaterial():
    status = decide_gate_status(
        QuorumInputs(
            candidate_values=["450000", "450500"],  # $500 delta
            ocr_confidence=0.99,
            span_grounded=True,
            anchors_verified=True,
        )
    )
    assert status is GateStatus.PASS_WITH_HUMAN
    assert max_disagreement_micro(["450000", "450500"]) == 500 * 1_000_000


def test_refuse_material():
    status = decide_gate_status(
        QuorumInputs(
            candidate_values=["450000", "452000"],  # $2000
            ocr_confidence=0.99,
            span_grounded=True,
            anchors_verified=True,
        )
    )
    assert status is GateStatus.REFUSE


def test_refuse_no_span():
    status = decide_gate_status(
        QuorumInputs(
            candidate_values=["450000"],
            ocr_confidence=0.99,
            span_grounded=False,
            anchors_verified=True,
        )
    )
    assert status is GateStatus.REFUSE


def test_pass_with_human_low_ocr():
    status = decide_gate_status(
        QuorumInputs(
            candidate_values=["450000"],
            ocr_confidence=0.97,
            span_grounded=True,
            anchors_verified=True,
        )
    )
    assert status is GateStatus.PASS_WITH_HUMAN


def test_pass_with_human_missing_anchor():
    status = decide_gate_status(
        QuorumInputs(
            candidate_values=["450000"],
            ocr_confidence=0.99,
            span_grounded=True,
            anchors_verified=False,
        )
    )
    assert status is GateStatus.PASS_WITH_HUMAN

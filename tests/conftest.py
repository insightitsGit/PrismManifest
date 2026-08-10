from __future__ import annotations

import pytest

from prismmanifest.attestation import KeyRing, sign_manifest
from prismmanifest.canonicalize import blake3_digit_fingerprint, format_fixed, to_micro_units
from prismmanifest.gate import reset_default_replay_guard_for_tests
from prismmanifest.schema import (
    FieldClaim,
    GateStatus,
    ParameterManifest,
    ProvenanceSpan,
    QuorumProof,
    VerifyFlags,
)


@pytest.fixture(autouse=True)
def _isolate_replay_and_metrics(monkeypatch: pytest.MonkeyPatch):
    """Tests opt into replay explicitly; default process guard must not leak across cases."""
    monkeypatch.setenv("PRISMMANIFEST_REPLAY_GUARD", "0")
    reset_default_replay_guard_for_tests()
    yield
    reset_default_replay_guard_for_tests()


@pytest.fixture
def keyring() -> KeyRing:
    return KeyRing.generate(key_id="test-key-01")


@pytest.fixture
def sample_manifest(keyring: KeyRing) -> ParameterManifest:
    value = "450000.00"
    micro = to_micro_units(value)
    manifest = ParameterManifest(
        dag_id="capital_gains_v3",
        dag_compatibility_hash="a" * 64,
        fields=[
            FieldClaim(
                name="agi_usd",
                value_fixed=format_fixed(value),
                value_fixed_micro=micro,
                unit="USD",
                digit_fingerprint=blake3_digit_fingerprint(value),
                provenance=[
                    ProvenanceSpan(
                        doc_id="tax_pack_2025.pdf",
                        page=17,
                        form_anchor="Form 1040, Line 11",
                        tax_year=2024,
                        char_start=1420,
                        char_end=1427,
                        raw_text="450,000",
                        ocr_confidence=0.99,
                    )
                ],
                method_votes=["llm_a", "table_parser", "regex_1040"],
                verify=VerifyFlags(
                    span_match=True,
                    anchor_match=True,
                    digit_match=True,
                    dual_ocr_consensus=True,
                    rule_ok=True,
                ),
            )
        ],
        quorum=QuorumProof(required_votes=2, obtained_votes=3, disagreements=[]),
        gate=GateStatus.PASS,
    )
    return sign_manifest(manifest, keyring)

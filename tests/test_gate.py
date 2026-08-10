import pytest

from prismmanifest.attestation import sign_manifest
from prismmanifest.binary_codec import encode_manifest
from prismmanifest.gate import (
    GateDecision,
    GateError,
    enforce_group3_boundary,
    make_human_approval_token,
    require_executable,
)
from prismmanifest.integrations import demo_capital_gains_dag, parameter_gated
from prismmanifest.schema import GateStatus, ParameterManifest


def test_gate_accepts_pass(sample_manifest, keyring):
    result = enforce_group3_boundary(sample_manifest, public_keys=keyring)
    assert result.decision is GateDecision.ACCEPT
    receipt = demo_capital_gains_dag(result.manifest)
    assert receipt["fields_micro"]["agi_usd"] == 450000 * 1_000_000


def test_gate_accepts_flatbuffer_bytes(sample_manifest, keyring):
    buf = encode_manifest(sample_manifest)
    result = enforce_group3_boundary(buf, public_keys=keyring, expected_dag_id="capital_gains_v3")
    assert result.decision is GateDecision.ACCEPT


def test_gate_rejects_refuse(sample_manifest, keyring):
    sample_manifest.gate = GateStatus.REFUSE
    sign_manifest(sample_manifest, keyring)
    result = enforce_group3_boundary(sample_manifest, public_keys=keyring)
    assert result.decision is GateDecision.REJECT
    with pytest.raises(GateError):
        require_executable(sample_manifest, public_keys=keyring)


def test_gate_pass_with_human_pending(sample_manifest, keyring):
    sample_manifest.gate = GateStatus.PASS_WITH_HUMAN
    sign_manifest(sample_manifest, keyring)
    result = enforce_group3_boundary(sample_manifest, public_keys=keyring)
    assert result.decision is GateDecision.ACCEPT_PENDING_HUMAN
    # Unauthorized: flag alone must not clear
    unauthorized = enforce_group3_boundary(
        sample_manifest, public_keys=keyring, allow_pass_with_human=True
    )
    assert unauthorized.decision is GateDecision.REJECT
    token = make_human_approval_token(sample_manifest, keyring)
    cleared = enforce_group3_boundary(
        sample_manifest,
        public_keys=keyring,
        allow_pass_with_human=True,
        human_approval_token=token,
    )
    assert cleared.decision is GateDecision.ACCEPT


def test_gate_rejects_unsigned(sample_manifest, keyring):
    sample_manifest.attestation.signature_base64 = ""
    with pytest.raises(GateError):
        enforce_group3_boundary(sample_manifest, public_keys=keyring)


def test_gate_rejects_dag_mismatch(sample_manifest, keyring):
    with pytest.raises(GateError, match="dag_id mismatch"):
        enforce_group3_boundary(
            sample_manifest, public_keys=keyring, expected_dag_id="other_dag"
        )


def test_gate_rejects_compat_hash_mismatch(sample_manifest, keyring):
    with pytest.raises(GateError, match="dag_compatibility_hash"):
        enforce_group3_boundary(
            sample_manifest,
            public_keys=keyring,
            expected_dag_compatibility_hash="b" * 64,
        )


def test_parameter_gated_decorator(sample_manifest, keyring):
    @parameter_gated(public_keys=keyring, expected_dag_id="capital_gains_v3")
    def run_dag(manifest: ParameterManifest) -> int:
        return manifest.fields[0].value_fixed_micro

    assert run_dag(manifest=sample_manifest) == 450000 * 1_000_000

    sample_manifest.gate = GateStatus.REFUSE
    sign_manifest(sample_manifest, keyring)
    with pytest.raises(GateError):
        run_dag(manifest=sample_manifest)

import base64

import pytest

from prismmanifest.attestation import (
    AttestationError,
    KeyRing,
    canonical_signing_bytes,
    sign_manifest,
    verify_manifest,
)
from prismmanifest.binary_codec import decode_manifest, encode_manifest
from prismmanifest.schema import GateStatus, ParameterManifest


def test_sign_and_verify(sample_manifest, keyring):
    assert verify_manifest(sample_manifest, keyring) is True
    assert sample_manifest.attestation.algorithm == "Ed25519"
    assert sample_manifest.attestation.key_id == keyring.key_id
    assert sample_manifest.attestation.signature_base64


def test_tampered_manifest_fails(sample_manifest, keyring):
    sample_manifest.fields[0].value_fixed_micro += 1
    with pytest.raises(AttestationError):
        verify_manifest(sample_manifest, keyring)


def test_wrong_key_fails(sample_manifest):
    other = KeyRing.generate(key_id="other")
    with pytest.raises(AttestationError):
        verify_manifest(sample_manifest, other)


def test_flatbuffer_roundtrip(sample_manifest):
    buf = encode_manifest(sample_manifest)
    assert isinstance(buf, (bytes, bytearray))
    assert len(buf) > 32
    restored = decode_manifest(buf)
    assert restored.dag_id == sample_manifest.dag_id
    assert restored.schema_version == sample_manifest.schema_version
    assert restored.gate is GateStatus.PASS
    assert restored.fields[0].name == "agi_usd"
    assert restored.fields[0].value_fixed_micro == sample_manifest.fields[0].value_fixed_micro
    assert restored.fields[0].digit_fingerprint == sample_manifest.fields[0].digit_fingerprint
    assert restored.fields[0].provenance[0].form_anchor == "Form 1040, Line 11"
    assert restored.fields[0].method_votes == ["llm_a", "table_parser", "regex_1040"]
    assert restored.fields[0].verify.span_match is True
    assert restored.quorum.obtained_votes == 3
    assert restored.attestation.key_id == sample_manifest.attestation.key_id
    assert restored.attestation.signature_base64 == sample_manifest.attestation.signature_base64


def test_json_roundtrip(sample_manifest):
    data = sample_manifest.to_dict()
    restored = ParameterManifest.from_dict(data)
    assert restored.to_dict() == data


def test_signing_bytes_exclude_signature(sample_manifest, keyring):
    before = canonical_signing_bytes(sample_manifest)
    # Re-sign should keep same signing payload (signature not included)
    sign_manifest(sample_manifest, keyring, signed_at=sample_manifest.attestation.signed_at_unix)
    after = canonical_signing_bytes(sample_manifest)
    assert before == after


def test_missing_signature(sample_manifest, keyring):
    sample_manifest.attestation.signature_base64 = ""
    with pytest.raises(AttestationError):
        verify_manifest(sample_manifest, keyring)


def test_keyring_save_load(tmp_path, sample_manifest, keyring):
    keyring.save(tmp_path)
    loaded = KeyRing.load(tmp_path)
    assert loaded.key_id == keyring.key_id
    assert verify_manifest(sample_manifest, loaded) is True

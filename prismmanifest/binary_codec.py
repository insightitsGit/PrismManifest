"""
FlatBuffers binary codec for ParameterManifest.

Implements encode/decode against schemas/prismmanifest.fbs using the flatbuffers
Builder/Table APIs (hand-maintained bindings equivalent to flatc --python output).
"""

from __future__ import annotations

import flatbuffers
from flatbuffers import encode as fb_encode
from flatbuffers.table import Table

from prismmanifest.schema import (
    Attestation,
    FieldClaim,
    GateStatus,
    ParameterManifest,
    ProvenanceSpan,
    QuorumProof,
    VerifyFlags,
)


def encode_manifest(manifest: ParameterManifest) -> bytes:
    builder = flatbuffers.Builder(1024)

    field_offsets = []
    for claim in manifest.fields:
        field_offsets.append(_encode_field(builder, claim))

    ParameterManifestStartFieldsVector(builder, len(field_offsets))
    for off in reversed(field_offsets):
        builder.PrependUOffsetTRelative(off)
    fields_vec = builder.EndVector()

    quorum_off = _encode_quorum(builder, manifest.quorum)
    att_off = _encode_attestation(builder, manifest.attestation)

    schema_version = builder.CreateString(manifest.schema_version)
    dag_id = builder.CreateString(manifest.dag_id)
    dag_hash = builder.CreateString(manifest.dag_compatibility_hash)

    ParameterManifestStart(builder)
    ParameterManifestAddSchemaVersion(builder, schema_version)
    ParameterManifestAddDagId(builder, dag_id)
    ParameterManifestAddDagCompatibilityHash(builder, dag_hash)
    ParameterManifestAddFields(builder, fields_vec)
    ParameterManifestAddQuorum(builder, quorum_off)
    ParameterManifestAddGate(builder, manifest.gate.to_fbs_byte())
    ParameterManifestAddAttestation(builder, att_off)
    root = ParameterManifestEnd(builder)
    builder.Finish(root)
    return bytes(builder.Output())


def decode_manifest(buf: bytes) -> ParameterManifest:
    root = FbsParameterManifest.GetRootAs(buf, 0)
    fields: list[FieldClaim] = []
    for i in range(root.FieldsLength()):
        f = root.Fields(i)
        assert f is not None
        fields.append(_decode_field(f))

    quorum_tbl = root.Quorum()
    if quorum_tbl is None:
        raise ValueError("manifest missing quorum")
    disagreements = [
        quorum_tbl.Disagreements(i).decode("utf-8")
        for i in range(quorum_tbl.DisagreementsLength())
        if quorum_tbl.Disagreements(i) is not None
    ]
    quorum = QuorumProof(
        required_votes=quorum_tbl.RequiredVotes(),
        obtained_votes=quorum_tbl.ObtainedVotes(),
        disagreements=disagreements,
    )

    att_tbl = root.Attestation()
    attestation = Attestation()
    if att_tbl is not None:
        attestation = Attestation(
            algorithm=(att_tbl.Algorithm() or b"Ed25519").decode("utf-8"),
            key_id=(att_tbl.KeyId() or b"").decode("utf-8"),
            signature_base64=(att_tbl.SignatureBase64() or b"").decode("utf-8"),
            signed_at_unix=int(att_tbl.SignedAtUnix()),
        )

    return ParameterManifest(
        schema_version=(root.SchemaVersion() or b"").decode("utf-8"),
        dag_id=(root.DagId() or b"").decode("utf-8"),
        dag_compatibility_hash=(root.DagCompatibilityHash() or b"").decode("utf-8"),
        fields=fields,
        quorum=quorum,
        gate=GateStatus.from_fbs_byte(root.Gate()),
        attestation=attestation,
    )


# --- Hand-maintained FlatBuffers table helpers (mirrors flatc output) ---


class _Object:
    def __init__(self) -> None:
        self._tab = Table(bytearray(), 0)

    def Init(self, buf: bytearray | bytes | memoryview, pos: int) -> None:
        self._tab = Table(buf, pos)


class ProvenanceSpanT(_Object):
    @classmethod
    def GetRootAs(cls, buf: bytes, offset: int = 0) -> ProvenanceSpanT:
        n = fb_encode.Get(flatbuffers.packer.uoffset, buf, offset)
        obj = cls()
        obj.Init(buf, n + offset)
        return obj

    def DocId(self) -> bytes | None:
        o = flatbuffers.number_types.UOffsetTFlags.py_type(self._tab.Offset(4))
        return self._tab.String(o + self._tab.Pos) if o != 0 else None

    def Page(self) -> int:
        o = flatbuffers.number_types.UOffsetTFlags.py_type(self._tab.Offset(6))
        return self._tab.Get(flatbuffers.number_types.Uint32Flags, o + self._tab.Pos) if o else 0

    def FormAnchor(self) -> bytes | None:
        o = flatbuffers.number_types.UOffsetTFlags.py_type(self._tab.Offset(8))
        return self._tab.String(o + self._tab.Pos) if o != 0 else None

    def TaxYear(self) -> int:
        o = flatbuffers.number_types.UOffsetTFlags.py_type(self._tab.Offset(10))
        return self._tab.Get(flatbuffers.number_types.Int32Flags, o + self._tab.Pos) if o else 0

    def CharStart(self) -> int:
        o = flatbuffers.number_types.UOffsetTFlags.py_type(self._tab.Offset(12))
        return self._tab.Get(flatbuffers.number_types.Uint32Flags, o + self._tab.Pos) if o else 0

    def CharEnd(self) -> int:
        o = flatbuffers.number_types.UOffsetTFlags.py_type(self._tab.Offset(14))
        return self._tab.Get(flatbuffers.number_types.Uint32Flags, o + self._tab.Pos) if o else 0

    def RawText(self) -> bytes | None:
        o = flatbuffers.number_types.UOffsetTFlags.py_type(self._tab.Offset(16))
        return self._tab.String(o + self._tab.Pos) if o != 0 else None

    def OcrConfidence(self) -> float:
        o = flatbuffers.number_types.UOffsetTFlags.py_type(self._tab.Offset(18))
        return self._tab.Get(flatbuffers.number_types.Float64Flags, o + self._tab.Pos) if o else 0.0


def ProvenanceSpanStart(builder: flatbuffers.Builder) -> None:
    builder.StartObject(8)


def ProvenanceSpanAddDocId(builder: flatbuffers.Builder, doc_id: int) -> None:
    builder.PrependUOffsetTRelativeSlot(0, flatbuffers.number_types.UOffsetTFlags.py_type(doc_id), 0)


def ProvenanceSpanAddPage(builder: flatbuffers.Builder, page: int) -> None:
    builder.PrependUint32Slot(1, page, 0)


def ProvenanceSpanAddFormAnchor(builder: flatbuffers.Builder, form_anchor: int) -> None:
    builder.PrependUOffsetTRelativeSlot(2, flatbuffers.number_types.UOffsetTFlags.py_type(form_anchor), 0)


def ProvenanceSpanAddTaxYear(builder: flatbuffers.Builder, tax_year: int) -> None:
    builder.PrependInt32Slot(3, tax_year, 0)


def ProvenanceSpanAddCharStart(builder: flatbuffers.Builder, char_start: int) -> None:
    builder.PrependUint32Slot(4, char_start, 0)


def ProvenanceSpanAddCharEnd(builder: flatbuffers.Builder, char_end: int) -> None:
    builder.PrependUint32Slot(5, char_end, 0)


def ProvenanceSpanAddRawText(builder: flatbuffers.Builder, raw_text: int) -> None:
    builder.PrependUOffsetTRelativeSlot(6, flatbuffers.number_types.UOffsetTFlags.py_type(raw_text), 0)


def ProvenanceSpanAddOcrConfidence(builder: flatbuffers.Builder, ocr_confidence: float) -> None:
    builder.PrependFloat64Slot(7, ocr_confidence, 0.0)


def ProvenanceSpanEnd(builder: flatbuffers.Builder) -> int:
    return builder.EndObject()


class VerifyFlagsT(_Object):
    def SpanMatch(self) -> bool:
        o = flatbuffers.number_types.UOffsetTFlags.py_type(self._tab.Offset(4))
        return bool(self._tab.Get(flatbuffers.number_types.BoolFlags, o + self._tab.Pos)) if o else False

    def AnchorMatch(self) -> bool:
        o = flatbuffers.number_types.UOffsetTFlags.py_type(self._tab.Offset(6))
        return bool(self._tab.Get(flatbuffers.number_types.BoolFlags, o + self._tab.Pos)) if o else False

    def DigitMatch(self) -> bool:
        o = flatbuffers.number_types.UOffsetTFlags.py_type(self._tab.Offset(8))
        return bool(self._tab.Get(flatbuffers.number_types.BoolFlags, o + self._tab.Pos)) if o else False

    def DualOcrConsensus(self) -> bool:
        o = flatbuffers.number_types.UOffsetTFlags.py_type(self._tab.Offset(10))
        return bool(self._tab.Get(flatbuffers.number_types.BoolFlags, o + self._tab.Pos)) if o else False

    def RuleOk(self) -> bool:
        o = flatbuffers.number_types.UOffsetTFlags.py_type(self._tab.Offset(12))
        return bool(self._tab.Get(flatbuffers.number_types.BoolFlags, o + self._tab.Pos)) if o else False


def VerifyFlagsStart(builder: flatbuffers.Builder) -> None:
    builder.StartObject(5)


def VerifyFlagsAddSpanMatch(builder: flatbuffers.Builder, v: bool) -> None:
    builder.PrependBoolSlot(0, v, 0)


def VerifyFlagsAddAnchorMatch(builder: flatbuffers.Builder, v: bool) -> None:
    builder.PrependBoolSlot(1, v, 0)


def VerifyFlagsAddDigitMatch(builder: flatbuffers.Builder, v: bool) -> None:
    builder.PrependBoolSlot(2, v, 0)


def VerifyFlagsAddDualOcrConsensus(builder: flatbuffers.Builder, v: bool) -> None:
    builder.PrependBoolSlot(3, v, 0)


def VerifyFlagsAddRuleOk(builder: flatbuffers.Builder, v: bool) -> None:
    builder.PrependBoolSlot(4, v, 0)


def VerifyFlagsEnd(builder: flatbuffers.Builder) -> int:
    return builder.EndObject()


class FieldClaimT(_Object):
    def Name(self) -> bytes | None:
        o = flatbuffers.number_types.UOffsetTFlags.py_type(self._tab.Offset(4))
        return self._tab.String(o + self._tab.Pos) if o != 0 else None

    def ValueFixed(self) -> bytes | None:
        o = flatbuffers.number_types.UOffsetTFlags.py_type(self._tab.Offset(6))
        return self._tab.String(o + self._tab.Pos) if o != 0 else None

    def ValueFixedMicro(self) -> int:
        o = flatbuffers.number_types.UOffsetTFlags.py_type(self._tab.Offset(8))
        return self._tab.Get(flatbuffers.number_types.Int64Flags, o + self._tab.Pos) if o else 0

    def Unit(self) -> bytes | None:
        o = flatbuffers.number_types.UOffsetTFlags.py_type(self._tab.Offset(10))
        return self._tab.String(o + self._tab.Pos) if o != 0 else None

    def Provenance(self, j: int) -> ProvenanceSpanT | None:
        o = flatbuffers.number_types.UOffsetTFlags.py_type(self._tab.Offset(12))
        if o == 0:
            return None
        x = self._tab.Vector(o)
        x += flatbuffers.number_types.UOffsetTFlags.py_type(j) * 4
        x = self._tab.Indirect(x)
        obj = ProvenanceSpanT()
        obj.Init(self._tab.Bytes, x)
        return obj

    def ProvenanceLength(self) -> int:
        o = flatbuffers.number_types.UOffsetTFlags.py_type(self._tab.Offset(12))
        return self._tab.VectorLen(o) if o != 0 else 0

    def DigitFingerprint(self) -> bytes | None:
        o = flatbuffers.number_types.UOffsetTFlags.py_type(self._tab.Offset(14))
        return self._tab.String(o + self._tab.Pos) if o != 0 else None

    def MethodVotes(self, j: int) -> bytes | None:
        o = flatbuffers.number_types.UOffsetTFlags.py_type(self._tab.Offset(16))
        return self._tab.String(self._tab.Vector(o) + j * 4) if o != 0 else None

    def MethodVotesLength(self) -> int:
        o = flatbuffers.number_types.UOffsetTFlags.py_type(self._tab.Offset(16))
        return self._tab.VectorLen(o) if o != 0 else 0

    def Verify(self) -> VerifyFlagsT | None:
        o = flatbuffers.number_types.UOffsetTFlags.py_type(self._tab.Offset(18))
        if o == 0:
            return None
        x = self._tab.Indirect(o + self._tab.Pos)
        obj = VerifyFlagsT()
        obj.Init(self._tab.Bytes, x)
        return obj


def FieldClaimStart(builder: flatbuffers.Builder) -> None:
    builder.StartObject(8)


def FieldClaimAddName(builder: flatbuffers.Builder, name: int) -> None:
    builder.PrependUOffsetTRelativeSlot(0, flatbuffers.number_types.UOffsetTFlags.py_type(name), 0)


def FieldClaimAddValueFixed(builder: flatbuffers.Builder, value_fixed: int) -> None:
    builder.PrependUOffsetTRelativeSlot(1, flatbuffers.number_types.UOffsetTFlags.py_type(value_fixed), 0)


def FieldClaimAddValueFixedMicro(builder: flatbuffers.Builder, value: int) -> None:
    builder.PrependInt64Slot(2, value, 0)


def FieldClaimAddUnit(builder: flatbuffers.Builder, unit: int) -> None:
    builder.PrependUOffsetTRelativeSlot(3, flatbuffers.number_types.UOffsetTFlags.py_type(unit), 0)


def FieldClaimAddProvenance(builder: flatbuffers.Builder, provenance: int) -> None:
    builder.PrependUOffsetTRelativeSlot(4, flatbuffers.number_types.UOffsetTFlags.py_type(provenance), 0)


def FieldClaimStartProvenanceVector(builder: flatbuffers.Builder, num: int) -> None:
    builder.StartVector(4, num, 4)


def FieldClaimAddDigitFingerprint(builder: flatbuffers.Builder, fp: int) -> None:
    builder.PrependUOffsetTRelativeSlot(5, flatbuffers.number_types.UOffsetTFlags.py_type(fp), 0)


def FieldClaimAddMethodVotes(builder: flatbuffers.Builder, votes: int) -> None:
    builder.PrependUOffsetTRelativeSlot(6, flatbuffers.number_types.UOffsetTFlags.py_type(votes), 0)


def FieldClaimStartMethodVotesVector(builder: flatbuffers.Builder, num: int) -> None:
    builder.StartVector(4, num, 4)


def FieldClaimAddVerify(builder: flatbuffers.Builder, verify: int) -> None:
    builder.PrependUOffsetTRelativeSlot(7, flatbuffers.number_types.UOffsetTFlags.py_type(verify), 0)


def FieldClaimEnd(builder: flatbuffers.Builder) -> int:
    return builder.EndObject()


class QuorumProofT(_Object):
    def RequiredVotes(self) -> int:
        o = flatbuffers.number_types.UOffsetTFlags.py_type(self._tab.Offset(4))
        return self._tab.Get(flatbuffers.number_types.Uint16Flags, o + self._tab.Pos) if o else 0

    def ObtainedVotes(self) -> int:
        o = flatbuffers.number_types.UOffsetTFlags.py_type(self._tab.Offset(6))
        return self._tab.Get(flatbuffers.number_types.Uint16Flags, o + self._tab.Pos) if o else 0

    def Disagreements(self, j: int) -> bytes | None:
        o = flatbuffers.number_types.UOffsetTFlags.py_type(self._tab.Offset(8))
        return self._tab.String(self._tab.Vector(o) + j * 4) if o != 0 else None

    def DisagreementsLength(self) -> int:
        o = flatbuffers.number_types.UOffsetTFlags.py_type(self._tab.Offset(8))
        return self._tab.VectorLen(o) if o != 0 else 0


def QuorumProofStart(builder: flatbuffers.Builder) -> None:
    builder.StartObject(3)


def QuorumProofAddRequiredVotes(builder: flatbuffers.Builder, v: int) -> None:
    builder.PrependUint16Slot(0, v, 0)


def QuorumProofAddObtainedVotes(builder: flatbuffers.Builder, v: int) -> None:
    builder.PrependUint16Slot(1, v, 0)


def QuorumProofAddDisagreements(builder: flatbuffers.Builder, v: int) -> None:
    builder.PrependUOffsetTRelativeSlot(2, flatbuffers.number_types.UOffsetTFlags.py_type(v), 0)


def QuorumProofStartDisagreementsVector(builder: flatbuffers.Builder, num: int) -> None:
    builder.StartVector(4, num, 4)


def QuorumProofEnd(builder: flatbuffers.Builder) -> int:
    return builder.EndObject()


class AttestationT(_Object):
    def Algorithm(self) -> bytes | None:
        o = flatbuffers.number_types.UOffsetTFlags.py_type(self._tab.Offset(4))
        return self._tab.String(o + self._tab.Pos) if o != 0 else None

    def KeyId(self) -> bytes | None:
        o = flatbuffers.number_types.UOffsetTFlags.py_type(self._tab.Offset(6))
        return self._tab.String(o + self._tab.Pos) if o != 0 else None

    def SignatureBase64(self) -> bytes | None:
        o = flatbuffers.number_types.UOffsetTFlags.py_type(self._tab.Offset(8))
        return self._tab.String(o + self._tab.Pos) if o != 0 else None

    def SignedAtUnix(self) -> int:
        o = flatbuffers.number_types.UOffsetTFlags.py_type(self._tab.Offset(10))
        return self._tab.Get(flatbuffers.number_types.Int64Flags, o + self._tab.Pos) if o else 0


def AttestationStart(builder: flatbuffers.Builder) -> None:
    builder.StartObject(4)


def AttestationAddAlgorithm(builder: flatbuffers.Builder, v: int) -> None:
    builder.PrependUOffsetTRelativeSlot(0, flatbuffers.number_types.UOffsetTFlags.py_type(v), 0)


def AttestationAddKeyId(builder: flatbuffers.Builder, v: int) -> None:
    builder.PrependUOffsetTRelativeSlot(1, flatbuffers.number_types.UOffsetTFlags.py_type(v), 0)


def AttestationAddSignatureBase64(builder: flatbuffers.Builder, v: int) -> None:
    builder.PrependUOffsetTRelativeSlot(2, flatbuffers.number_types.UOffsetTFlags.py_type(v), 0)


def AttestationAddSignedAtUnix(builder: flatbuffers.Builder, v: int) -> None:
    builder.PrependInt64Slot(3, v, 0)


def AttestationEnd(builder: flatbuffers.Builder) -> int:
    return builder.EndObject()


class FbsParameterManifest(_Object):
    @classmethod
    def GetRootAs(cls, buf: bytes, offset: int = 0) -> FbsParameterManifest:
        n = fb_encode.Get(flatbuffers.packer.uoffset, buf, offset)
        obj = cls()
        obj.Init(buf, n + offset)
        return obj

    def SchemaVersion(self) -> bytes | None:
        o = flatbuffers.number_types.UOffsetTFlags.py_type(self._tab.Offset(4))
        return self._tab.String(o + self._tab.Pos) if o != 0 else None

    def DagId(self) -> bytes | None:
        o = flatbuffers.number_types.UOffsetTFlags.py_type(self._tab.Offset(6))
        return self._tab.String(o + self._tab.Pos) if o != 0 else None

    def DagCompatibilityHash(self) -> bytes | None:
        o = flatbuffers.number_types.UOffsetTFlags.py_type(self._tab.Offset(8))
        return self._tab.String(o + self._tab.Pos) if o != 0 else None

    def Fields(self, j: int) -> FieldClaimT | None:
        o = flatbuffers.number_types.UOffsetTFlags.py_type(self._tab.Offset(10))
        if o == 0:
            return None
        x = self._tab.Vector(o)
        x += flatbuffers.number_types.UOffsetTFlags.py_type(j) * 4
        x = self._tab.Indirect(x)
        obj = FieldClaimT()
        obj.Init(self._tab.Bytes, x)
        return obj

    def FieldsLength(self) -> int:
        o = flatbuffers.number_types.UOffsetTFlags.py_type(self._tab.Offset(10))
        return self._tab.VectorLen(o) if o != 0 else 0

    def Quorum(self) -> QuorumProofT | None:
        o = flatbuffers.number_types.UOffsetTFlags.py_type(self._tab.Offset(12))
        if o == 0:
            return None
        x = self._tab.Indirect(o + self._tab.Pos)
        obj = QuorumProofT()
        obj.Init(self._tab.Bytes, x)
        return obj

    def Gate(self) -> int:
        o = flatbuffers.number_types.UOffsetTFlags.py_type(self._tab.Offset(14))
        return int(self._tab.Get(flatbuffers.number_types.Int8Flags, o + self._tab.Pos)) if o else 0

    def Attestation(self) -> AttestationT | None:
        o = flatbuffers.number_types.UOffsetTFlags.py_type(self._tab.Offset(16))
        if o == 0:
            return None
        x = self._tab.Indirect(o + self._tab.Pos)
        obj = AttestationT()
        obj.Init(self._tab.Bytes, x)
        return obj


def ParameterManifestStart(builder: flatbuffers.Builder) -> None:
    builder.StartObject(7)


def ParameterManifestAddSchemaVersion(builder: flatbuffers.Builder, v: int) -> None:
    builder.PrependUOffsetTRelativeSlot(0, flatbuffers.number_types.UOffsetTFlags.py_type(v), 0)


def ParameterManifestAddDagId(builder: flatbuffers.Builder, v: int) -> None:
    builder.PrependUOffsetTRelativeSlot(1, flatbuffers.number_types.UOffsetTFlags.py_type(v), 0)


def ParameterManifestAddDagCompatibilityHash(builder: flatbuffers.Builder, v: int) -> None:
    builder.PrependUOffsetTRelativeSlot(2, flatbuffers.number_types.UOffsetTFlags.py_type(v), 0)


def ParameterManifestAddFields(builder: flatbuffers.Builder, v: int) -> None:
    builder.PrependUOffsetTRelativeSlot(3, flatbuffers.number_types.UOffsetTFlags.py_type(v), 0)


def ParameterManifestStartFieldsVector(builder: flatbuffers.Builder, num: int) -> None:
    builder.StartVector(4, num, 4)


def ParameterManifestAddQuorum(builder: flatbuffers.Builder, v: int) -> None:
    builder.PrependUOffsetTRelativeSlot(4, flatbuffers.number_types.UOffsetTFlags.py_type(v), 0)


def ParameterManifestAddGate(builder: flatbuffers.Builder, v: int) -> None:
    builder.PrependInt8Slot(5, v, 0)


def ParameterManifestAddAttestation(builder: flatbuffers.Builder, v: int) -> None:
    builder.PrependUOffsetTRelativeSlot(6, flatbuffers.number_types.UOffsetTFlags.py_type(v), 0)


def ParameterManifestEnd(builder: flatbuffers.Builder) -> int:
    return builder.EndObject()


def _encode_provenance(builder: flatbuffers.Builder, span: ProvenanceSpan) -> int:
    doc_id = builder.CreateString(span.doc_id)
    form_anchor = builder.CreateString(span.form_anchor)
    raw_text = builder.CreateString(span.raw_text)
    ProvenanceSpanStart(builder)
    ProvenanceSpanAddDocId(builder, doc_id)
    ProvenanceSpanAddPage(builder, span.page)
    ProvenanceSpanAddFormAnchor(builder, form_anchor)
    ProvenanceSpanAddTaxYear(builder, span.tax_year)
    ProvenanceSpanAddCharStart(builder, span.char_start)
    ProvenanceSpanAddCharEnd(builder, span.char_end)
    ProvenanceSpanAddRawText(builder, raw_text)
    ProvenanceSpanAddOcrConfidence(builder, float(span.ocr_confidence))
    return ProvenanceSpanEnd(builder)


def _encode_verify(builder: flatbuffers.Builder, verify: VerifyFlags) -> int:
    VerifyFlagsStart(builder)
    VerifyFlagsAddSpanMatch(builder, verify.span_match)
    VerifyFlagsAddAnchorMatch(builder, verify.anchor_match)
    VerifyFlagsAddDigitMatch(builder, verify.digit_match)
    VerifyFlagsAddDualOcrConsensus(builder, verify.dual_ocr_consensus)
    VerifyFlagsAddRuleOk(builder, verify.rule_ok)
    return VerifyFlagsEnd(builder)


def _encode_field(builder: flatbuffers.Builder, claim: FieldClaim) -> int:
    name = builder.CreateString(claim.name)
    value_fixed = builder.CreateString(claim.value_fixed)
    unit = builder.CreateString(claim.unit)
    fp = builder.CreateString(claim.digit_fingerprint)

    prov_offs = [_encode_provenance(builder, p) for p in claim.provenance]
    FieldClaimStartProvenanceVector(builder, len(prov_offs))
    for off in reversed(prov_offs):
        builder.PrependUOffsetTRelative(off)
    prov_vec = builder.EndVector()

    vote_offs = [builder.CreateString(v) for v in claim.method_votes]
    FieldClaimStartMethodVotesVector(builder, len(vote_offs))
    for off in reversed(vote_offs):
        builder.PrependUOffsetTRelative(off)
    votes_vec = builder.EndVector()

    verify_off = _encode_verify(builder, claim.verify)

    FieldClaimStart(builder)
    FieldClaimAddName(builder, name)
    FieldClaimAddValueFixed(builder, value_fixed)
    FieldClaimAddValueFixedMicro(builder, claim.value_fixed_micro)
    FieldClaimAddUnit(builder, unit)
    FieldClaimAddProvenance(builder, prov_vec)
    FieldClaimAddDigitFingerprint(builder, fp)
    FieldClaimAddMethodVotes(builder, votes_vec)
    FieldClaimAddVerify(builder, verify_off)
    return FieldClaimEnd(builder)


def _encode_quorum(builder: flatbuffers.Builder, quorum: QuorumProof) -> int:
    diss_offs = [builder.CreateString(d) for d in quorum.disagreements]
    QuorumProofStartDisagreementsVector(builder, len(diss_offs))
    for off in reversed(diss_offs):
        builder.PrependUOffsetTRelative(off)
    diss_vec = builder.EndVector()

    QuorumProofStart(builder)
    QuorumProofAddRequiredVotes(builder, quorum.required_votes)
    QuorumProofAddObtainedVotes(builder, quorum.obtained_votes)
    QuorumProofAddDisagreements(builder, diss_vec)
    return QuorumProofEnd(builder)


def _encode_attestation(builder: flatbuffers.Builder, att: Attestation) -> int:
    algorithm = builder.CreateString(att.algorithm)
    key_id = builder.CreateString(att.key_id)
    signature = builder.CreateString(att.signature_base64)
    AttestationStart(builder)
    AttestationAddAlgorithm(builder, algorithm)
    AttestationAddKeyId(builder, key_id)
    AttestationAddSignatureBase64(builder, signature)
    AttestationAddSignedAtUnix(builder, att.signed_at_unix)
    return AttestationEnd(builder)


def _decode_field(f: FieldClaimT) -> FieldClaim:
    provenance: list[ProvenanceSpan] = []
    for i in range(f.ProvenanceLength()):
        p = f.Provenance(i)
        assert p is not None
        provenance.append(
            ProvenanceSpan(
                doc_id=(p.DocId() or b"").decode("utf-8"),
                page=int(p.Page()),
                form_anchor=(p.FormAnchor() or b"").decode("utf-8"),
                tax_year=int(p.TaxYear()),
                char_start=int(p.CharStart()),
                char_end=int(p.CharEnd()),
                raw_text=(p.RawText() or b"").decode("utf-8"),
                ocr_confidence=float(p.OcrConfidence()),
            )
        )
    votes = [
        (f.MethodVotes(i) or b"").decode("utf-8")
        for i in range(f.MethodVotesLength())
    ]
    v = f.Verify()
    verify = VerifyFlags()
    if v is not None:
        verify = VerifyFlags(
            span_match=v.SpanMatch(),
            anchor_match=v.AnchorMatch(),
            digit_match=v.DigitMatch(),
            dual_ocr_consensus=v.DualOcrConsensus(),
            rule_ok=v.RuleOk(),
        )
    return FieldClaim(
        name=(f.Name() or b"").decode("utf-8"),
        value_fixed=(f.ValueFixed() or b"").decode("utf-8"),
        value_fixed_micro=int(f.ValueFixedMicro()),
        unit=(f.Unit() or b"").decode("utf-8"),
        digit_fingerprint=(f.DigitFingerprint() or b"").decode("utf-8"),
        provenance=provenance,
        method_votes=votes,
        verify=verify,
    )

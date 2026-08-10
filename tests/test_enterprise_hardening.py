"""Enterprise hardening: temporal supersede, brokerage tables, metrics, KMS rotation."""

from __future__ import annotations

import threading
import time
from urllib.request import urlopen

import pytest

from prismmanifest.attestation import KeyRing
from prismmanifest.anchors.temporal import apply_temporal_supersession, select_superseding_span
from prismmanifest.ingest.brokerage_table import (
    BrokerageTableIngestor,
    CharBox,
    defuse_merged_money_line,
    reconstruct_table_from_boxes,
)
from prismmanifest.ingest.evidence import EvidenceIndex, EvidenceSpan
from prismmanifest.keys.rotation import (
    PublicKeyCache,
    RotationPolicy,
    get_public_key_cache,
    rotate_kms_signing_key,
)
from prismmanifest.ops.metrics import MetricsRegistry, get_metrics
from prismmanifest.ops.metrics_server import render_sre_prometheus, serve_metrics
from prismmanifest.schema import SCHEMA_VERSION, DocumentVersionTree, ProvenanceSpan
from prismmanifest.binary_codec import decode_manifest, encode_manifest
from prismmanifest.schema import (
    Attestation,
    FieldClaim,
    GateStatus,
    ParameterManifest,
    QuorumProof,
    VerifyFlags,
)


@pytest.fixture(autouse=True)
def _fresh_metrics(monkeypatch):
    monkeypatch.setattr("prismmanifest.ops.metrics._GLOBAL", MetricsRegistry())
    yield


def _span(**kwargs) -> EvidenceSpan:
    base = dict(
        span_id=1,
        doc_id="d",
        page=0,
        char_start=0,
        char_end=5,
        raw_text="100",
        canonical_micro=100_000_000,
        digit_fingerprint="ab",
        ocr_confidence=0.99,
        engine="t",
        form_type="IRS_FORM_1040",
        tax_year=2024,
        line_item="Line_11_AGI",
    )
    base.update(kwargs)
    return EvidenceSpan(**base)


def test_amended_return_supersedes_original():
    original = _span(span_id=1, doc_id="1040.pdf", form_type="IRS_FORM_1040", canonical_micro=400_000_000_000)
    amended = _span(
        span_id=2,
        doc_id="1040x.pdf",
        form_type="IRS_FORM_1040X",
        canonical_micro=450_000_000_000,
    )
    kept = apply_temporal_supersession([original, amended])
    assert len(kept) == 1
    assert kept[0].doc_id == "1040x.pdf"
    assert kept[0].is_amended_return is True
    assert kept[0].amendment_sequence >= 1
    assert "1040.pdf" in kept[0].superseded_doc_ids


def test_higher_amendment_sequence_wins():
    a1 = _span(span_id=1, doc_id="x1", form_type="IRS_FORM_1040X", amendment_sequence=1, is_amended_return=True)
    a2 = _span(span_id=2, doc_id="x2", form_type="IRS_FORM_1040X", amendment_sequence=2, is_amended_return=True)
    winner = select_superseding_span([a1, a2])
    assert winner is not None
    assert winner.doc_id == "x2"


def test_find_by_anchor_applies_supersession():
    idx = EvidenceIndex(doc_id="pkg")
    idx.add(_span(span_id=1, doc_id="orig", form_type="IRS_FORM_1040"))
    idx.add(_span(span_id=2, doc_id="amd", form_type="IRS_FORM_1040X"))
    hits = idx.find_by_anchor("IRS_FORM_1040", 2024, "Line_11_AGI")
    assert len(hits) == 1
    assert hits[0].doc_id == "amd"


def test_provenance_version_tree_json_and_fb_core():
    manifest = ParameterManifest(
        dag_id="capital_gains_v3",
        dag_compatibility_hash="a" * 64,
        fields=[
            FieldClaim(
                name="agi_usd",
                value_fixed="450000.000000",
                value_fixed_micro=450_000_000_000,
                unit="USD",
                digit_fingerprint="aa",
                provenance=[
                    ProvenanceSpan(
                        doc_id="1040x",
                        page=0,
                        form_anchor="IRS_FORM_1040X, Line_11_AGI",
                        tax_year=2024,
                        char_start=0,
                        char_end=10,
                        raw_text="$450,000.00",
                        ocr_confidence=0.99,
                        document_version_tree=DocumentVersionTree(
                            is_amended_return=True,
                            amendment_sequence=1,
                            root_form_type="IRS_FORM_1040",
                        ),
                    )
                ],
                verify=VerifyFlags(
                    span_match=True,
                    anchor_match=True,
                    digit_match=True,
                    dual_ocr_consensus=True,
                    rule_ok=True,
                ),
            )
        ],
        quorum=QuorumProof(required_votes=1, obtained_votes=1),
        gate=GateStatus.PASS,
        attestation=Attestation(key_id="k", signature_base64="sig", signed_at_unix=1),
    )
    assert SCHEMA_VERSION == "2.2.0"
    # JSON export carries version tree; signing payload omits it (C++/FB parity).
    exported = manifest.to_dict()
    assert exported["fields"][0]["provenance"][0]["document_version_tree"]["is_amended_return"] is True
    assert "document_version_tree" not in manifest.signing_payload()["fields"][0]["provenance"][0]
    buf = encode_manifest(manifest)
    back = decode_manifest(buf)
    assert back.fields[0].provenance[0].raw_text == "$450,000.00"


def test_brokerage_defuse_and_column_split():
    fused = "Cost Basis 1,234.56 Gross Proceeds 9,876.54"
    amounts = defuse_merged_money_line(fused)
    assert len(amounts) >= 2

    page = (
        "Description          Cost Basis        Gross Proceeds\n"
        "AAPL 10 SH           1,234.56          9,876.54\n"
    )
    idx, tables = BrokerageTableIngestor().ingest_text_pages(doc_id="b", pages=[page])
    assert tables
    assert any(s.line_item in ("USD_COST_BASIS", "USD_TRADE_PROCEEDS", "USD_AMOUNT") for s in idx.spans)


def test_reconstruct_table_from_boxes_separates_columns():
    boxes = [
        CharBox("Cost", 0, 40, 0, 10),
        CharBox("Basis", 42, 80, 0, 10),
        CharBox("Gross", 200, 240, 0, 10),
        CharBox("Proceeds", 242, 300, 0, 10),
        CharBox("1234.56", 0, 60, 20, 30),
        CharBox("9876.54", 200, 260, 20, 30),
    ]
    table = reconstruct_table_from_boxes(boxes)
    assert len(table.headers) >= 2
    assert table.rows


def test_sre_prometheus_series():
    get_metrics().incr("gate.pass")
    get_metrics().incr("gate.pass_with_human")
    get_metrics().incr("gate.decisions", 2)
    get_metrics().observe_ms("host_gate_verify", 1.5)
    get_metrics().observe_ms("host_gate_verify", 3.0)
    text = render_sre_prometheus()
    assert 'prismmanifest_verifications_total{gate="PASS"}' in text
    assert "prismmanifest_escalation_rate_percent" in text
    assert "prismmanifest_p99_latency_seconds" in text


def test_metrics_server_http():
    get_metrics().incr("gate.refuse")
    httpd = serve_metrics("127.0.0.1:0")
    host, port = httpd.server_address[:2]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        with urlopen(f"http://{host}:{port}/metrics", timeout=2) as resp:
            body = resp.read().decode("utf-8")
        assert "prismmanifest_verifications_total" in body
        with urlopen(f"http://{host}:{port}/health", timeout=2) as resp:
            assert resp.status == 200
    finally:
        httpd.shutdown()


def test_kms_local_rotation(tmp_path):
    store = tmp_path / "kms"
    first = rotate_kms_signing_key(store, mode="local", new_key_id="kms-v1", force=True)
    assert first.new_key_id == "kms-v1"
    cache = get_public_key_cache()
    assert cache.get("kms-v1") is not None

    # Not due yet without force
    with pytest.raises(Exception, match="rotation not due"):
        rotate_kms_signing_key(store, mode="local", new_key_id="kms-v2", force=False)

    second = rotate_kms_signing_key(store, mode="local", new_key_id="kms-v2", force=True)
    assert second.previous_key_id == "kms-v1"
    assert "kms-v1" in cache.invalidated
    assert (store / "active_key_id.txt").read_text(encoding="utf-8").strip() == "kms-v2"


def test_rotation_policy_due():
    policy = RotationPolicy(max_age_days=90)
    assert policy.due(int(time.time()) - 91 * 86400) is True
    assert policy.due(int(time.time()) - 10 * 86400) is False

# Enterprise production hardening

Covers the four go-live gaps: temporal superseding, brokerage tables, SRE metrics, KMS rotation.

## 1. Amended / multi-year document trees

`DocumentVersionTree` on `ProvenanceSpan` (+ `EvidenceSpan` fields):

- `is_amended_return`, `amendment_sequence`, `root_form_type`, `superseded_doc_ids`
- Form `IRS_FORM_1040X` auto-stamps amended sequence ≥ 1 with root `IRS_FORM_1040`
- `EvidenceIndex.apply_temporal_supersession()` / `find_by_anchor()` keep the **highest amendment_sequence** for the same `(tax_year, line_item)`
- Pipeline applies supersession before resolve
- Version tree is exported in JSON `to_dict()`; **omitted from Ed25519 signing payload** so FlatBuffer/C++ parity stays on schema 2.2.0 wire

## 2. Brokerage multi-column tables

`prismmanifest.ingest.brokerage_table.BrokerageTableIngestor`:

- Pure-Python bbox column clustering (no ML weights required)
- Fused-line defuse for `Cost Basis … Gross Proceeds …` text layers
- Optional `pdfplumber` word boxes: `pip install 'prismmanifest[brokerage]'`

```python
from prismmanifest.ingest import BrokerageTableIngestor
index, tables = BrokerageTableIngestor().ingest_text_pages(doc_id="b", pages=[page])
```

## 3. Prometheus / OpenTelemetry

```powershell
prismmanifest-gate metrics --sre
prismmanifest-gate metrics-server --bind 127.0.0.1:9108
# scrape http://127.0.0.1:9108/metrics
```

Series include:

- `prismmanifest_verifications_total{gate="PASS|PASS_WITH_HUMAN|REFUSE"}`
- `prismmanifest_escalation_rate_percent`
- `prismmanifest_p99_latency_seconds`
- `prismmanifest_ocr_confidence_bucket{le=...}`

Optional OTEL push: `pip install 'prismmanifest[otel]'` then `push_otel_metrics(endpoint=...)`.

Also: gate/enforce/escalation counters, SLA + high-watermark + zero-pending-suspicious alerts (`docs/ENTERPRISE_OPS.md`).

## 4. Cloud KMS key rotation (90-day)

```powershell
prismmanifest-gate rotate-kms-key --store .kms --mode local --force
# azure | aws | gcp with --kms-key-id / env PRISMMANIFEST_*_KMS_KEY
```

- Policy default 90 days (`PRISMMANIFEST_KMS_ROTATION_DAYS`)
- Activates new key_id, writes `active_key_id.txt`, **invalidates public-key cache** hooks
- Modes: `local`, `azure`, `aws`, `gcp` (`pip install 'prismmanifest[kms-gcp]'`)

## Policy knobs (strict anchors / soft slice / queue)

See [ENTERPRISE_OPS.md](./ENTERPRISE_OPS.md).

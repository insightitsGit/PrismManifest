# Enterprise ops knobs (anchors, span slice, review SLA, metrics)

| Knob | Default | Enterprise recommendation |
|------|---------|---------------------------|
| `PRISMMANIFEST_STRICT_ANCHORS` | off (`PASS_WITH_HUMAN`) | `1` → hard `REFUSE` on failed field anchors |
| `PRISMMANIFEST_STRICT_SPAN_SLICE` | off (log + demote; **equal digits only**) | `1` → refuse soft digit-in-slice matches |
| `PRISMMANIFEST_ESCALATION_SLA_SECONDS` | `3600` | Set to staffing SLA; alert on breach |
| `PRISMMANIFEST_ESCALATION_MAX_PENDING` | `100` | High-watermark alert on queue depth |
| `PRISMMANIFEST_TESSERACT_ON_TEXT` | off | `1` → optional Tesseract **value** corroboration on digital text (does **not** `min()` layout confidence) |
| `PRISMMANIFEST_REPLAY_GUARD` | **on** | `0` to disable; set `PRISMMANIFEST_REPLAY_STORE=/path/replay.jsonl` for durable multi-worker |
| `PRISMMANIFEST_REVIEW_TOKEN` | ephemeral if unset | Required for review-ui approve/reject (or `--allow-unauthenticated` on localhost) |
| `PRISMMANIFEST_REVIEW_MAX_SKEW_SECONDS` | escalation SLA | Freshness window when review UI re-enforces after approval |

## Group 3 (do not weaken)

```python
enforce_group3_boundary(manifest, public_keys=keyring, allow_pass_with_human=False)
# ACCEPT_PENDING_HUMAN until a valid human_approval_token is presented
```

`allow_pass_with_human=True` alone is **not** sufficient — a minted approval token is required.

## Wired metrics (not a dead module)

Emitted automatically from:

| Source | Counters |
|--------|----------|
| `decide_gate_status` | `gate.pass` / `gate.pass_with_human` / `gate.refuse` (+ `.dag:` / `.form:`) |
| | `gate.reason.*`, `gate.pass_with_human.reason.*`, `gate.facet.anchors_*`, `gate.facet.plausibility_*`, `gate.facet.disagreement_*` |
| `enforce_group3_boundary` | `enforce.ACCEPT` / `enforce.ACCEPT_PENDING_HUMAN` / `enforce.REJECT` |
| Pipeline | `pipeline.runs`, `anchors_unverified*`, `escalation.missing_queue` if PWH with no queue |
| EscalationQueue | `escalation.enqueued` / `.approved` / `.rejected`, pending/age gauges, alert events |
| Resolver soft slice | `span_slice_soft*` |
| Review UI | `review.list_pending` / `review.approve` / `review.reject` |

## Monitor / alert

```powershell
prismmanifest-gate escalation-sla --queue .escalation --max-age-seconds 3600 --max-pending 100
prismmanifest-gate metrics
prismmanifest-gate metrics --sre
prismmanifest-gate metrics-server --bind 127.0.0.1:9108
# scrape http://127.0.0.1:9108/metrics  (Datadog/Grafana/CloudWatch agent)
```

Answerable from metrics (no hand-grepping `queue.jsonl`):

| Question | Series |
|----------|--------|
| PWH today vs prior days | `gate.pass_with_human.day:YYYY-MM-DD` |
| Why escalations happen | `gate.pass_with_human.reason.*` + `escalation.enqueued.reason.*` |
| Human clearance latency | `escalation.time_to_decision` (p50/p99) + `prismmanifest_escalation_time_to_decision_p99_seconds` |
| Queue flood / empty bypass | `escalation-sla` high_watermark / zero_pending_suspicious |

`EscalationQueue.decide()` / `enqueue()` use an exclusive **file lock + thread RLock** so `ThreadingHTTPServer` reviewers cannot race the jsonl read-modify-write. Decisions are **terminal** (cannot re-decide approved/rejected). Soft corpus-slice binding requires **equal** digit strings (not substrings). Group 3 replay protection is **on by default** (process-local; optional durable `PRISMMANIFEST_REPLAY_STORE`).

`escalation-sla` **zero_pending_suspicious** only fires when the same process has gate activity counters — a cold CLI start will not false-alert; use `metrics-server` beside the gate for live scrapes.

## Review UI queue source

`prismmanifest-gate review-ui` reads **`EscalationQueue`** (jsonl under `--queue`), **not** AuditStore.

Humans only see work if the pipeline is built with `escalation_queue=...` and `auto_escalate=True`. Otherwise PWH increments `escalation.missing_queue` and the UI stays empty.

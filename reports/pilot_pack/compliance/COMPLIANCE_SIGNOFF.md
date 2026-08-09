# ParamGate Compliance Sign-off

Generated (UTC): `2026-08-09T07:30:08.486458+00:00`

**Sign-off ready:** `YES` (FAIL must be 0; SKIP is env-bound, not a fake PASS)

Counts: PASS=9 FAIL=0 SKIP=1

| Check | Status | Evidence |
|-------|--------|----------|
| Attestation (unsigned / wrong-key blocked) | **PASS** | unsigned=True; wrong_key=True |
| Freshness (stale skew rejected) | **PASS** | GateError:attestation freshness failed: signed_at skew 10000s exceeds max_skew_seconds=300 |
| Replay (second present rejected) | **PASS** | GateError:replay rejected: attestation signature already consumed |
| Planted false-accept rate FA=0 | **PASS** | red_team FA=0/11; bench FA=0/11 |
| Host gate latency SLO (p99 ≤ 15.0 ms) | **PASS** | p50=0.127ms p99=0.225ms |
| C++ gate binary present (paramgate_gate_enforce) | **PASS** | C:\code\CudaDesign\cpp\gate\build\Release\paramgate_gate_enforce.exe |
| Azure Key Vault configured | **SKIP** | Azure Key Vault not configured (set PARAMGATE_AZURE_KEY_ID / PARAMGATE_KMS_MODE=azure) |
| CUDA host↔device parity (real GPU) | **PASS** | PASS: host↔cuda parity on 3 cases |
| Hallucinated Span | **PASS** | planted-span_hallucination:REFUSE; extra-hallucinated-span:REFUSE |
| Material Quorum Disagree | **PASS** | planted-quorum_disagree:REFUSE; extra-material-quorum-disagree:REFUSE |

## Commands

- `attestation`: `paramgate-gate compliance`
- `stale_skew`: `paramgate-gate compliance`
- `replay`: `paramgate-gate compliance`
- `planted_fa_zero`: `paramgate-gate bench --packages 30`
- `latency_slo`: `paramgate-gate latency --iterations 500`
- `cpp_gate_binary`: `powershell -File scripts/build_cpp_gate.ps1`
- `azure_kv`: `paramgate-gate gen-kms-key --out .kms --mode azure --kms-key-id $env:PARAMGATE_AZURE_KEY_ID`
- `cuda`: `paramgate-gate bench --require-cuda --packages 50`
- `hallucinated_span`: `paramgate-gate compliance`
- `material_quorum_disagree`: `paramgate-gate compliance`

## Policy notes

- CUDA **SKIP** means no real GPU — do **not** treat as parity proof.
- C++ binary **SKIP** means not built on this machine.
- Azure KV **SKIP** means credentials/env not configured here.
- Planted FA and attestation/freshness/replay must be **PASS** for sign-off.


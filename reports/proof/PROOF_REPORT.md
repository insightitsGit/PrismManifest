# PrismManifest Production Proof Report

Generated: `1786245629` (unix)
Python: `3.12.10`
Platform: `Windows-11-10.0.26200-SP0`

## CUDA / device

- **cuda_available**: `False`
- **device_backend**: `cuda_sim`

> Note: `cuda_sim` is a host-predicate self-check only — not real GPU parity. Real CUDA requires Numba + a GPU.

## Host gate latency

- iterations: 200
- p50_ms: 0.13645000000000002
- p99_ms: 0.3080019999999994
- slo_ms: 15.0
- slo_pass: `True`

## FinancePackBench (text)

- packages: 100
- passes: 100
- planted_false_accepts: 0
- planted_total: 11
- false_accept_rate: 0.0
- escalation_rate: 0.0
- sla_pass: `True`
- kind_counts: `{'tax': 100}`

## FinancePackBench (PDF path)

- packages: 20
- passes: 20
- planted_false_accepts: 0
- planted_total: 11
- false_accept_rate: 0.0
- sla_pass: `True`

## Notes

- CUDA not available in this environment; device_backend falls back to cuda_sim (predicate self-check only).

## How to reproduce

```
prismmanifest-gate latency --iterations 200
prismmanifest-gate bench --packages 100
prismmanifest-gate bench-pdf --packages 20 --out .corpus/pdf
prismmanifest-gate proof --out reports/proof
```

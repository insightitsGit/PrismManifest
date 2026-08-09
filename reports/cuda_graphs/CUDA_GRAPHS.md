# CUDA Graphs / Stream-Fused Campaign

- status: **PASS**
- mode: `stream_fused`
- tma: `SKIP`
- warm_p50_ms: 1.4139999402686954
- graph_or_fused_p50_ms: 1.2008999474346638
- parity_ok: True

- TMA (tensor memory accelerator) requires CUDA C++ kernels — not in Numba path
- CUDA Graph capture not available through Numba; measured stream-fused async path instead (honest: not Graphs)
- status PASS means stream_fused parity OK; graphs remain SKIP

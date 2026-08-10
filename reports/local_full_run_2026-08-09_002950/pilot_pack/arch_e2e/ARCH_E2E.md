# Architecture E2E — GPU-resident vs CPU PrismManifest

- used_gemini: `False`

| Path | n | total p50 | total p99 | gate p50 |
|------|---|----------:|----------:|---------:|
| shared_extract→CPU_pipeline→Group3 | 8 | 0.966 | 1.428 | 0.106 |
| shared_extract→GPU_stub→CUDA_gate→Group3 | 8 | 26.733 | 28.617 | 1.795 |

## Notes
- GPU candidate stub + honest CPU extractor (no Gemini key)
- CUDA resident verifier enabled

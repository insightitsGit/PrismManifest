# Architecture E2E — GPU-resident vs CPU PrismManifest

- used_gemini: `True`

| Path | n | total p50 | total p99 | gate p50 |
|------|---|----------:|----------:|---------:|
| shared_extract→CPU_pipeline→Group3 | 8 | 589.751 | 842.216 | 0.228 |
| shared_extract→GPU_stub→CUDA_gate→Group3 | 8 | 619.014 | 868.933 | 1.943 |

## Notes
- Gemini model=gemini-flash-lite-latest for candidate extraction
- CUDA resident verifier enabled

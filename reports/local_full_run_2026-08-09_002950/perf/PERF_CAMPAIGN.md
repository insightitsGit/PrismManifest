# PrismManifest Performance Campaign

- campaign: `PRISMMANIFEST-PERF-NEXT-2026-08-09`
- baseline ref: `PRISMMANIFEST-GPU-BASELINE-2026-08-09`

## 1. CUDA stages (warm resident)

| Stage | mean ms | p50 ms |
|-------|---------|--------|
| H→D (field upload) | 0.7363 | 0.6790 |
| kernel (+ GPU sync via event) | 0.3357 | 0.3310 |
| D→H | 0.2256 | 0.1478 |
| host package | 0.0213 | 0.0207 |
| total warm | 1.3756 | 1.2734 |

- cold `verify_gate_device` p50: **1.185 ms**
- warm resident total p50: **1.273 ms**
- parity warm vs host: `True`

## 2. C++ latency breakdown

- **python_inprocess_enforce**: p50=0.104 ms, p99=0.117 ms
- **cpp_file_write**: p50=0.322 ms, p99=0.376 ms
- **cpp_spawn_plus_enforce**: p50=11.947 ms, p99=16.970 ms
- **cpp_wall_write_plus_spawn**: p50=12.262 ms, p99=17.278 ms
- **cpp_binary_help_spawn_only**: p50=8.756 ms, p99=9.862 ms

cpp_spawn_plus_enforce includes process create + FlatBuffer load + OpenSSL verify. Compare to cpp_binary_help_spawn_only for lower bound on process overhead. python_inprocess_enforce is the true in-process Group-3 boundary cost.

## 3. Batch throughput (CUDA resident vs CPU host)

| batch | CUDA p50 ms | CUDA fields/s | CPU p50 ms | CPU fields/s | parity |
|------:|------------:|--------------:|-----------:|-------------:|:------:|
| 1 | 1.3644 | 673 | 0.0117 | 56196 | True |
| 8 | 1.2260 | 5616 | 0.0431 | 184417 | True |
| 32 | 1.1858 | 23396 | 0.2033 | 153628 | True |
| 128 | 1.1803 | 100803 | 0.7746 | 169514 | True |
| 512 | 1.1562 | 380734 | 3.8567 | 130913 | True |
| 1024 | 1.5458 | 638982 | 8.4877 | 121729 | True |

## Improvements landed

- Moved @cuda.jit kernel to module-level (no per-request redefinition).
- Added ResidentCudaVerifier for warm/persistent GPU buffers.
- Profiled C++ spawn vs Python in-process enforce.

## Still next

5. GPU-resident LLM → PrismManifest CUDA → Group 3 E2E
6. Real-document + real-LLM critical FA
7. Package pilot

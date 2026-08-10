# PrismManifest Performance Campaign

- campaign: `PRISMMANIFEST-PERF-NEXT-2026-08-09`
- baseline ref: `PRISMMANIFEST-GPU-BASELINE-2026-08-09`

## 1. CUDA stages (warm resident)

| Stage | mean ms | p50 ms |
|-------|---------|--------|
| H→D (field upload) | 0.7161 | 0.6352 |
| kernel (+ GPU sync via event) | 0.3096 | 0.2878 |
| D→H | 0.2707 | 0.1641 |
| host package | 0.0199 | 0.0183 |
| total warm | 1.3931 | 1.2865 |

- cold `verify_gate_device` p50: **1.349 ms**
- warm resident total p50: **1.287 ms**
- parity warm vs host: `True`

## 2. C++ latency breakdown

- **python_inprocess_enforce**: p50=0.071 ms, p99=0.141 ms
- **cpp_file_write**: p50=0.305 ms, p99=0.472 ms
- **cpp_spawn_plus_enforce**: p50=10.598 ms, p99=12.045 ms
- **cpp_wall_write_plus_spawn**: p50=10.905 ms, p99=12.332 ms
- **cpp_binary_help_spawn_only**: p50=7.373 ms, p99=8.462 ms

cpp_spawn_plus_enforce includes process create + FlatBuffer load + OpenSSL verify. Compare to cpp_binary_help_spawn_only for lower bound on process overhead. python_inprocess_enforce is the true in-process Group-3 boundary cost.

## 3. Batch throughput (CUDA resident vs CPU host)

| batch | CUDA p50 ms | CUDA fields/s | CPU p50 ms | CPU fields/s | parity |
|------:|------------:|--------------:|-----------:|-------------:|:------:|
| 1 | 1.0294 | 812 | 0.0102 | 64205 | True |
| 8 | 0.9893 | 7088 | 0.0475 | 125539 | True |
| 32 | 1.1458 | 25406 | 0.1606 | 187793 | True |
| 128 | 1.1412 | 102348 | 0.7197 | 165930 | True |
| 512 | 1.1568 | 399351 | 3.6129 | 147860 | True |
| 1024 | 0.8978 | 909765 | 7.3798 | 139044 | True |

## Improvements landed

- Moved @cuda.jit kernel to module-level (no per-request redefinition).
- Added ResidentCudaVerifier for warm/persistent GPU buffers.
- Profiled C++ spawn vs Python in-process enforce.

## Still next

5. GPU-resident LLM → PrismManifest CUDA → Group 3 E2E
6. Real-document + real-LLM critical FA
7. Package pilot

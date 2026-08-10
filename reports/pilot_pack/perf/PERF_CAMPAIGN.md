# PrismManifest Performance Campaign

- campaign: `PRISMMANIFEST-PERF-NEXT-2026-08-09`
- baseline ref: `PRISMMANIFEST-GPU-BASELINE-2026-08-09`

## 1. CUDA stages (warm resident)

| Stage | mean ms | p50 ms |
|-------|---------|--------|
| H→D (field upload) | 0.7086 | 0.6777 |
| kernel (+ GPU sync via event) | 0.3440 | 0.3504 |
| D→H | 0.2189 | 0.1554 |
| host package | 0.0214 | 0.0189 |
| total warm | 1.3448 | 1.3314 |

- cold `verify_gate_device` p50: **1.267 ms**
- warm resident total p50: **1.331 ms**
- parity warm vs host: `True`

## 2. C++ latency breakdown

- **python_inprocess_enforce**: p50=0.094 ms, p99=0.138 ms
- **cpp_file_write**: p50=0.297 ms, p99=0.374 ms
- **cpp_spawn_plus_enforce**: p50=11.625 ms, p99=16.882 ms
- **cpp_wall_write_plus_spawn**: p50=11.959 ms, p99=17.184 ms
- **cpp_binary_help_spawn_only**: p50=7.785 ms, p99=8.455 ms

cpp_spawn_plus_enforce includes process create + FlatBuffer load + OpenSSL verify. Compare to cpp_binary_help_spawn_only for lower bound on process overhead. python_inprocess_enforce is the true in-process Group-3 boundary cost.

## 3. Batch throughput (CUDA resident vs CPU host)

| batch | CUDA p50 ms | CUDA fields/s | CPU p50 ms | CPU fields/s | parity |
|------:|------------:|--------------:|-----------:|-------------:|:------:|
| 1 | 1.3320 | 729 | 0.0094 | 105932 | True |
| 8 | 1.2304 | 6447 | 0.0437 | 117062 | True |
| 32 | 1.3135 | 25554 | 0.2723 | 118304 | True |
| 128 | 1.3724 | 93251 | 1.0072 | 129561 | True |
| 512 | 1.3206 | 365472 | 4.4232 | 114308 | True |
| 1024 | 1.4346 | 718334 | 10.2247 | 100424 | True |

## Improvements landed

- Moved @cuda.jit kernel to module-level (no per-request redefinition).
- Added ResidentCudaVerifier for warm/persistent GPU buffers.
- Profiled C++ spawn vs Python in-process enforce.
- In-process C++ DLL (prismmanifest_c) via ctypes.
- Stream-fused CUDA path + Graphs/TMA status (honest SKIP when unavailable).

## Still next

5. GPU-resident LLM → PrismManifest CUDA → Group 3 E2E
6. Real-document + real-LLM critical FA
7. Package pilot

# Manifest Parity Report (Python × C++ × CUDA)

- packages: 500 (+ planted 11)
- pass: **True**
- cpp_path: `inprocess`
- device_backend: `cuda`
- FB roundtrip: 511 ok / 0 fail
- Py↔C++ decision: 511 ok / 0 fail
- Signing SHA-256: 511 ok / 0 fail / 0 skipped
- CUDA SoA: 511 ok / 0 fail / 0 skipped
- elapsed_s: 2.29

CUDA does not emit ParameterManifest bytes; bit-identity is Python FB roundtrip + C++ verify of those bytes + CUDA SoA decision parity.


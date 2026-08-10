# Changelog

## Unreleased

- **Renamed product** ParamGate → **PrismManifest**; package `prismmanifest`; CLI `prismmanifest-gate`.
- Historical `reports/` artifacts updated to PrismManifest branding.
- GitHub preferred remote: `insightitsGit/PrismManifest`.

## 0.3.0 — 2026-08-09

### Packaging / OSS
- PyPI-ready metadata (classifiers, URLs, extras `docs`)
- Engineer & AI architect usage guide + PDF documentation pack
- Version aligned across `pyproject.toml` / package `__version__`

### Proven in-tree (pilot)
- In-process C++ FlatBuffer enforce (`prismmanifest_c` + `prismmanifest.cpp_bridge`)
- 500-pack Python × C++ × CUDA decision / signing-hash parity CLI
- Stream-fused CUDA path; Graphs/TMA honestly reported as stretch
- Customer PDF corpus loader + LLM scale harness
- Keyed Gemini ugly-doc FA=0 evidence (ephemeral keys deleted after runs)

## 0.2.3 — 2026-08-09

- CUDA resident/warm verifier; per-request JIT anti-pattern removed
- Pilot pack / perf / arch / customer-llm CLIs
- Tax-year-at-span binding; semantic B3 harness

## 0.2.2 — earlier

- Core gate, attestation, FinancePackBench, G4 suite, gRPC, C++ CLI path (formerly ParamGate)

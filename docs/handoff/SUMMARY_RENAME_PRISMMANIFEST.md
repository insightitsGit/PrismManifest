# PrismManifest Rename Summary

| Field | Value |
|-------|-------|
| **When** | 2026-08-09 |
| **From** | ParamGate / `paramgate` / `paramgate-gate` |
| **To** | **PrismManifest** / `prismmanifest` / `prismmanifest-gate` |
| **Pytest** | **100 passed**, 0 failed |
| **Repo path** | `C:\code\CudaDesign` (folder name unchanged) |

## What renamed

| Area | Change |
|------|--------|
| Package dir | `paramgate/` → `prismmanifest/` |
| Pipeline class | `ParamGatePipeline` → `PrismManifestPipeline` |
| CLI | `prismmanifest-gate` |
| Env vars | `PRISMMANIFEST_*` (e.g. `PRISMMANIFEST_GATE_ENFORCE`, `PRISMMANIFEST_C_DLL`) |
| Docs | `PRISMMANIFEST_*.md` |
| C++ | `prismmanifest_gate_enforce`, `prismmanifest_c.dll`, namespace `prismmanifest` |
| Proto / schema files | `prismmanifest_gate.proto`, `prismmanifest.fbs` |
| PyPI name | `prismmanifest` `0.3.0` |

## Kept (protocol, not brand)

- Type **`ParameterManifest`**
- Gate statuses / `enforce_group3_boundary` / FinancePackBench-G4 names

## Verify

```powershell
python -c "import prismmanifest; from prismmanifest import PrismManifestPipeline; print(prismmanifest.__version__)"
prismmanifest-gate --help
python -m pytest -q
```

## Follow-ups

- Rebuild PDFs: `python scripts/build_docs_pdf.py`
- Marketing / GitHub rename to `insightitsGit/PrismManifest` is separate
- Do **not** publish to PyPI until you intend to (see `docs/PUBLISHING.md`)

## Allowed remaining “ParamGate” strings

- `README.md` one “Formerly ParamGate” line
- `CHANGELOG.md` Unreleased / history notes
- `docs/handoff/RENAME_TO_PRISMMANIFEST.md` (this prompt)
- `docs/handoff/SUMMARY_RENAME_PRISMMANIFEST.md` (this summary)

Historical `reports/` were bulk-updated to PrismManifest (2026-08-09).

# Agent prompt — Rename PrismManifest → **PrismManifest** (full repo)

**Target repo:** `C:\code\cudadesign`  
**Status:** Not published to PyPI yet — **full rename OK** (no compat shim required unless you want a 1-release alias).  
**Goal:** Public product, package, imports, CLI, docs, C++/scripts, and tests all say **PrismManifest** / `prismmanifest`.  
**Do not** leave “PrismManifest” / `prismmanifest` as the public brand (internal git folder `cudadesign` may stay).

---

## Paste this to the coding agent

```
You are renaming the product in C:\code\cudadesign from PrismManifest to PrismManifest.

## Locked brand

| Field | Value |
|-------|--------|
| Product name | **PrismManifest** |
| One-liner | Zero-trust tool-argument gate: probabilistic extractors may propose; only an Ed25519-signed ParameterManifest that clears the Group 3 boundary may enter the DAG. |
| PyPI / import package | `prismmanifest` |
| CLI entrypoint | `prismmanifest-gate` (replace `prismmanifest-gate`) |
| GitHub (when published) | prefer `insightitsGit/PrismManifest` (not paramGate) |
| Soft CTA (marketing, not code) | MANIFEST |

Core equation (keep wording, swap product name only):
> Deterministic Engine + Unverified Probabilistic Input = Deterministic Wrong Answer

## What to rename vs what to keep

### RENAME everywhere (brand / package / APIs)

- Product string `PrismManifest` → `PrismManifest`
- Package dir `prismmanifest/` → `prismmanifest/`
- Import `prismmanifest` → `prismmanifest`
- Env / extras / docs that say PrismManifest
- CLI `prismmanifest-gate` → `prismmanifest-gate`
- Class `PrismManifestPipeline` → `PrismManifestPipeline`
- Doc filenames: `PRISMMANIFEST_*.md` → `PRISMMANIFEST_*.md` (update all links)
- CMake / DLL / binary names that say `prismmanifest` (e.g. `prismmanifest_c`) → `prismmanifest_c` (or `prismmanifest_gate`) — update build scripts, bridges, tests
- Proto package paths / grpc module paths under `prismmanifest` → `prismmanifest`
- Azure / scripts / `setup_cuda_env` comments that brand PrismManifest
- `pyproject.toml` name, description, scripts, package find
- README, CHANGELOG, PUBLISHING, USAGE, handoffs, pilot pack titles
- Egg-info / rebuild: delete old `prismmanifest.egg-info`, reinstall editable

### KEEP (domain types — do not casually rename)

These are the *artifact / protocol*, not the product brand:

- Type / schema name **`ParameterManifest`** (signed payload) — KEEP unless a FlatBuffer/proto field rename is trivial and you update encode/decode + golden fixtures in one PR
- Gate decisions: `PASS` / `PASS_WITH_HUMAN` / `REFUSE`, `GateDecision`, `GateStatus`, `enforce_group3_boundary`
- Group 1–4 architecture labels
- FinancePackBench / FinancePackBench-G4 suite names (unless they literally say PrismManifest in the title — then retitle)
- Blake3 / Ed25519 / FlatBuffer wire semantics

If any public string says “PrismManifest ParameterManifest”, rewrite to “PrismManifest issues a ParameterManifest”.

### DO NOT

- Invent new crypto or change quorum thresholds while renaming
- Leave dual public brands (PrismManifest + PrismManifest) in README
- Rename only docs and leave Python imports broken
- Publish to PyPI as part of this task (Amin will publish later)
- Touch Marketing repo unless asked

## Execution order (mandatory)

1. Inventory: `rg -i "prismmanifest|PrismManifest|PRISMMANIFEST" C:\code\cudadesign` — save count before/after.
2. Rename package directory `prismmanifest` → `prismmanifest` (git mv).
3. Update `pyproject.toml`:
   - `name = "prismmanifest"`
   - description uses PrismManifest
   - `[project.scripts] prismmanifest-gate = "prismmanifest.cli:main"`
   - setuptools packages `prismmanifest*`
4. Global replace in `.py` imports and strings; fix `__init__.py` exports (`PrismManifestPipeline`, etc.).
5. Rename / rewrite top docs:
   - README.md (title PrismManifest)
   - docs/PRISMMANIFEST_* → docs/PRISMMANIFEST_* + fix docs/README.md index
   - docs/handoff/* brand strings
6. C++ / CMake / PowerShell build scripts: binary + include paths + `cpp_bridge.py`.
7. Proto / generated pb2: regenerate with `python scripts/generate_protos.py` after path updates.
8. Tests: update imports; run `python -m pip install -e ".[dev]"` then `python -m pytest -q` — must stay green (or document any pre-existing skips; do not hide failures).
9. Reports under `reports/`: update *titles* and product name in markdown generators; do not need to rewrite every historical stdout blob — add a short note in CHANGELOG that historical report folders may still say PrismManifest.
10. CHANGELOG: top entry `## Unreleased` — Renamed product PrismManifest → PrismManifest; package `prismmanifest`; CLI `prismmanifest-gate`.
11. Final `rg -i "prismmanifest|PrismManifest"` — remaining hits only allowed in CHANGELOG history line / one “formerly PrismManifest” sentence in README.

## Acceptance checklist

- [ ] `import prismmanifest` works
- [ ] `PrismManifestPipeline` importable from package root
- [ ] `prismmanifest-gate --help` (or module `python -m prismmanifest.cli`) works
- [ ] README title is PrismManifest; no PrismManifest as current product name
- [ ] `pytest -q` green
- [ ] rg shows ~0 remaining PrismManifest brand hits (except changelog “formerly”)
- [ ] Short SUMMARY.md in repo root or docs/handoff: what renamed, pytest result, any follow-ups

## Branding note for comments in code

Prefer:
  PrismManifest · Group 3 boundary · signed ParameterManifest
Not:
  PrismManifest / “param gate” / CudaDesign as product name
```

---

## After the coding agent finishes (Marketing — separate task)

When rename is green, Marketing should add:

- `kb/PRISMMANIFEST_PRODUCT.md` → prefer **`kb/PRISMMANIFEST_PRODUCT.md`**
- `PRODUCT_URLS.md` row · soft CTA **MANIFEST**
- `CONVERT-PATH.md` / `ASYNC-MICRO-OFFERS.md` row
- PrismMarket launch post

Do **not** block the code rename on Marketing.

---

## Quick verify commands (agent)

```powershell
cd C:\code\cudadesign
rg -i "prismmanifest|PrismManifest|PRISMMANIFEST" --glob "!**/reports/**" --glob "!**/.pytest_cache/**"
python -m pip install -e ".[dev]"
python scripts/generate_protos.py
python -m pytest -q
python -c "import prismmanifest; from prismmanifest import PrismManifestPipeline; print(prismmanifest.__file__)"
```

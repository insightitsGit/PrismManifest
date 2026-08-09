# ParamGate

**Zero-trust tool-argument gate for deterministic AI tool execution.**

ParamGate sits between probabilistic extractors (LLMs, OCR, table parsers) and
deterministic Group 3 compute DAGs. Unverified numbers never enter the DAG.
Only an Ed25519-signed `ParameterManifest` that clears the Group 3 boundary
is allowed through.

> Deterministic Engine + Unverified Probabilistic Input = Deterministic Wrong Answer

| | |
|---|---|
| **Package** | `paramgate` `0.2.3` |
| **Python** | ≥ 3.10 |
| **License** | Apache-2.0 |
| **Specs** | [`docs/`](docs/README.md) (v2.2.0 + 2026-08-09 status) |
| **Pilot evidence** | [`reports/pilot_pack/PILOT_PACK.md`](reports/pilot_pack/PILOT_PACK.md) |

---

## What it does

1. **Ingest evidence** with dual-OCR consensus (PDF text + layout re-tokenizer; optional Tesseract).
2. **Ground claims** to verbatim spans and form anchors (no generative money values).
3. **Decide** `PASS` / `PASS_WITH_HUMAN` / `REFUSE` via quorum, OCR floor (≥ 0.98), and plausibility.
4. **Sign** a `ParameterManifest` (Ed25519) and optionally escalate human review.
5. **Enforce** the Group 3 boundary before any DAG runs — Python, gRPC, or C++ FlatBuffer entrypoint.

FinancePackBench and FinancePackBench-G4 provide synthetic SLA / adversarial suites for the gate.

---

## Install

```powershell
git clone https://github.com/insightitsGit/paramGate.git
cd paramGate
python -m pip install -e ".[dev]"
python scripts/generate_protos.py
python -m pytest -q
```

Optional extras:

```powershell
python -m pip install -e ".[dev,cuda,kms-azure]"
. .\scripts\setup_cuda_env.ps1   # Windows Numba NVVM/cudart shim (optional; auto on import)
```

| Extra | Purpose |
|-------|---------|
| `dev` | pytest, coverage, grpcio-tools |
| `cuda` | Numba + CUDA 12 NVVM/runtime wheels (requires NVIDIA GPU) |
| `kms-azure` | Azure Key Vault wrap for Ed25519 envelope keys (**preferred**) |
| `kms-aws` | boto3 for AWS KMS-envelope keys (optional) |
| `kms` | alias of `kms-azure` |

Azure Key Vault + CMake/OpenSSL on Azure DevOps: [`docs/handoff/AZURE_OPS.md`](docs/handoff/AZURE_OPS.md).

CLI entrypoint after install: `paramgate-gate`.

---

## Consume it (Python)

### Minimal end-to-end

```python
from paramgate import KeyRing, ParamGatePipeline, enforce_group3_boundary, GateDecision
from paramgate.router import DocumentPackage, IntentRouter
from paramgate.integrations import demo_capital_gains_dag

keyring = KeyRing.generate(key_id="local-dev-ed25519")

package = DocumentPackage(
    doc_id="1040.txt",
    pages=[
        "Form 1040 Tax Year 2024\n"
        "Line 1 Gross income: $470,000.00\n"
        "Line 11 Adjusted gross income: $450,000.00\n"
    ],
    form_type="IRS_FORM_1040",
    tax_year=2024,
)

# Group 4a: route → ingest + span extraction
routed = IntentRouter().run(package)

# Group 2 / 4b–4d: verify, decide gate, sign manifest
pipeline = ParamGatePipeline(keyring)
result = pipeline.run_on_evidence(
    evidence=routed.evidence,
    extraction=routed.extraction,
)

# Group 3 hard boundary (this is the security gate)
gate = enforce_group3_boundary(
    result.manifest,
    public_keys=keyring,
    expected_dag_id="capital_gains_v3",
)
if gate.decision is GateDecision.ACCEPT:
    receipt = demo_capital_gains_dag(gate.manifest)
    print(receipt)
else:
    print(gate.decision, gate.message)
```

### Pipeline with human escalation

```python
from paramgate.audit import EscalationQueue
from paramgate import ParamGatePipeline, KeyRing

keyring = KeyRing.generate()
queue = EscalationQueue(".escalation")
pipeline = ParamGatePipeline(keyring, escalation_queue=queue)
# PASS_WITH_HUMAN manifests are signed and auto-enqueued when a queue is attached.
```

### Decorator (DX only — not the security boundary)

```python
from paramgate import parameter_gated, KeyRing

keyring = KeyRing.load(".keys")

@parameter_gated(public_keys=keyring, expected_dag_id="capital_gains_v3")
def run_dag(*, manifest):
    return manifest.fields[0].value_fixed_micro
```

`@parameter_gated` calls `require_executable` for convenience. Production trust
must still go through `enforce_group3_boundary` / gRPC / the C++ binary.

### FlatBuffer wire format

```python
from paramgate.binary_codec import encode_manifest, decode_manifest
from paramgate.gate import enforce_group3_boundary

buf = encode_manifest(signed_manifest)
result = enforce_group3_boundary(buf, public_keys=keyring, expected_dag_id="capital_gains_v3")
```

Schema source of truth: [`schemas/paramgate.fbs`](schemas/paramgate.fbs).

---

## Gate model

### `GateStatus` (on the manifest)

| Status | Meaning |
|--------|---------|
| `PASS` | Span-grounded, plausibility OK, no disagreement, OCR ≥ 0.98, anchors OK |
| `PASS_WITH_HUMAN` | Immaterial disagreement (≤ $1k), low OCR, or anchors unverified |
| `REFUSE` | Not grounded, plausibility failure, or material disagreement (> $1k) |

### `GateDecision` (Group 3 boundary)

| Decision | When |
|----------|------|
| `ACCEPT` | `PASS`, or cleared `PASS_WITH_HUMAN` with valid human approval token |
| `ACCEPT_PENDING_HUMAN` | `PASS_WITH_HUMAN` awaiting review |
| `REJECT` | `REFUSE`, bad/missing clearance, or attestation/freshness/replay/dag failure |

Attestation, freshness (`signed_at_unix` skew, default 300s), and replay
(`ReplayGuard`) failures raise `GateError`.

---

## CLI

```powershell
# Keys
paramgate-gate gen-keys --out .keys --key-id local-dev-ed25519
paramgate-gate gen-hsm-key --out .hsm --key-id prod-ed25519          # software-HSM (encrypted at rest)
paramgate-gate gen-kms-key --out .kms --mode local --key-id kms-dev
# Azure (needs [kms-azure] + az login / Managed Identity):
# paramgate-gate gen-kms-key --out .kms --mode azure --kms-key-id https://<vault>.vault.azure.net/keys/<name>/<ver>

# Sign / verify manifests
paramgate-gate sign --keys .keys --manifest manifest.json --out signed.json
paramgate-gate sign --keys .keys --manifest manifest.json --out signed.fbs --flatbuffer
paramgate-gate verify --keys .keys --manifest signed.json --dag-id capital_gains_v3

# Bench & adversarial suites
paramgate-gate bench --packages 500
paramgate-gate latency --iterations 500          # host gate p99 SLO ≤ 15 ms
paramgate-gate g4-suite --out reports/g4 --fuzz 200

# Audit / escalation
paramgate-gate audit-replay --store .audit --receipt <id> --keys .keys
paramgate-gate escalation-list --queue .escalation
paramgate-gate materialize-pdf-corpus --out .corpus/pdf --packages 50
```

---

## gRPC Group 3 service

Proto: [`proto/paramgate_gate.proto`](proto/paramgate_gate.proto)  
Service: `paramgate.v1.Group3Gate` — `VerifyManifest`, `ExecuteDag`

```python
from paramgate.attestation import KeyRing
from paramgate.grpc_servicer import serve

serve(KeyRing.load(".keys"), bind="[::]:50051")
```

Clients send a FlatBuffer `ParameterManifest`. The servicer enforces the boundary
before any demo DAG execution.

---

## C++ FlatBuffer gate (optional)

Binary entrypoint that decodes the FlatBuffer, verifies Ed25519, and rejects
`REFUSE` / unsigned / bad-sig **before** DAG compute.

```powershell
powershell -File scripts/build_cpp_gate.ps1
# Requires CMake + OpenSSL + C++17
# Produces: cpp/gate/build/.../paramgate_gate_enforce
```

```powershell
paramgate_gate_enforce signed.fbs public.pem <key_id> capital_gains_v3
```

Pytest: `tests/test_cpp_gate_enforce.py` (unskipped when binaries are on `PARAMGATE_GATE_ENFORCE`).

### Proof / pilot CLIs

```powershell
paramgate-gate bench --require-cuda --packages 40
paramgate-gate bench-perf --out reports/perf
paramgate-gate bench-arch --out reports/arch_e2e
paramgate-gate bench-customer-llm --out reports/customer_llm   # needs Gemini key
paramgate-gate pilot-pack --out reports/pilot_pack
paramgate-gate compliance --out reports/compliance
```

---

## Layout

```
paramgate/           Python package (ingest, spans, quorum, gate, bench, cuda, llm, ops, keys)
cpp/gate/            C++ canonicalize + FlatBuffer Group 3 enforce
cuda/kernels/        Experimental .cu kernels
schemas/             paramgate.fbs (FlatBuffers schema)
proto/               gRPC Group3Gate
tests/               pytest suite
docs/                System design, implementation plan, G4 suite, handoffs
reports/             Generated proof / pilot / perf artifacts
scripts/             proto codegen, C++ build, CUDA env shim
```

---

## Documentation

| Doc | Role |
|-----|------|
| [docs/PARAMGATE_SYSTEM_DESIGN.md](docs/PARAMGATE_SYSTEM_DESIGN.md) | Architecture & threat model (**authority**) |
| [docs/PARAMGATE_IMPLEMENTATION_PLAN.md](docs/PARAMGATE_IMPLEMENTATION_PLAN.md) | Phases & SLAs |
| [docs/PARAMGATE_MASTER_SPECIFICATION.md](docs/PARAMGATE_MASTER_SPECIFICATION.md) | Executive index |
| [docs/FINANCEPACKBENCH_G4_ADVERSARIAL_SUITE.md](docs/FINANCEPACKBENCH_G4_ADVERSARIAL_SUITE.md) | Adversarial suite |
| [docs/FINANCEPACKBENCH_PROMPT_INJECTION_SEMANTICS.md](docs/FINANCEPACKBENCH_PROMPT_INJECTION_SEMANTICS.md) | Why inert injection can still `PASS` |
| [docs/handoff/](docs/handoff/README.md) | Agent handoffs + baselines |
| [docs/handoff/AZURE_OPS.md](docs/handoff/AZURE_OPS.md) | Azure Key Vault + CMake/OpenSSL on Azure |
| [reports/pilot_pack/PILOT_PACK.md](reports/pilot_pack/PILOT_PACK.md) | Latest pilot evidence pack |

---

## Honest scope notes

- **Security boundary** = `enforce_group3_boundary` / gRPC / C++ enforce — not `@parameter_gated` alone.
- **CUDA:** real device parity requires Numba + GPU (`backend="cuda"`). `cuda_sim` is a host predicate self-check for CI without a GPU. Prefer resident/warm path; never redefine kernels per request.
- **HSM:** `gen-hsm-key` is software encrypted-at-rest, not PKCS#11 hardware.
- **Corpus:** FinancePackBench + ugly corpus are deterministic synthetic packs; not a production customer-PDF library.
- **Prompt injection:** ParamGate is an execution trust gate for grounded parameters — see the injection semantics doc before claiming “injection defense.”

---

## License

Apache License 2.0 — see [LICENSE](LICENSE).

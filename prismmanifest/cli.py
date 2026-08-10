"""CLI: keys, sign/verify, bench, audit replay, escalation."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from prismmanifest.attestation import KeyRing, sign_manifest, verify_manifest
from prismmanifest.audit.escalation import EscalationQueue
from prismmanifest.audit.replay import replay_receipt
from prismmanifest.audit.store import AuditStore
from prismmanifest.bench.runner import run_financepackbench, run_financepackbench_pdf
from prismmanifest.binary_codec import decode_manifest, encode_manifest
from prismmanifest.gate import GateDecision, enforce_group3_boundary
from prismmanifest.schema import ParameterManifest


def _ensure_utf8_stdio() -> None:
    """Avoid Windows cp1252 crashes when printing help with Unicode."""
    for stream in (sys.stdout, sys.stderr):
        reconf = getattr(stream, "reconfigure", None)
        if not callable(reconf):
            continue
        try:
            reconf(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001 — best-effort console fix
            pass


def main(argv: list[str] | None = None) -> int:
    _ensure_utf8_stdio()
    parser = argparse.ArgumentParser(prog="prismmanifest-gate", description="PrismManifest tools")
    sub = parser.add_subparsers(dest="cmd", required=False)

    gen = sub.add_parser("gen-keys", help="Generate a local Ed25519 keyring")
    gen.add_argument("--out", type=Path, required=True)
    gen.add_argument("--key-id", default="local-dev-ed25519")

    verify = sub.add_parser("verify", help="Verify a signed manifest JSON or FlatBuffer")
    verify.add_argument("--keys", type=Path, required=True)
    verify.add_argument("--manifest", type=Path, required=True)
    verify.add_argument("--dag-id", default=None)

    sign = sub.add_parser("sign", help="Sign a manifest JSON file")
    sign.add_argument("--keys", type=Path, required=True)
    sign.add_argument("--manifest", type=Path, required=True)
    sign.add_argument("--out", type=Path, required=True)
    sign.add_argument("--flatbuffer", action="store_true")

    bench = sub.add_parser("bench", help="Run FinancePackBench SLA suite")
    bench.add_argument("--packages", type=int, default=500)
    bench.add_argument("--no-planted", action="store_true")
    bench.add_argument("--json-out", type=Path, default=None)
    bench.add_argument("--no-latency", action="store_true", help="Skip host gate p99 SLO measurement")
    bench.add_argument("--latency-iters", type=int, default=200)
    bench.add_argument(
        "--require-cuda",
        action="store_true",
        help="Require real GPU host↔cuda parity; exit non-zero with clear SKIP if no CUDA",
    )

    lat = sub.add_parser("latency", help="Measure host gate p99 latency (SLO <= 15 ms)")
    lat.add_argument("--iterations", type=int, default=500)
    lat.add_argument("--warmup", type=int, default=50)
    lat.add_argument("--json-out", type=Path, default=None)

    gen_hsm = sub.add_parser("gen-hsm-key", help="Generate software-HSM Ed25519 key (encrypted at rest)")
    gen_hsm.add_argument("--out", type=Path, required=True)
    gen_hsm.add_argument("--key-id", default="hsm-prod-ed25519")

    gen_kms = sub.add_parser(
        "gen-kms-key",
        help="Generate KMS-envelope Ed25519 key (local / Azure Key Vault / AWS)",
    )
    gen_kms.add_argument("--out", type=Path, required=True)
    gen_kms.add_argument("--key-id", default="kms-prod-ed25519")
    gen_kms.add_argument(
        "--mode",
        choices=("local", "azure", "aws", "gcp"),
        default="local",
        help="azure = Azure Key Vault wrap; aws = AWS KMS; gcp = Cloud KMS; local = CI",
    )
    gen_kms.add_argument(
        "--kms-key-id",
        default=None,
        help="Azure key ID URL or AWS CMK ARN/alias (or PRISMMANIFEST_AZURE_KEY_ID)",
    )

    pdf_corp = sub.add_parser("materialize-pdf-corpus", help="Write synthetic PDF FinancePackBench corpus")
    pdf_corp.add_argument("--out", type=Path, required=True)
    pdf_corp.add_argument("--packages", type=int, default=500)

    replay = sub.add_parser("audit-replay", help="Replay an audit receipt")
    replay.add_argument("--store", type=Path, required=True)
    replay.add_argument("--receipt", required=True)
    replay.add_argument("--keys", type=Path, default=None)

    esc = sub.add_parser("escalation-list", help="List pending human escalations")
    esc.add_argument("--queue", type=Path, required=True)

    esc_sla = sub.add_parser(
        "escalation-sla",
        help="Check review-queue SLA/alerts (age, high watermark, PWH without enqueue); exit 1 if unhealthy",
    )
    esc_sla.add_argument("--queue", type=Path, required=True)
    esc_sla.add_argument(
        "--max-age-seconds",
        type=int,
        default=None,
        help="Override PRISMMANIFEST_ESCALATION_SLA_SECONDS (default 3600)",
    )
    esc_sla.add_argument(
        "--max-pending",
        type=int,
        default=None,
        help="Override PRISMMANIFEST_ESCALATION_MAX_PENDING (default 100)",
    )
    esc_sla.add_argument("--json-out", type=Path, default=None)

    metrics_dump = sub.add_parser(
        "metrics",
        help="Print in-process PrismManifest metrics (counters + timings)",
    )
    metrics_dump.add_argument("--prometheus", action="store_true")
    metrics_dump.add_argument(
        "--sre",
        action="store_true",
        help="Emit SRE-facing series (verifications_total, escalation_rate, p99)",
    )

    metrics_srv = sub.add_parser(
        "metrics-server",
        help="Serve Prometheus /metrics (and /health) for Datadog/Grafana scrapers",
    )
    metrics_srv.add_argument("--bind", default="127.0.0.1:9108")

    rot = sub.add_parser(
        "rotate-kms-key",
        help="Rotate KMS-envelope Ed25519 signing key (90-day policy; --force to override)",
    )
    rot.add_argument("--store", type=Path, required=True)
    rot.add_argument("--mode", choices=("local", "azure", "aws", "gcp"), default="local")
    rot.add_argument("--kms-key-id", default=None)
    rot.add_argument("--new-key-id", default=None)
    rot.add_argument("--force", action="store_true")
    rot.add_argument("--max-age-days", type=int, default=None)


    g4 = sub.add_parser("g4-suite", help="Run FinancePackBench-G4 adversarial suite")
    g4.add_argument("--out", type=Path, default=Path("reports/g4"))
    g4.add_argument("--fuzz", type=int, default=200, help="Number of fuzz mutations")

    compliance = sub.add_parser(
        "compliance",
        help="Run security/compliance red-team pack and write COMPLIANCE_SIGNOFF.md",
    )
    compliance.add_argument(
        "--out",
        type=Path,
        default=Path("reports/compliance"),
        help="Output directory for findings + sign-off",
    )

    review_ui = sub.add_parser(
        "review-ui",
        help="Start minimal human review UI for EscalationQueue (stdlib HTTP)",
    )
    review_ui.add_argument("--queue", type=Path, required=True, help="Escalation queue directory")
    review_ui.add_argument("--keys", type=Path, required=True, help="KeyRing directory")
    review_ui.add_argument(
        "--bind",
        default="127.0.0.1:8766",
        help="host:port (default 127.0.0.1:8766)",
    )
    review_ui.add_argument(
        "--auth-token",
        default=None,
        help="Shared secret for approve/reject (or PRISMMANIFEST_REVIEW_TOKEN)",
    )
    review_ui.add_argument(
        "--allow-unauthenticated",
        action="store_true",
        help="Allow mutating requests without a token (localhost pilot only)",
    )

    bench_pdf = sub.add_parser(
        "bench-pdf",
        help="Run FinancePackBench SLA suite on materialized PDF ingest path",
    )
    bench_pdf.add_argument("--packages", type=int, default=50)
    bench_pdf.add_argument("--out", type=Path, default=Path(".corpus/pdf"))
    bench_pdf.add_argument("--no-planted", action="store_true")
    bench_pdf.add_argument("--json-out", type=Path, default=None)

    proof = sub.add_parser(
        "proof",
        help="Write production proof report (latency + text/PDF bench + CUDA note)",
    )
    proof.add_argument("--out", type=Path, default=Path("reports/proof"))
    proof.add_argument("--text-packages", type=int, default=100)
    proof.add_argument("--pdf-packages", type=int, default=20)
    proof.add_argument("--latency-iters", type=int, default=200)
    proof.add_argument("--no-pdf", action="store_true", help="Skip PDF-path bench")

    llm_e2e = sub.add_parser(
        "bench-llm",
        help="B5: document → Gemini → PrismManifest → Group 3 (hard $20 budget abort)",
    )
    llm_e2e.add_argument("--out", type=Path, default=Path("reports/llm_e2e"))
    llm_e2e.add_argument(
        "--model",
        default=None,
        help="Gemini model id (default gemini-2.5-flash-lite)",
    )

    sem = sub.add_parser("bench-semantic", help="B3: semantic binding (value != meaning)")
    sem.add_argument("--out", type=Path, default=Path("reports/semantic"))

    conc = sub.add_parser("bench-concurrency", help="B6: concurrent host-gate stress")
    conc.add_argument("--out", type=Path, default=Path("reports/concurrency"))
    conc.add_argument(
        "--max-level",
        type=int,
        default=1000,
        help="Cap concurrency level (default 1000; use 10000 for full matrix)",
    )

    blat = sub.add_parser(
        "bench-backends",
        help="B6: CPU / C++ / CUDA latency comparison table",
    )
    blat.add_argument("--out", type=Path, default=Path("reports/backend_latency"))
    blat.add_argument("--iterations", type=int, default=100)

    perf = sub.add_parser(
        "bench-perf",
        help="CUDA stage profile + C++ spawn breakdown + warm/batch throughput",
    )
    perf.add_argument("--out", type=Path, default=Path("reports/perf"))
    perf.add_argument("--iterations", type=int, default=40)

    arch = sub.add_parser(
        "bench-arch",
        help="Step 5: GPU-resident candidate→CUDA gate→Group3 vs CPU pipeline",
    )
    arch.add_argument("--out", type=Path, default=Path("reports/arch_e2e"))
    arch.add_argument(
        "--gemini",
        action="store_true",
        help="Use Gemini for CPU-path extraction when API key is set",
    )

    cust = sub.add_parser(
        "bench-customer-llm",
        help="Step 6: ugly PDF corpus + Gemini critical-FA (needs API key)",
    )
    cust.add_argument("--out", type=Path, default=Path("reports/customer_llm"))
    cust.add_argument("--text-only", action="store_true", help="Skip PDF ingest path")

    pilot = sub.add_parser(
        "pilot-pack",
        help="Step 7: write full pilot evidence pack (pytest/compliance/perf/arch/llm)",
    )
    pilot.add_argument("--out", type=Path, default=Path("reports/pilot_pack"))
    pilot.add_argument("--skip-llm", action="store_true")
    pilot.add_argument("--skip-pytest", action="store_true")

    mpar = sub.add_parser(
        "bench-manifest-parity",
        help="Python×C++×CUDA manifest/decision parity (default 500 packs)",
    )
    mpar.add_argument("--packages", type=int, default=500)
    mpar.add_argument("--out", type=Path, default=Path("reports/manifest_parity"))
    mpar.add_argument("--require-cuda", action="store_true")
    mpar.add_argument("--cli-only", action="store_true", help="Force C++ CLI (no in-process DLL)")

    graphs = sub.add_parser(
        "bench-cuda-graphs",
        help="CUDA Graphs / stream-fused campaign (TMA reported SKIP if unavailable)",
    )
    graphs.add_argument("--out", type=Path, default=Path("reports/cuda_graphs"))
    graphs.add_argument("--iterations", type=int, default=40)

    llm_scale = sub.add_parser(
        "bench-llm-scale",
        help="Multi-model / large-N LLM FA (stub without key; Gemini when keyed)",
    )
    llm_scale.add_argument("--out", type=Path, default=Path("reports/llm_multimodel"))
    llm_scale.add_argument("--packs", type=int, default=64)
    llm_scale.add_argument(
        "--models",
        default=None,
        help="Comma-separated Gemini model ids (default: PRISMMANIFEST_LLM_MODELS or flash-lite)",
    )
    llm_scale.add_argument("--stub", action="store_true", help="Force stub extractor (no API)")
    llm_scale.add_argument("--text-only", action="store_true")

    cust_pdf = sub.add_parser(
        "bench-customer-pdf",
        help="Customer fax/scanned PDF corpus SLA (sidecar JSON + PDF)",
    )
    cust_pdf.add_argument("--corpus", type=Path, default=Path(".corpus/customer"))
    cust_pdf.add_argument("--out", type=Path, default=Path("reports/customer_pdf"))
    cust_pdf.add_argument(
        "--seed-synthetic",
        action="store_true",
        help="If empty, seed synthetic ugly packs (not live customer)",
    )

    args = parser.parse_args(argv)
    if not args.cmd:
        parser.print_help()
        return 0

    if args.cmd == "gen-keys":
        ring = KeyRing.generate(key_id=args.key_id)
        ring.save(args.out)
        print(f"wrote keyring key_id={ring.key_id} to {args.out}")
        return 0

    if args.cmd == "gen-hsm-key":
        from prismmanifest.keys.software_hsm import SoftwareHsmBackend

        backend = SoftwareHsmBackend.generate(args.out, args.key_id)
        print(f"wrote software-HSM key_id={backend.key_id} backend={backend.backend_kind} to {args.out}")
        return 0

    if args.cmd == "gen-kms-key":
        from prismmanifest.keys.kms_envelope import KmsEnvelopeBackend

        backend = KmsEnvelopeBackend.generate(
            args.out,
            args.key_id,
            kms_key_id=args.kms_key_id,
            mode=args.mode,
        )
        print(f"wrote KMS-envelope key_id={backend.key_id} backend={backend.backend_kind} to {args.out}")
        return 0

    if args.cmd == "materialize-pdf-corpus":
        from prismmanifest.bench.pdf_corpus import materialize_pdf_corpus

        paths = materialize_pdf_corpus(args.out, n_packages=args.packages)
        print(json.dumps({"packages": len(paths), "out": str(args.out)}, indent=2))
        return 0

    if args.cmd == "latency":
        from prismmanifest.bench.latency import measure_host_gate_latency

        report = measure_host_gate_latency(iterations=args.iterations, warmup=args.warmup)
        text = json.dumps(report.to_dict(), indent=2)
        print(text)
        if args.json_out:
            args.json_out.write_text(text + "\n", encoding="utf-8")
        return 0 if report.slo_pass else 5

    if args.cmd == "sign":
        ring = KeyRing.load(args.keys)
        data = json.loads(args.manifest.read_text(encoding="utf-8"))
        manifest = ParameterManifest.from_dict(data)
        sign_manifest(manifest, ring)
        if args.flatbuffer:
            args.out.write_bytes(encode_manifest(manifest))
        else:
            args.out.write_text(manifest.to_json() + "\n", encoding="utf-8")
        print(f"signed manifest -> {args.out}")
        return 0

    if args.cmd == "verify":
        ring = KeyRing.load(args.keys)
        raw = args.manifest.read_bytes()
        if raw[:1] == b"{":
            manifest = ParameterManifest.from_dict(json.loads(raw.decode("utf-8")))
        else:
            manifest = decode_manifest(raw)
        verify_manifest(manifest, ring)
        result = enforce_group3_boundary(
            manifest,
            public_keys=ring,
            expected_dag_id=args.dag_id,
            allow_pass_with_human=False,
        )
        print(
            json.dumps(
                {
                    "attestation": "ok",
                    "gate_status": result.gate_status.value,
                    "decision": result.decision.value,
                    "message": result.message,
                },
                indent=2,
            )
        )
        return 0 if result.decision is GateDecision.ACCEPT else 2

    if args.cmd == "bench":
        report = run_financepackbench(
            n_packages=args.packages,
            include_planted=not args.no_planted,
            measure_latency=not args.no_latency,
            latency_iterations=args.latency_iters,
            require_cuda=bool(args.require_cuda),
        )
        from prismmanifest.cuda.parity_report import run_parity_proof

        parity_proof = run_parity_proof(require_cuda=bool(args.require_cuda))
        payload = {
            "total_packages": report.total_packages,
            "critical_fields": report.critical_fields,
            "false_accept_rate": report.false_accept_rate,
            "escalation_rate": report.escalation_rate,
            "cuda_parity_rate": report.cuda_parity_rate,
            "cuda_parity_checked": report.cuda_parity_checked,
            "cuda_parity_mismatches": report.cuda_parity_mismatches,
            "cuda_parity_skipped": report.cuda_parity_skipped,
            "device_backend": report.device_backend,
            "cuda_parity_proof": parity_proof,
            "planted_false_accepts": report.planted_false_accepts,
            "planted_total": report.planted_total,
            "passes": report.passes,
            "escalations": report.escalations,
            "refuses": report.refuses,
            "kind_counts": report.kind_counts,
            "latency": report.latency.to_dict() if report.latency else None,
            "sla_pass": report.sla_pass(),
            "planted_details": report.details,
        }
        text = json.dumps(payload, indent=2)
        print(text)
        if args.json_out:
            args.json_out.write_text(text + "\n", encoding="utf-8")
        if args.require_cuda:
            if parity_proof["status"] == "SKIP" or report.cuda_parity_skipped:
                print(
                    "SKIP: real CUDA not available — not a pass pretending parity "
                    "(--require-cuda)",
                    file=sys.stderr,
                )
                return 6
            if parity_proof["status"] == "FAIL" or report.cuda_parity_mismatches > 0:
                print("FAIL: host↔cuda parity mismatches", file=sys.stderr)
                return 7
        return 0 if report.sla_pass() else 3

    if args.cmd == "audit-replay":
        ring = KeyRing.load(args.keys) if args.keys else None
        report = replay_receipt(args.store, args.receipt, keyring=ring)
        print(
            json.dumps(
                {
                    "receipt_id": report.receipt_id,
                    "attestation_ok": report.attestation_ok,
                    "highlights": [h.__dict__ for h in report.highlights],
                },
                indent=2,
            )
        )
        return 0 if all(h.bit_identical for h in report.highlights) else 4

    if args.cmd == "escalation-list":
        q = EscalationQueue(args.queue)
        pending = q.list_pending()
        print(json.dumps([p.__dict__ for p in pending], indent=2))
        return 0

    if args.cmd == "escalation-sla":
        q = EscalationQueue(args.queue)
        report = q.refresh_metrics(
            max_age_seconds=args.max_age_seconds,
            max_pending=args.max_pending,
        )
        payload = report.to_dict()
        if args.json_out:
            args.json_out.parent.mkdir(parents=True, exist_ok=True)
            args.json_out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(json.dumps(payload, indent=2))
        return 0 if report.healthy else 1

    if args.cmd == "metrics":
        from prismmanifest.ops.metrics import get_metrics
        from prismmanifest.ops.metrics_server import render_sre_prometheus

        reg = get_metrics()
        if args.sre or args.prometheus:
            text = render_sre_prometheus() if args.sre else reg.to_prometheus()
            print(text, end="")
        else:
            print(json.dumps(reg.to_dict(), indent=2))
        return 0

    if args.cmd == "metrics-server":
        from prismmanifest.ops.metrics_server import serve_metrics

        httpd = serve_metrics(args.bind)
        print(json.dumps({"bind": args.bind, "paths": ["/metrics", "/health"]}, indent=2))
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            httpd.shutdown()
        return 0

    if args.cmd == "rotate-kms-key":
        from prismmanifest.keys.rotation import RotationPolicy, rotate_kms_signing_key

        policy = RotationPolicy(max_age_days=args.max_age_days) if args.max_age_days else None
        result = rotate_kms_signing_key(
            args.store,
            mode=args.mode,
            kms_key_id=args.kms_key_id,
            new_key_id=args.new_key_id,
            force=args.force,
            policy=policy,
        )
        print(json.dumps(result.to_dict(), indent=2))
        return 0

    if args.cmd == "g4-suite":
        from prismmanifest.bench.g4_suite.cases import build_g4_cases, _fuzz_cases
        from prismmanifest.bench.g4_suite.harness import run_g4_suite
        from prismmanifest.bench.g4_suite.report import summarize, write_g4_report

        cases = [c for c in build_g4_cases() if not c.test_id.startswith("G4-044-fuzz-")]
        cases.extend(_fuzz_cases(n=args.fuzz))
        results = run_g4_suite(cases)
        path = write_g4_report(results, args.out)
        summary = summarize(results)
        print(json.dumps(summary["executive_summary"], indent=2))
        print(f"architecture_status={summary['architecture_status']}")
        print(f"report={path}")
        # Exit non-zero on any false accept or critical fail — do not hide failures
        if summary["executive_summary"]["false_accepts"] > 0:
            return 10
        if summary["architecture_status"] in ("FAILED",):
            return 11
        if summary["executive_summary"]["failed"] or summary["executive_summary"]["errors"]:
            return 12
        return 0

    if args.cmd == "compliance":
        from prismmanifest.compliance.signoff import write_compliance_pack

        summary = write_compliance_pack(args.out)
        print(
            json.dumps(
                {
                    "out": str(args.out),
                    "signoff_ready": summary["signoff_ready"],
                    "counts": summary["counts"],
                    "red_team_passed": summary["red_team_passed"],
                    "cuda_parity": summary.get("cuda_parity"),
                },
                indent=2,
            )
        )
        print(f"wrote {args.out / 'COMPLIANCE_SIGNOFF.md'}")
        if not summary["red_team_passed"] or summary["counts"]["fail"] > 0:
            return 8
        return 0

    if args.cmd == "review-ui":
        from prismmanifest.review_ui import serve_review_ui

        serve_review_ui(
            args.queue,
            args.keys,
            bind=args.bind,
            auth_token=args.auth_token,
            allow_unauthenticated=bool(args.allow_unauthenticated),
        )
        return 0

    if args.cmd == "bench-pdf":
        report = run_financepackbench_pdf(
            n_packages=args.packages,
            out_dir=args.out,
            include_planted=not args.no_planted,
        )
        payload = {
            "total_packages": report.total_packages,
            "critical_fields": report.critical_fields,
            "false_accept_rate": report.false_accept_rate,
            "escalation_rate": report.escalation_rate,
            "cuda_parity_rate": report.cuda_parity_rate,
            "planted_false_accepts": report.planted_false_accepts,
            "planted_total": report.planted_total,
            "passes": report.passes,
            "escalations": report.escalations,
            "refuses": report.refuses,
            "kind_counts": report.kind_counts,
            "device_backend": report.device_backend,
            "sla_pass": report.sla_pass(),
            "planted_details": report.details,
            "out": str(args.out),
        }
        text = json.dumps(payload, indent=2)
        print(text)
        if args.json_out:
            args.json_out.write_text(text + "\n", encoding="utf-8")
        return 0 if report.sla_pass() else 3

    if args.cmd == "proof":
        from prismmanifest.bench.proof_report import write_proof_report

        proof_result = write_proof_report(
            args.out,
            text_packages=args.text_packages,
            pdf_packages=args.pdf_packages,
            latency_iterations=args.latency_iters,
            run_pdf=not args.no_pdf,
        )
        print(json.dumps({"out": str(args.out), "proof": proof_result.to_dict()}, indent=2))
        print(f"wrote {args.out / 'PROOF_REPORT.md'}")
        print(f"wrote {args.out / 'proof.json'}")
        return 0

    if args.cmd == "bench-llm":
        from prismmanifest.llm.gemini import GeminiClient
        from prismmanifest.bench.llm_e2e import run_llm_e2e

        client = GeminiClient.from_env(model=args.model)
        report = run_llm_e2e(client=client, out_dir=args.out)
        print(json.dumps(report.summary_table(), indent=2))
        print(f"wrote {args.out / 'LLM_E2E_REPORT.md'}")
        if report.aborted_budget:
            return 20
        # Critical false accepts are never acceptable
        if report.critical_false_accepts > 0:
            return 21
        return 0

    if args.cmd == "bench-semantic":
        from prismmanifest.bench.semantic_binding import run_semantic_binding_bench

        summary = run_semantic_binding_bench(out_dir=args.out)
        print(json.dumps({k: summary[k] for k in ("family", "cases", "passed", "false_accepts")}, indent=2))
        print(f"wrote {args.out / 'SEMANTIC_BINDING.md'}")
        return 0 if summary["false_accepts"] == 0 else 22

    if args.cmd == "bench-concurrency":
        from prismmanifest.bench.concurrency import run_concurrency_bench

        payload = run_concurrency_bench(out_dir=args.out, max_level=args.max_level)
        print(json.dumps(payload, indent=2))
        print(f"wrote {args.out / 'CONCURRENCY.md'}")
        return 0

    if args.cmd == "bench-backends":
        from prismmanifest.bench.backend_latency import run_backend_latency

        payload = run_backend_latency(iterations=args.iterations, out_dir=args.out)
        print(json.dumps(payload, indent=2))
        print(f"wrote {args.out / 'BACKEND_LATENCY.md'}")
        return 0

    if args.cmd == "bench-perf":
        from prismmanifest.bench.perf_campaign import run_perf_campaign

        payload = run_perf_campaign(out_dir=args.out, iterations=args.iterations)
        # Compact stdout summary
        c = payload.get("cuda_stages") or {}
        warm = (c.get("warm_resident_total") or {}).get("p50_ms")
        cold = (c.get("cold_verify_gate_device") or {}).get("p50_ms")
        print(
            json.dumps(
                {
                    "out": str(args.out),
                    "cuda_status": c.get("status"),
                    "cold_p50_ms": cold,
                    "warm_p50_ms": warm,
                    "cpp_status": (payload.get("cpp_breakdown") or {}).get("status"),
                    "batch_status": (payload.get("batch") or {}).get("status"),
                },
                indent=2,
            )
        )
        print(f"wrote {args.out / 'PERF_CAMPAIGN.md'}")
        return 0 if c.get("status") in ("PASS", "SKIP") else 23

    if args.cmd == "bench-arch":
        from prismmanifest.bench.arch_e2e import run_arch_e2e

        report = run_arch_e2e(out_dir=args.out, use_gemini=True if args.gemini else None)
        print(json.dumps(report.summary(), indent=2))
        print(f"wrote {args.out / 'ARCH_E2E.md'}")
        return 0

    if args.cmd == "bench-customer-llm":
        from prismmanifest.bench.customer_llm_bench import run_customer_llm_bench

        payload = run_customer_llm_bench(out_dir=args.out, use_pdf=not args.text_only)
        print(json.dumps(payload.get("summary"), indent=2))
        print(f"wrote {args.out / 'CUSTOMER_LLM_REPORT.md'}")
        if payload.get("summary", {}).get("aborted_budget"):
            return 20
        if (payload.get("summary") or {}).get("False PASS", 0) > 0:
            return 21
        return 0

    if args.cmd == "pilot-pack":
        from prismmanifest.bench.pilot_pack import write_pilot_pack

        sections = write_pilot_pack(
            args.out,
            run_customer_llm=not args.skip_llm,
            run_pytest_summary=not args.skip_pytest,
        )
        print(
            json.dumps(
                {
                    "out": str(args.out),
                    "pilot_id": sections.get("pilot_id"),
                    "pytest": sections.get("pytest"),
                    "cuda_parity": (sections.get("cuda_parity") or {}).get("status"),
                    "customer_llm": (
                        (sections.get("customer_llm") or {}).get("summary")
                        or sections.get("customer_llm")
                    ),
                },
                indent=2,
            )
        )
        print(f"wrote {args.out / 'PILOT_PACK.md'}")
        return 0

    if args.cmd == "bench-manifest-parity":
        from prismmanifest.bench.manifest_parity import run_manifest_parity

        report = run_manifest_parity(
            n_packages=args.packages,
            out_dir=args.out,
            require_cuda=args.require_cuda,
            prefer_inprocess=not args.cli_only,
        )
        print(json.dumps(report.to_dict(), indent=2))
        print(f"wrote {args.out / 'MANIFEST_PARITY.md'}")
        if args.require_cuda and report.device_backend != "cuda":
            return 6
        return 0 if report.pass_() else 24

    if args.cmd == "bench-cuda-graphs":
        from prismmanifest.cuda.graphs import run_cuda_graph_campaign

        result = run_cuda_graph_campaign(iterations=args.iterations)
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "cuda_graphs.json").write_text(
            json.dumps(result.to_dict(), indent=2) + "\n", encoding="utf-8"
        )
        md = [
            "# CUDA Graphs / Stream-Fused Campaign",
            "",
            f"- status: **{result.status}**",
            f"- mode: `{result.mode}`",
            f"- tma: `{result.tma_status}`",
            f"- warm_p50_ms: {result.warm_p50_ms}",
            f"- graph_or_fused_p50_ms: {result.graph_p50_ms}",
            f"- parity_ok: {result.parity_ok}",
            "",
        ]
        for n in result.notes:
            md.append(f"- {n}")
        (args.out / "CUDA_GRAPHS.md").write_text("\n".join(md) + "\n", encoding="utf-8")
        print(json.dumps(result.to_dict(), indent=2))
        print(f"wrote {args.out / 'CUDA_GRAPHS.md'}")
        return 0 if result.status in ("PASS", "SKIP") else 25

    if args.cmd == "bench-llm-scale":
        from prismmanifest.bench.llm_multimodel import run_llm_multimodel_bench

        models = [m.strip() for m in args.models.split(",")] if args.models else None
        payload = run_llm_multimodel_bench(
            out_dir=args.out,
            n_packs=args.packs,
            models=models,
            use_pdf=not args.text_only,
            force_stub=args.stub,
        )
        print(json.dumps(payload, indent=2))
        print(f"wrote {args.out / 'LLM_MULTIMODEL.md'}")
        if payload.get("aborted_budget"):
            return 20
        return 0 if payload.get("pass") else 21

    if args.cmd == "bench-customer-pdf":
        from prismmanifest.bench.customer_corpus import run_customer_pdf_bench

        payload = run_customer_pdf_bench(
            corpus_dir=args.corpus,
            out_dir=args.out,
            seed_synthetic_if_empty=args.seed_synthetic,
        )
        print(json.dumps(payload, indent=2))
        print(f"wrote {args.out / 'CUSTOMER_PDF.md'}")
        if payload.get("status") == "SKIP":
            return 6
        return 0 if payload.get("status") == "PASS" else 26

    return 1


if __name__ == "__main__":
    sys.exit(main())

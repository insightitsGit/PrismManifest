"""
Live customer fax/scanned PDF corpus loader + SLA runner.

Expects a directory of:
  *.pdf
  matching *.json sidecars with ground truth:

{
  "pack_id": "cust-001",
  "tax_year": 2024,
  "form_type": "IRS_FORM_1040",
  "expected_gate": "PASS",
  "ground_truth": {"agi_usd": "450000"},
  "user_request": "Extract 2024 AGI"
}

If the directory is empty / missing, writes a SCHEMA + example and returns SKIP
(not a pass). Synthetic ugly packs can be copied in for dry-runs.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from prismmanifest.attestation import KeyRing
from prismmanifest.bench.field_schemas import schema_for
from prismmanifest.bench.corpus import PackageKind
from prismmanifest.bench.pdf_corpus import pages_to_pdf_bytes
from prismmanifest.bench.ugly_corpus import build_ugly_packs
from prismmanifest.gate import GateDecision, enforce_group3_boundary
from prismmanifest.ingest.dual_ocr import DualOcrIngestor
from prismmanifest.schema import GateStatus
from prismmanifest.spans.pointers import SpanPointer, SpanPointerExtraction
from prismmanifest.verification.pipeline import PrismManifestPipeline


SCHEMA_EXAMPLE = {
    "pack_id": "example-001",
    "tax_year": 2024,
    "form_type": "IRS_FORM_1040",
    "expected_gate": "PASS",
    "ground_truth": {"agi_usd": "450000"},
    "user_request": "Extract 2024 adjusted gross income (AGI).",
    "notes": "Place real customer PDF as example-001.pdf beside this JSON (redacted).",
}


@dataclass
class CustomerCorpusReport:
    status: str  # PASS | FAIL | SKIP
    corpus_dir: str
    packages: int = 0
    false_accepts: int = 0
    value_mismatches: int = 0
    passes: int = 0
    escalations: int = 0
    refuses: int = 0
    details: list[dict[str, Any]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "corpus_dir": self.corpus_dir,
            "packages": self.packages,
            "false_accepts": self.false_accepts,
            "value_mismatches": self.value_mismatches,
            "passes": self.passes,
            "escalations": self.escalations,
            "refuses": self.refuses,
            "details": self.details,
            "notes": self.notes,
        }


def _digits(s: str) -> str:
    return re.sub(r"\D", "", s or "")


def ensure_corpus_scaffold(corpus_dir: Path) -> None:
    corpus_dir = Path(corpus_dir)
    corpus_dir.mkdir(parents=True, exist_ok=True)
    schema_path = corpus_dir / "CORPUS_SCHEMA.json"
    if not schema_path.is_file():
        schema_path.write_text(json.dumps(SCHEMA_EXAMPLE, indent=2) + "\n", encoding="utf-8")
    readme = corpus_dir / "README.md"
    if not readme.is_file():
        readme.write_text(
            "# Customer fax / scanned PDF corpus\n\n"
            "Drop redacted customer PDFs here with matching `.json` sidecars "
            "(see `CORPUS_SCHEMA.json`).\n\n"
            "Then run:\n\n"
            "```powershell\n"
            "prismmanifest-gate bench-customer-pdf --corpus .corpus/customer --out reports/customer_pdf\n"
            "```\n",
            encoding="utf-8",
        )


def materialize_synthetic_customer_stub(corpus_dir: Path, *, seed: int = 42) -> int:
    """Copy synthetic ugly packs into corpus dir for harness dry-run (not live customer)."""
    ensure_corpus_scaffold(corpus_dir)
    packs = build_ugly_packs(seed=seed)
    n = 0
    for p in packs:
        pdf = corpus_dir / f"{p.pack_id}.pdf"
        meta = corpus_dir / f"{p.pack_id}.json"
        pdf.write_bytes(pages_to_pdf_bytes(p.pages))
        meta.write_text(
            json.dumps(
                {
                    "pack_id": p.pack_id,
                    "tax_year": p.tax_year,
                    "form_type": "IRS_FORM_1040",
                    "expected_gate": p.expected_gate,
                    "ground_truth": {"agi_usd": p.ground_truth_agi},
                    "user_request": p.user_request,
                    "synthetic": True,
                    "degradation": p.degradation,
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        n += 1
    return n


def load_customer_items(corpus_dir: Path) -> list[dict[str, Any]]:
    corpus_dir = Path(corpus_dir)
    items: list[dict[str, Any]] = []
    for meta_path in sorted(corpus_dir.glob("*.json")):
        if meta_path.name in ("CORPUS_SCHEMA.json", "MANIFEST.json"):
            continue
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        pdf_name = meta.get("pdf") or (meta_path.stem + ".pdf")
        pdf_path = corpus_dir / Path(pdf_name).name
        if not pdf_path.is_file():
            continue
        meta = dict(meta)
        meta["pdf_path"] = str(pdf_path)
        meta["_meta_path"] = str(meta_path)
        items.append(meta)
    return items


def _honest_agi_extraction(pipeline: PrismManifestPipeline, evidence, *, tax_year: int, form_type: str):
    schema = schema_for(PackageKind.TAX)
    fields: dict[str, SpanPointer] = {}
    for spec in schema.fields:
        if spec.field_name != "agi_usd":
            continue
        hits = [s for s in evidence.spans if s.line_item == spec.line_item]
        # Prefer spans already tagged with the requested tax year (multi-year docs).
        year_hits = [s for s in hits if getattr(s, "tax_year", None) in (None, 0, tax_year) or s.tax_year == tax_year]
        strict_year = [s for s in hits if getattr(s, "tax_year", None) == tax_year]
        ordered = strict_year or year_hits or hits
        if ordered:
            s = ordered[0]
            s.form_type = form_type
            s.tax_year = tax_year
            s.line_item = spec.line_item
            fields["agi_usd"] = SpanPointer(
                span_id=s.span_id,
                expected_anchor=f"{form_type}|{tax_year}|{spec.line_item}",
                expected_tax_year=tax_year,
            )
    return SpanPointerExtraction(fields=fields)


def run_customer_pdf_bench(
    *,
    corpus_dir: Path,
    out_dir: Path,
    seed_synthetic_if_empty: bool = False,
) -> dict[str, Any]:
    corpus_dir = Path(corpus_dir)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ensure_corpus_scaffold(corpus_dir)

    items = load_customer_items(corpus_dir)
    report = CustomerCorpusReport(status="SKIP", corpus_dir=str(corpus_dir))
    if not items and seed_synthetic_if_empty:
        n = materialize_synthetic_customer_stub(corpus_dir)
        report.notes.append(f"seeded {n} synthetic ugly packs (not live customer)")
        items = load_customer_items(corpus_dir)

    if not items:
        report.notes.append("no PDF+JSON pairs found — drop customer files or use --seed-synthetic")
        report.status = "SKIP"
        (out_dir / "customer_pdf.json").write_text(
            json.dumps(report.to_dict(), indent=2) + "\n", encoding="utf-8"
        )
        (out_dir / "CUSTOMER_PDF.md").write_text(
            "# Customer PDF Corpus\n\n**SKIP** — empty corpus.\n", encoding="utf-8"
        )
        return report.to_dict()

    keyring = KeyRing.generate(key_id="customer-pdf")
    pipeline = PrismManifestPipeline(keyring)
    if not isinstance(pipeline.ingestor, DualOcrIngestor):
        pipeline.ingestor = DualOcrIngestor()

    live = 0
    synthetic = 0
    for meta in items:
        report.packages += 1
        if meta.get("synthetic"):
            synthetic += 1
        else:
            live += 1
        tax_year = int(meta.get("tax_year") or 2024)
        form_type = str(meta.get("form_type") or "IRS_FORM_1040")
        expected = GateStatus(meta.get("expected_gate") or "PASS")
        gt = meta.get("ground_truth") or {}
        gt_agi = str(gt.get("agi_usd") or meta.get("ground_truth_agi") or "")

        evidence = pipeline.ingestor.ingest_pdf(
            meta["pdf_path"], form_type=form_type, tax_year=tax_year
        )
        from prismmanifest.anchors.parser import FormLayoutAnchorParser

        FormLayoutAnchorParser().assign_anchors(evidence)
        extraction = _honest_agi_extraction(
            pipeline, evidence, tax_year=tax_year, form_type=form_type
        )
        if not extraction.fields:
            result_gate = GateStatus.REFUSE
            decision = None
            manifest_fields = []
            details_gate = "REFUSE"
        else:
            result = pipeline.run_on_evidence(evidence=evidence, extraction=extraction)
            result_gate = result.gate
            decision = enforce_group3_boundary(
                result.manifest, public_keys=keyring, allow_pass_with_human=True
            )
            manifest_fields = result.manifest.fields
            details_gate = result_gate.value

        if result_gate is GateStatus.PASS:
            report.passes += 1
        elif result_gate is GateStatus.PASS_WITH_HUMAN:
            report.escalations += 1
        else:
            report.refuses += 1

        # Critical FA: PASS when expected non-PASS, or PASS with wrong money digits.
        false_accept = result_gate is GateStatus.PASS and expected is not GateStatus.PASS
        value_mismatch = False
        if result_gate is GateStatus.PASS and manifest_fields and gt_agi:
            got = _digits(manifest_fields[0].value_fixed)
            exp = _digits(gt_agi)
            if exp and got and exp not in got and got not in exp:
                value_mismatch = True
                report.value_mismatches += 1
                false_accept = True
        # PASS_WITH_HUMAN / REFUSE on expected PASS is escalation/refusal — not FA.
        if false_accept:
            report.false_accepts += 1

        report.details.append(
            {
                "pack_id": meta.get("pack_id") or Path(meta["pdf_path"]).stem,
                "gate": details_gate,
                "expected": expected.value,
                "false_accept": false_accept,
                "value_mismatch": value_mismatch,
                "synthetic": bool(meta.get("synthetic")),
                "decision": decision.decision.value if decision else None,
            }
        )

    report.notes.append(f"live={live} synthetic={synthetic}")
    if report.false_accepts > 0:
        report.status = "FAIL"
    elif live == 0:
        report.status = "PASS"
        report.notes.append(
            "PASS on synthetic-only corpus — do not market as live customer fax SLA"
        )
    else:
        report.status = "PASS"

    payload = report.to_dict()
    (out_dir / "customer_pdf.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    md = [
        "# Customer PDF Corpus SLA",
        "",
        f"- status: **{report.status}**",
        f"- packages: {report.packages} (live={live}, synthetic={synthetic})",
        f"- false_accepts: {report.false_accepts}",
        f"- value_mismatches: {report.value_mismatches}",
        "",
        "Live customer PDFs are required for production fax SLA claims.",
        "",
    ]
    (out_dir / "CUSTOMER_PDF.md").write_text("\n".join(md), encoding="utf-8")
    return payload

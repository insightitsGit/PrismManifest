"""
Prometheus /metrics HTTP endpoint + optional OpenTelemetry bridge.

Exposes SRE-facing series for Datadog / Grafana / CloudWatch scrapers:

  prismmanifest_verifications_total{gate="PASS|PASS_WITH_HUMAN|REFUSE"}
  prismmanifest_escalation_rate_percent
  prismmanifest_p99_latency_seconds
  prismmanifest_ocr_confidence_bucket / distribution helpers
"""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse

from prismmanifest.ops.metrics import get_metrics
from prismmanifest.ops.telemetry import record_review_action


def render_sre_prometheus() -> str:
    """Compose Prometheus text including recommended SRE metric names."""
    reg = get_metrics()
    data = reg.to_dict()
    counters = data["counters"]
    timings = data["timings"]
    lines: list[str] = []

    # Recommended verification totals by gate label.
    for gate, key in (
        ("PASS", "gate.pass"),
        ("PASS_WITH_HUMAN", "gate.pass_with_human"),
        ("REFUSE", "gate.refuse"),
    ):
        lines.append(
            f'prismmanifest_verifications_total{{gate="{gate}"}} {int(counters.get(key, 0))}'
        )

    decisions = int(counters.get("gate.decisions", 0))
    pwh = int(counters.get("gate.pass_with_human", 0))
    rate = (100.0 * pwh / decisions) if decisions else 0.0
    lines.append(f"prismmanifest_escalation_rate_percent {rate:.4f}")

    # Prefer host-gate latency timing if present; else any observed p99.
    p99_ms = None
    for name in (
        "escalation.time_to_decision",
        "host_gate_verify",
        "gate_verify",
        "pipeline.run",
        "enforce",
    ):
        stats = timings.get(name)
        if stats:
            p99_ms = float(stats["p99_ms"])
            break
    if p99_ms is None and timings:
        p99_ms = float(next(iter(timings.values()))["p99_ms"])
    lines.append(f"prismmanifest_p99_latency_seconds {(p99_ms or 0.0) / 1000.0:.9f}")

    ttd = timings.get("escalation.time_to_decision")
    if ttd:
        lines.append(f"prismmanifest_escalation_time_to_decision_p50_seconds {ttd['p50_ms'] / 1000.0:.6f}")
        lines.append(f"prismmanifest_escalation_time_to_decision_p99_seconds {ttd['p99_ms'] / 1000.0:.6f}")

    # OCR confidence distribution from histogram buckets (if recorded).
    for bucket in ("lt_0_90", "0_90_0_98", "ge_0_98"):
        lines.append(
            f'prismmanifest_ocr_confidence_bucket{{le="{bucket}"}} '
            f"{int(counters.get(f'ocr.confidence.{bucket}', 0))}"
        )
    lines.append(
        f"prismmanifest_ocr_confidence_samples {int(counters.get('ocr.confidence.samples', 0))}"
    )

    # Full registry dump (sanitized) for deep dashboards.
    lines.append(reg.to_prometheus().rstrip("\n"))
    return "\n".join(lines) + "\n"


def record_ocr_confidence(confidence: float) -> None:
    """Bucket OCR confidence for distribution metrics."""
    m = get_metrics()
    m.incr("ocr.confidence.samples")
    c = float(confidence)
    if c < 0.90:
        m.incr("ocr.confidence.lt_0_90")
    elif c < 0.98:
        m.incr("ocr.confidence.0_90_0_98")
    else:
        m.incr("ocr.confidence.ge_0_98")


def push_otel_metrics(*, endpoint: str | None = None) -> dict[str, Any]:
    """
    Best-effort OpenTelemetry push using opentelemetry-sdk if installed.

    Returns status dict; never raises for missing OTEL packages.
    """
    try:
        from opentelemetry import metrics as otel_metrics  # type: ignore
        from opentelemetry.sdk.metrics import MeterProvider  # type: ignore
        from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader  # type: ignore
    except ImportError:
        return {"status": "SKIP", "reason": "opentelemetry-sdk not installed"}

    try:
        from opentelemetry.exporter.otlp.proto.http.metric_exporter import (  # type: ignore
            OTLPMetricExporter,
        )
    except ImportError:
        OTLPMetricExporter = None  # type: ignore

    counters = get_metrics().to_dict()["counters"]
    # Minimal in-process meter that records current counter snapshots once.
    if OTLPMetricExporter is not None and endpoint:
        reader = PeriodicExportingMetricReader(OTLPMetricExporter(endpoint=endpoint))
        provider = MeterProvider(metric_readers=[reader])
    else:
        provider = MeterProvider()
    otel_metrics.set_meter_provider(provider)
    meter = otel_metrics.get_meter("prismmanifest")
    for name, value in counters.items():
        if not name.startswith("gate."):
            continue
        c = meter.create_counter(f"prismmanifest_{name.replace('.', '_')}")
        c.add(int(value))
    return {"status": "OK", "exported_gate_counters": sum(1 for k in counters if k.startswith("gate."))}


class MetricsApp:
    def __init__(self) -> None:
        self._lock = threading.Lock()

    def handle_metrics(self) -> bytes:
        record_review_action("metrics_scrape")
        return render_sre_prometheus().encode("utf-8")

    def handle_health(self) -> bytes:
        return b'{"status":"ok","service":"prismmanifest-metrics"}\n'


def serve_metrics(bind: str = "127.0.0.1:9108") -> ThreadingHTTPServer:
    host, _, port_s = bind.partition(":")
    port = int(port_s or "9108")
    app = MetricsApp()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            pass

        def do_GET(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            if path in ("/metrics", "/"):
                body = app.handle_metrics()
                ctype = "text/plain; version=0.0.4; charset=utf-8"
            elif path in ("/health", "/healthz"):
                body = app.handle_health()
                ctype = "application/json; charset=utf-8"
            else:
                body = b"not found\n"
                self.send_response(404)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    httpd = ThreadingHTTPServer((host, port), Handler)
    return httpd

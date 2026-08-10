"""
Minimal product-path human review UI (stdlib http.server + HTML forms).

Lists pending EscalationQueue items, shows gate/fields/reason, and supports
Approve / Reject with a reviewer note. Approve mints a human approval token
and can optionally call enforce_group3_boundary with allow_pass_with_human.
"""

from __future__ import annotations

import html
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from prismmanifest.attestation import KeyRing
from prismmanifest.audit.escalation import EscalationQueue, EscalationRecord
from prismmanifest.gate import GateDecision, enforce_group3_boundary, make_human_approval_token
from prismmanifest.ops.telemetry import record_review_action
from prismmanifest.schema import ParameterManifest


def _esc(value: Any) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _field_rows(manifest: dict[str, Any]) -> str:
    fields = manifest.get("fields") or []
    if not fields:
        return "<tr><td colspan='4'><em>No fields</em></td></tr>"
    rows = []
    for f in fields:
        name = _esc(f.get("name"))
        val = _esc(f.get("value_fixed"))
        unit = _esc(f.get("unit"))
        verify = f.get("verify") or {}
        flags = ", ".join(k for k, v in verify.items() if v) or "—"
        rows.append(
            f"<tr><td>{name}</td><td>{val}</td><td>{unit}</td><td>{_esc(flags)}</td></tr>"
        )
    return "\n".join(rows)


class ReviewApp:
    """Application logic for the human review UI (no Flask dependency)."""

    def __init__(self, queue_root: str | Path, keys_path: str | Path) -> None:
        self.queue = EscalationQueue(queue_root)
        self.keyring = KeyRing.load(keys_path)
        self.keys_path = Path(keys_path)

    def get_pending(self) -> list[EscalationRecord]:
        return self.queue.list_pending()

    def get_record(self, escalation_id: str) -> EscalationRecord | None:
        for r in self.queue._all():  # noqa: SLF001 — review needs full history lookup
            if r.escalation_id == escalation_id:
                return r
        return None

    def approve(
        self,
        escalation_id: str,
        *,
        note: str = "",
        enforce: bool = True,
    ) -> dict[str, Any]:
        rec = self.queue.decide(escalation_id, approve=True, note=note)
        record_review_action("approve")
        manifest = ParameterManifest.from_dict(rec.manifest)
        token = make_human_approval_token(manifest, self.keyring)
        out: dict[str, Any] = {
            "escalation_id": escalation_id,
            "status": rec.status,
            "human_approval_token": token,
            "reviewer_note": note,
            "enforce": None,
        }
        if enforce:
            result = enforce_group3_boundary(
                manifest,
                public_keys=self.keyring,
                allow_pass_with_human=True,
                human_approval_token=token,
                max_skew_seconds=None,
            )
            out["enforce"] = {
                "decision": result.decision.value,
                "gate_status": result.gate_status.value,
                "message": result.message,
                "accepted": result.decision is GateDecision.ACCEPT,
            }
            record_review_action(
                "approve_enforce_accept"
                if result.decision is GateDecision.ACCEPT
                else "approve_enforce_other"
            )
        return out

    def reject(self, escalation_id: str, *, note: str = "") -> dict[str, Any]:
        rec = self.queue.decide(escalation_id, approve=False, note=note)
        record_review_action("reject")
        return {
            "escalation_id": escalation_id,
            "status": rec.status,
            "reviewer_note": note,
        }

    def render_index(self) -> str:
        pending = self.get_pending()
        report = self.queue.refresh_metrics()
        record_review_action("list_pending")
        rows = []
        for r in pending:
            gate = (r.manifest or {}).get("gate", "?")
            rows.append(
                "<tr>"
                f"<td><a href='/item?id={_esc(r.escalation_id)}'>{_esc(r.escalation_id)}</a></td>"
                f"<td>{_esc(gate)}</td>"
                f"<td>{_esc(r.reason)}</td>"
                f"<td>{r.created_at_unix}</td>"
                "</tr>"
            )
        body = (
            "\n".join(rows)
            if rows
            else "<tr><td colspan='4'><em>No pending escalations</em></td></tr>"
        )
        alert_html = ""
        if report.alerts:
            items = "".join(f"<li>{_esc(a)}</li>" for a in report.alerts)
            alert_html = (
                f"<div class='alert'><strong>Queue alerts</strong><ul>{items}</ul></div>"
            )
        elif not pending:
            alert_html = (
                "<p><em>Queue is empty. This UI reads "
                "<code>EscalationQueue</code> (not AuditStore). "
                "PASS_WITH_HUMAN only appears here when the pipeline is constructed "
                "with <code>escalation_queue=...</code> and <code>auto_escalate=True</code>.</em></p>"
            )
        return _page(
            "Pending escalations",
            f"""
            <p>Queue: <code>{_esc(self.queue.root)}</code> · Keys: <code>{_esc(self.keys_path)}</code>
            · Pending: <strong>{report.pending_count}</strong>
            · SLA: {report.sla_seconds}s
            · Max pending: {report.max_pending}</p>
            {alert_html}
            <table>
              <thead><tr><th>ID</th><th>Gate</th><th>Reason</th><th>Created</th></tr></thead>
              <tbody>{body}</tbody>
            </table>
            <p><a href="/">Refresh</a></p>
            """,
        )

    def render_item(self, escalation_id: str) -> str:
        rec = self.get_record(escalation_id)
        if rec is None:
            return _page("Not found", f"<p>Unknown escalation {_esc(escalation_id)}</p><p><a href='/'>Back</a></p>")
        m = rec.manifest or {}
        gate = m.get("gate", "?")
        dag = m.get("dag_id", "")
        fields_html = _field_rows(m)
        actions = ""
        if rec.status == "pending":
            actions = f"""
            <h2>Decide</h2>
            <form method="POST" action="/decide">
              <input type="hidden" name="id" value="{_esc(escalation_id)}" />
              <label>Reviewer note<br/>
                <textarea name="note" rows="3" cols="60"></textarea>
              </label>
              <p>
                <label>
                  <input type="checkbox" name="enforce" value="1" checked />
                  Call enforce_group3_boundary (allow_pass_with_human + token)
                </label>
              </p>
              <p>
                <button type="submit" name="action" value="approve">Approve</button>
                <button type="submit" name="action" value="reject">Reject</button>
              </p>
            </form>
            """
        else:
            actions = f"<p>Status: <strong>{_esc(rec.status)}</strong> · Note: {_esc(rec.reviewer_note)}</p>"
        return _page(
            f"Escalation {escalation_id}",
            f"""
            <p><a href="/">← Pending list</a></p>
            <dl>
              <dt>Escalation ID</dt><dd>{_esc(rec.escalation_id)}</dd>
              <dt>Status</dt><dd>{_esc(rec.status)}</dd>
              <dt>Gate</dt><dd><strong>{_esc(gate)}</strong></dd>
              <dt>DAG</dt><dd>{_esc(dag)}</dd>
              <dt>Reason</dt><dd>{_esc(rec.reason)}</dd>
              <dt>Created</dt><dd>{rec.created_at_unix}</dd>
            </dl>
            <h2>Fields</h2>
            <table>
              <thead><tr><th>Name</th><th>Value</th><th>Unit</th><th>Verify</th></tr></thead>
              <tbody>{fields_html}</tbody>
            </table>
            <details><summary>Raw manifest JSON</summary>
              <pre>{_esc(json.dumps(m, indent=2))}</pre>
            </details>
            {actions}
            """,
        )

    def render_decision_result(self, payload: dict[str, Any]) -> str:
        token = payload.get("human_approval_token")
        token_block = (
            f"<p><strong>Human approval token</strong></p><pre class='token'>{_esc(token)}</pre>"
            if token
            else ""
        )
        enf = payload.get("enforce")
        enf_block = ""
        if enf is not None:
            enf_block = (
                "<h2>Group 3 enforce</h2>"
                f"<p>Decision: <strong>{_esc(enf.get('decision'))}</strong> · "
                f"Gate: {_esc(enf.get('gate_status'))}</p>"
                f"<p>{_esc(enf.get('message'))}</p>"
            )
        return _page(
            "Decision recorded",
            f"""
            <p>Escalation <code>{_esc(payload.get('escalation_id'))}</code> →
               <strong>{_esc(payload.get('status'))}</strong></p>
            <p>Note: {_esc(payload.get('reviewer_note'))}</p>
            {token_block}
            {enf_block}
            <p><a href="/">Back to pending</a></p>
            """,
        )


def _page(title: str, body: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8"/>
  <title>PrismManifest Review — {_esc(title)}</title>
  <style>
    body {{ font-family: Georgia, 'Times New Roman', serif; margin: 2rem; max-width: 960px;
           background: linear-gradient(160deg, #f7f3eb 0%, #e8eef2 55%, #dfe8e4 100%);
           color: #1a1f24; }}
    h1 {{ font-size: 1.6rem; letter-spacing: -0.02em; }}
    table {{ border-collapse: collapse; width: 100%; background: rgba(255,255,255,0.55); }}
    th, td {{ border-bottom: 1px solid #c5cdd4; padding: 0.45rem 0.6rem; text-align: left;
              vertical-align: top; font-size: 0.95rem; }}
    th {{ font-variant: small-caps; letter-spacing: 0.04em; }}
    a {{ color: #0b4f6c; }}
    button {{ margin-right: 0.5rem; padding: 0.4rem 0.9rem; cursor: pointer; }}
    pre {{ background: #1a1f24; color: #e8eef2; padding: 0.75rem; overflow: auto;
           font-size: 0.8rem; }}
    pre.token {{ word-break: break-all; white-space: pre-wrap; }}
    code {{ font-family: Consolas, monospace; font-size: 0.9em; }}
    dl {{ display: grid; grid-template-columns: 10rem 1fr; gap: 0.35rem 1rem; }}
    dt {{ font-weight: bold; }}
    .alert {{ border: 1px solid #8a3b12; background: rgba(255, 236, 220, 0.9);
              padding: 0.75rem 1rem; margin: 1rem 0; }}
  </style>
</head>
<body>
  <h1>PrismManifest human review</h1>
  <h2>{_esc(title)}</h2>
  {body}
</body>
</html>
"""


def _make_handler(app: ReviewApp) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:  # quieter in tests
            pass

        def _send(self, code: int, body: str, *, content_type: str = "text/html; charset=utf-8") -> None:
            data = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path in ("/", "/index"):
                self._send(200, app.render_index())
                return
            if parsed.path == "/item":
                qs = parse_qs(parsed.query)
                esc_id = (qs.get("id") or [""])[0]
                self._send(200, app.render_item(esc_id))
                return
            if parsed.path == "/health":
                self._send(200, json.dumps({"ok": True}), content_type="application/json")
                return
            self._send(404, _page("Not found", "<p>404</p>"))

        def do_POST(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path != "/decide":
                self._send(404, _page("Not found", "<p>404</p>"))
                return
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length).decode("utf-8")
            form = parse_qs(raw)
            esc_id = (form.get("id") or [""])[0]
            note = (form.get("note") or [""])[0]
            action = (form.get("action") or [""])[0]
            enforce = (form.get("enforce") or ["0"])[0] in ("1", "on", "true", "yes")
            try:
                if action == "approve":
                    payload = app.approve(esc_id, note=note, enforce=enforce)
                elif action == "reject":
                    payload = app.reject(esc_id, note=note)
                else:
                    self._send(400, _page("Bad request", "<p>Unknown action</p>"))
                    return
            except KeyError:
                self._send(404, _page("Not found", f"<p>Unknown escalation {_esc(esc_id)}</p>"))
                return
            self._send(200, app.render_decision_result(payload))

    return Handler


def make_server(
    queue_root: str | Path,
    keys_path: str | Path,
    *,
    host: str = "127.0.0.1",
    port: int = 8766,
) -> tuple[ThreadingHTTPServer, ReviewApp]:
    app = ReviewApp(queue_root, keys_path)
    handler = _make_handler(app)
    server = ThreadingHTTPServer((host, port), handler)
    return server, app


def serve_review_ui(
    queue_root: str | Path,
    keys_path: str | Path,
    *,
    bind: str = "127.0.0.1:8766",
) -> None:
    host, _, port_s = bind.partition(":")
    port = int(port_s or "8766")
    server, _app = make_server(queue_root, keys_path, host=host or "127.0.0.1", port=port)
    print(f"PrismManifest review UI at http://{host}:{port}/  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nstopping review UI")
    finally:
        server.server_close()


def start_background_server(
    queue_root: str | Path,
    keys_path: str | Path,
    *,
    host: str = "127.0.0.1",
    port: int = 0,
) -> tuple[ThreadingHTTPServer, str, ReviewApp]:
    """Start server on a free port (port=0) in a daemon thread. Returns (server, base_url, app)."""
    server, app = make_server(queue_root, keys_path, host=host, port=port)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    bound_host, bound_port = server.server_address[:2]
    base = f"http://{bound_host}:{bound_port}"
    return server, base, app

"""
Minimal product-path human review UI (stdlib http.server + HTML forms).

Lists pending EscalationQueue items, shows gate/fields/reason, and supports
Approve / Reject with a reviewer note. Approve mints a human approval token
and can optionally call enforce_group3_boundary with allow_pass_with_human.

Auth: mutating requests require ``PRISMMANIFEST_REVIEW_TOKEN`` (or constructor
``auth_token``). Health stays open for probes.
"""

from __future__ import annotations

import html
import json
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from prismmanifest.attestation import KeyRing
from prismmanifest.audit.escalation import EscalationQueue, EscalationRecord
from prismmanifest.gate import GateDecision, enforce_group3_boundary, make_human_approval_token
from prismmanifest.ops.telemetry import record_review_action
from prismmanifest.policy import review_auth_token, review_max_skew_seconds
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


class ReviewAuthError(PermissionError):
    """Missing or invalid review UI shared secret."""


class ReviewApp:
    """Application logic for the human review UI (no Flask dependency)."""

    def __init__(
        self,
        queue_root: str | Path,
        keys_path: str | Path,
        *,
        auth_token: str | None = None,
        allow_unauthenticated: bool = False,
        max_skew_seconds: int | None = None,
    ) -> None:
        self.queue = EscalationQueue(queue_root)
        self.keyring = KeyRing.load(keys_path)
        self.keys_path = Path(keys_path)
        env_token = review_auth_token()
        self._ephemeral_token = False
        if auth_token is not None:
            self.auth_token = auth_token
        elif env_token:
            self.auth_token = env_token
        elif allow_unauthenticated:
            self.auth_token = None
        else:
            # Pilot-safe default: generate ephemeral token; callers must print it.
            self.auth_token = secrets.token_urlsafe(24)
            self._ephemeral_token = True
        self.max_skew_seconds = (
            review_max_skew_seconds() if max_skew_seconds is None else int(max_skew_seconds)
        )

    def require_auth(self, provided: str | None) -> None:
        if self.auth_token is None:
            return
        if not provided or not secrets.compare_digest(self.auth_token, provided):
            raise ReviewAuthError("invalid or missing review auth token")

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
        auth_token: str | None = None,
    ) -> dict[str, Any]:
        self.require_auth(auth_token)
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
            # Freshness uses review SLA window (not unlimited None bypass).
            # Replay disabled for this clearance path — signature was already
            # consumed when the pending manifest was first verified upstream.
            result = enforce_group3_boundary(
                manifest,
                public_keys=self.keyring,
                allow_pass_with_human=True,
                human_approval_token=token,
                max_skew_seconds=self.max_skew_seconds,
                replay_guard=False,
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

    def reject(
        self,
        escalation_id: str,
        *,
        note: str = "",
        auth_token: str | None = None,
    ) -> dict[str, Any]:
        self.require_auth(auth_token)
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
                f"<td><a href='/item?id={_esc(r.escalation_id)}'>{_esc(r.escalation_id[:12])}…</a></td>"
                f"<td>{_esc(gate)}</td>"
                f"<td>{_esc((r.reason or '')[:80])}</td>"
                f"<td>{r.created_at_unix}</td>"
                "</tr>"
            )
        alerts_html = ""
        if report.alerts:
            alerts_html = (
                "<div class='alert'><strong>Queue alerts</strong><ul>"
                + "".join(f"<li>{_esc(a)}</li>" for a in report.alerts)
                + "</ul></div>"
            )
        empty_hint = ""
        if not pending:
            empty_hint = (
                "<p><em>No pending escalations.</em> Attach "
                "<code>escalation_queue=...</code> with <code>auto_escalate=True</code> "
                "on the pipeline or PWH items never appear here.</p>"
            )
        auth_hint = ""
        if self.auth_token:
            auth_hint = (
                "<p class='alert'>Mutating actions require the review auth token "
                "(form field <code>auth_token</code> or header "
                "<code>X-Review-Token</code>).</p>"
            )
        return _page(
            "Pending escalations",
            f"""
            {alerts_html}
            {auth_hint}
            <p>Pending: <strong>{report.pending_count}</strong>
            · Max pending: {report.max_pending}
            · SLA: {report.sla_seconds}s</p>
            {empty_hint}
            <table>
              <thead><tr><th>ID</th><th>Gate</th><th>Reason</th><th>Created</th></tr></thead>
              <tbody>
                {"".join(rows) if rows else "<tr><td colspan='4'><em>No pending escalations</em></td></tr>"}
              </tbody>
            </table>
            """,
        )

    def render_item(self, escalation_id: str) -> str:
        rec = self.get_record(escalation_id)
        if rec is None:
            return _page("Not found", f"<p>Unknown escalation {_esc(escalation_id)}</p>")
        m = rec.manifest or {}
        gate = m.get("gate", "?")
        dag = m.get("dag_id", "")
        fields_html = _field_rows(m)
        if rec.status == "pending":
            token_field = ""
            if self.auth_token:
                token_field = """
                <label>Auth token<br/>
                  <input type="password" name="auth_token" autocomplete="off" size="40" required />
                </label>
                """
            actions = f"""
            <h2>Decide</h2>
            <form method="POST" action="/decide">
              <input type="hidden" name="id" value="{_esc(escalation_id)}" />
              {token_field}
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


def _extract_auth(handler: BaseHTTPRequestHandler, form: dict[str, list[str]] | None = None) -> str | None:
    header = handler.headers.get("X-Review-Token") or ""
    if header.strip():
        return header.strip()
    auth = handler.headers.get("Authorization") or ""
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    if form:
        return (form.get("auth_token") or [""])[0] or None
    return None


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
            provided = _extract_auth(self, form)
            try:
                if action == "approve":
                    payload = app.approve(esc_id, note=note, enforce=enforce, auth_token=provided)
                elif action == "reject":
                    payload = app.reject(esc_id, note=note, auth_token=provided)
                else:
                    self._send(400, _page("Bad request", "<p>Unknown action</p>"))
                    return
            except ReviewAuthError:
                self._send(401, _page("Unauthorized", "<p>Invalid or missing review auth token</p>"))
                return
            except ValueError as exc:
                self._send(409, _page("Conflict", f"<p>{_esc(exc)}</p>"))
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
    auth_token: str | None = None,
    allow_unauthenticated: bool = False,
) -> tuple[ThreadingHTTPServer, ReviewApp]:
    app = ReviewApp(
        queue_root,
        keys_path,
        auth_token=auth_token,
        allow_unauthenticated=allow_unauthenticated,
    )
    handler = _make_handler(app)
    server = ThreadingHTTPServer((host, port), handler)
    return server, app


def serve_review_ui(
    queue_root: str | Path,
    keys_path: str | Path,
    *,
    bind: str = "127.0.0.1:8766",
    auth_token: str | None = None,
    allow_unauthenticated: bool = False,
) -> None:
    host, _, port_s = bind.partition(":")
    port = int(port_s or "8766")
    if host not in ("127.0.0.1", "localhost", "::1") and not allow_unauthenticated and not (
        auth_token or review_auth_token()
    ):
        raise SystemExit(
            "refusing non-localhost review-ui without --auth-token / "
            "PRISMMANIFEST_REVIEW_TOKEN (or --allow-unauthenticated)"
        )
    server, app = make_server(
        queue_root,
        keys_path,
        host=host or "127.0.0.1",
        port=port,
        auth_token=auth_token,
        allow_unauthenticated=allow_unauthenticated,
    )
    print(f"PrismManifest review UI at http://{host}:{port}/  (Ctrl+C to stop)")
    if app.auth_token and getattr(app, "_ephemeral_token", False):
        print(f"Ephemeral review auth token (set PRISMMANIFEST_REVIEW_TOKEN to pin): {app.auth_token}")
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
    auth_token: str | None = None,
    allow_unauthenticated: bool = True,
) -> tuple[ThreadingHTTPServer, str, ReviewApp]:
    server, app = make_server(
        queue_root,
        keys_path,
        host=host,
        port=port,
        auth_token=auth_token,
        allow_unauthenticated=allow_unauthenticated,
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    bound = server.server_address[1]
    base = f"http://{host}:{bound}"
    return server, base, app

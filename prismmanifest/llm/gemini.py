"""Minimal Gemini REST client (stdlib urllib) — Pattern B span pointers only."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any


# Alias that resolves to the current cheap Flash-Lite for new API keys.
DEFAULT_MODEL = "gemini-flash-lite-latest"

# Paid-tier list prices (USD / 1M tokens) used for hard budget checks.
# Free tier may apply; we still estimate as paid so we never under-budget.
PRICE_IN_PER_M = 0.10
PRICE_OUT_PER_M = 0.40

HARD_BUDGET_USD = 20.0


@dataclass
class GeminiUsage:
    prompt_tokens: int = 0
    candidates_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float = 0.0
    model: str = DEFAULT_MODEL
    calls: int = 0

    def add(self, *, prompt: int, candidates: int, model: str) -> None:
        self.prompt_tokens += prompt
        self.candidates_tokens += candidates
        self.total_tokens += prompt + candidates
        self.calls += 1
        self.model = model
        self.estimated_cost_usd = (
            (self.prompt_tokens / 1_000_000.0) * PRICE_IN_PER_M
            + (self.candidates_tokens / 1_000_000.0) * PRICE_OUT_PER_M
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "model": self.model,
            "calls": self.calls,
            "prompt_tokens": self.prompt_tokens,
            "candidates_tokens": self.candidates_tokens,
            "total_tokens": self.total_tokens,
            "estimated_cost_usd": round(self.estimated_cost_usd, 6),
            "hard_budget_usd": HARD_BUDGET_USD,
            "pricing_note": (
                f"estimate at paid Flash-Lite rates "
                f"${PRICE_IN_PER_M}/M in + ${PRICE_OUT_PER_M}/M out; "
                "free tier may reduce actual bill"
            ),
        }


class BudgetExceeded(RuntimeError):
    pass


@dataclass
class GeminiClient:
    """Generate content via Generative Language API."""

    api_key: str
    model: str = DEFAULT_MODEL
    usage: GeminiUsage = field(default_factory=GeminiUsage)
    hard_budget_usd: float = HARD_BUDGET_USD
    timeout_s: float = 60.0

    @classmethod
    def from_env(cls, *, model: str | None = None) -> GeminiClient:
        key = (
            os.environ.get("PRISMMANIFEST_GEMINI_API_KEY")
            or os.environ.get("GEMINI_API_KEY")
            or os.environ.get("GOOGLE_API_KEY")
            or ""
        ).strip()
        if not key:
            raise RuntimeError(
                "No Gemini API key — set PRISMMANIFEST_GEMINI_API_KEY (or GEMINI_API_KEY)"
            )
        return cls(
            api_key=key,
            model=model or os.environ.get("PRISMMANIFEST_GEMINI_MODEL", DEFAULT_MODEL),
        )

    def generate_json(self, prompt: str, *, system: str | None = None) -> dict[str, Any]:
        if self.usage.estimated_cost_usd >= self.hard_budget_usd:
            raise BudgetExceeded(
                f"hard budget ${self.hard_budget_usd} reached "
                f"(est ${self.usage.estimated_cost_usd:.4f})"
            )
        # Pre-flight: refuse if next call could push us over $20 even at worst case.
        # Cap assumed prompt size from actual prompt length (~4 chars/token).
        est_in = max(1, len(prompt) // 4)
        est_out = 512
        projected = self.usage.estimated_cost_usd + (
            (est_in / 1_000_000.0) * PRICE_IN_PER_M
            + (est_out / 1_000_000.0) * PRICE_OUT_PER_M
        )
        if projected > self.hard_budget_usd:
            raise BudgetExceeded(
                f"projected cost ${projected:.4f} would exceed hard budget "
                f"${self.hard_budget_usd}"
            )

        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:generateContent?key={self.api_key}"
        )
        body: dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.0,
                "maxOutputTokens": 512,
                "responseMimeType": "application/json",
            },
        }
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}

        req = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Gemini HTTP {e.code}: {detail[:500]}") from e

        usage = payload.get("usageMetadata") or {}
        self.usage.add(
            prompt=int(usage.get("promptTokenCount") or 0),
            candidates=int(usage.get("candidatesTokenCount") or 0),
            model=self.model,
        )
        if self.usage.estimated_cost_usd > self.hard_budget_usd:
            raise BudgetExceeded(
                f"hard budget ${self.hard_budget_usd} exceeded after call "
                f"(est ${self.usage.estimated_cost_usd:.4f})"
            )

        text = _extract_text(payload)
        return json.loads(text)


def _extract_text(payload: dict[str, Any]) -> str:
    cands = payload.get("candidates") or []
    if not cands:
        raise RuntimeError(f"Gemini returned no candidates: {payload!r}"[:400])
    parts = (((cands[0] or {}).get("content") or {}).get("parts")) or []
    chunks = [p.get("text", "") for p in parts if isinstance(p, dict)]
    text = "".join(chunks).strip()
    if not text:
        raise RuntimeError("Gemini returned empty text")
    return text

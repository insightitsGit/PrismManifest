"""Lightweight in-process metrics (pilot). Exportable as JSON / Prometheus text."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any


@dataclass
class MetricsRegistry:
    counters: dict[str, int] = field(default_factory=dict)
    timings_ms: dict[str, list[float]] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def incr(self, name: str, n: int = 1) -> None:
        with self._lock:
            self.counters[name] = self.counters.get(name, 0) + n

    def observe_ms(self, name: str, ms: float) -> None:
        with self._lock:
            self.timings_ms.setdefault(name, []).append(float(ms))

    def time(self, name: str):
        reg = self

        class _Timer:
            def __enter__(self_inner):
                self_inner.t0 = time.perf_counter()
                return self_inner

            def __exit__(self_inner, *exc):
                reg.observe_ms(name, (time.perf_counter() - self_inner.t0) * 1000.0)

        return _Timer()

    def to_dict(self) -> dict[str, Any]:
        with self._lock:
            summary = {}
            for k, vals in self.timings_ms.items():
                if not vals:
                    continue
                ordered = sorted(vals)
                summary[k] = {
                    "count": len(vals),
                    "p50_ms": ordered[len(ordered) // 2],
                    "p99_ms": ordered[max(0, int(len(ordered) * 0.99) - 1)],
                    "max_ms": ordered[-1],
                }
            return {"counters": dict(self.counters), "timings": summary}

    def to_prometheus(self) -> str:
        lines: list[str] = []
        data = self.to_dict()
        for k, v in data["counters"].items():
            lines.append(f"prismmanifest_{k} {v}")
        for k, stats in data["timings"].items():
            lines.append(f'prismmanifest_{k}_p50_ms {stats["p50_ms"]}')
            lines.append(f'prismmanifest_{k}_p99_ms {stats["p99_ms"]}')
        return "\n".join(lines) + "\n"


_GLOBAL = MetricsRegistry()


def get_metrics() -> MetricsRegistry:
    return _GLOBAL

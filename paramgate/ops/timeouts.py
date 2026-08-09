"""Timeout policy for gate / LLM / ingest calls."""

from __future__ import annotations

import concurrent.futures
from dataclasses import dataclass
from typing import Callable, TypeVar

T = TypeVar("T")


@dataclass(slots=True)
class TimeoutPolicy:
    gate_enforce_s: float = 5.0
    llm_extract_s: float = 60.0
    ingest_s: float = 30.0
    review_ui_idle_s: float = 3600.0


class OperationTimeout(TimeoutError):
    """Raised when a timed operation exceeds its budget."""


def run_with_timeout(fn: Callable[[], T], timeout_s: float) -> T:
    if timeout_s <= 0:
        return fn()
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        fut = pool.submit(fn)
        try:
            return fut.result(timeout=timeout_s)
        except concurrent.futures.TimeoutError as e:
            raise OperationTimeout(f"operation exceeded {timeout_s}s") from e

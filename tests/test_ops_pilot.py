"""Pilot ops: RBAC, idempotency, metrics, timeouts."""

from __future__ import annotations

import pytest

from prismmanifest.ops.idempotency import IdempotencyConflict, IdempotencyStore
from prismmanifest.ops.metrics import MetricsRegistry
from prismmanifest.ops.rbac import AuthorizationError, Role, authorize
from prismmanifest.ops.timeouts import OperationTimeout, run_with_timeout


def test_rbac_operator_can_enforce_not_rotate():
    authorize(Role.OPERATOR, "gate.enforce")
    with pytest.raises(AuthorizationError):
        authorize(Role.OPERATOR, "keys.rotate")


def test_idempotency_conflict(tmp_path):
    store = IdempotencyStore(tmp_path)
    store.begin("k1", payload_hash="aaa")
    store.complete("k1", result={"ok": True})
    store.begin("k1", payload_hash="aaa")  # same payload ok
    with pytest.raises(IdempotencyConflict):
        store.begin("k1", payload_hash="bbb")


def test_metrics_observe():
    m = MetricsRegistry()
    m.incr("gate_accept")
    with m.time("gate_ms"):
        pass
    d = m.to_dict()
    assert d["counters"]["gate_accept"] == 1
    assert "gate_ms" in d["timings"]


def test_timeout_fires():
    import time

    with pytest.raises(OperationTimeout):
        run_with_timeout(lambda: time.sleep(0.5), 0.05)

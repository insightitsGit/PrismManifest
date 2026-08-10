"""
DX convenience wrappers.

@parameter_gated is NOT a security boundary. The hard gate lives in
prismmanifest.gate / the C++ Group 3 gRPC entrypoint.
"""

from __future__ import annotations

import functools
import inspect
from collections.abc import Callable
from typing import Any, ParamSpec, TypeVar

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from prismmanifest.attestation import KeyRing
from prismmanifest.gate import GateError, require_executable
from prismmanifest.schema import ParameterManifest

P = ParamSpec("P")
R = TypeVar("R")


def parameter_gated(
    *,
    public_keys: dict[str, Ed25519PublicKey] | KeyRing | None = None,
    expected_dag_id: str | None = None,
    expected_dag_compatibility_hash: str | None = None,
    allow_pass_with_human: bool = False,
    manifest_param: str = "manifest",
) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Wrap a Group 3 DAG function so it refuses unsigned/invalid manifests."""

    def decorator(fn: Callable[P, R]) -> Callable[P, R]:
        sig = inspect.signature(fn)

        @functools.wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> R:
            if public_keys is None:
                raise GateError(
                    "@parameter_gated requires public_keys; "
                    "decorator is DX-only and cannot invent trust roots"
                )
            bound = sig.bind_partial(*args, **kwargs)
            if manifest_param not in bound.arguments:
                raise GateError(f"missing required manifest parameter '{manifest_param}'")
            verified = require_executable(
                bound.arguments[manifest_param],
                public_keys=public_keys,
                expected_dag_id=expected_dag_id,
                expected_dag_compatibility_hash=expected_dag_compatibility_hash,
                allow_pass_with_human=allow_pass_with_human,
            )
            bound.arguments[manifest_param] = verified
            return fn(*bound.args, **bound.kwargs)

        wrapper.__prismmanifest_dx_only__ = True  # type: ignore[attr-defined]
        return wrapper  # type: ignore[return-value]

    return decorator


def demo_capital_gains_dag(manifest: ParameterManifest) -> dict[str, Any]:
    """Example Group 3 DAG body (fixed-point passthrough for Phase 0 tests)."""
    fields = {f.name: f.value_fixed_micro for f in manifest.fields}
    return {
        "dag_id": manifest.dag_id,
        "gate": manifest.gate.value,
        "fields_micro": fields,
        "receipt": "phase0-demo-receipt",
    }

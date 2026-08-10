"""Pattern C: Formal Verification Memory / Plausibility Sub-DAG.

Runs in Python on integer micro-units (exact fixed-point; no floating-point drift).
This is not a C++ arithmetic path — C++ owns Group 3 enforce/canonicalize later.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from prismmanifest.canonicalize import MICRO_UNITS


@dataclass(slots=True)
class FieldBound:
    name: str
    min_micro: int | None = None
    max_micro: int | None = None
    # Relative rules: field approx equals another +/- tolerance
    approx_eq: str | None = None
    approx_tol_micro: int = 0
    # Order-of-magnitude: abs(log10(a)-log10(b)) <= max_log_delta vs reference field
    oom_vs: str | None = None
    max_log_delta: float = 1.0


@dataclass(slots=True)
class PlausibilityResult:
    ok: bool
    failures: list[str] = field(default_factory=list)


class PlausibilitySubDAG:
    """Deterministic cross-field invariant checks (~0ms host path)."""

    def __init__(self, bounds: list[FieldBound] | None = None) -> None:
        self.bounds = bounds or self.default_tax_bounds()

    @staticmethod
    def default_tax_bounds() -> list[FieldBound]:
        return [
            FieldBound(name="agi_usd", min_micro=0, max_micro=100_000_000 * MICRO_UNITS),
            FieldBound(name="gross_income_usd", min_micro=0, max_micro=100_000_000 * MICRO_UNITS),
            FieldBound(
                name="agi_usd",
                oom_vs="gross_income_usd",
                max_log_delta=1.5,
            ),
            FieldBound(
                name="agi_usd",
                approx_eq="gross_income_usd",
                # AGI should not exceed gross by more than $1 (micro)
                approx_tol_micro=1 * MICRO_UNITS,
            ),
        ]

    def evaluate(self, fields_micro: dict[str, int]) -> PlausibilityResult:
        failures: list[str] = []
        for bound in self.bounds:
            if bound.name not in fields_micro:
                continue
            value = fields_micro[bound.name]
            if bound.min_micro is not None and value < bound.min_micro:
                failures.append(f"{bound.name} below min")
            if bound.max_micro is not None and value > bound.max_micro:
                failures.append(f"{bound.name} above max")
            if bound.approx_eq and bound.approx_eq in fields_micro:
                other = fields_micro[bound.approx_eq]
                # For AGI vs gross: AGI should be <= gross + tol
                if bound.name == "agi_usd" and bound.approx_eq == "gross_income_usd":
                    if value > other + bound.approx_tol_micro:
                        failures.append("agi_usd exceeds gross_income_usd")
            if bound.oom_vs and bound.oom_vs in fields_micro:
                other = fields_micro[bound.oom_vs]
                if value > 0 and other > 0:
                    import math

                    delta = abs(math.log10(value) - math.log10(other))
                    if delta > bound.max_log_delta:
                        failures.append(
                            f"oom fail {bound.name} vs {bound.oom_vs}: log_delta={delta:.3f}"
                        )
        return PlausibilityResult(ok=len(failures) == 0, failures=failures)

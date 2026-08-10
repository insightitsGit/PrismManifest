"""Numerical canonicalization for PrismManifest digit fingerprinting and quorum checks."""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN

import blake3

MICRO_UNITS = 1_000_000
_CURRENCY = re.compile(r"[$€£¥]")
_WHITESPACE = re.compile(r"\s+")


def canonicalize_number(raw: str | int | float | Decimal) -> Decimal:
    """
    Normalize a monetary/numeric claim to a Decimal.

    Rules (System Design §5):
    - Strip currency symbols and thousands separators
    - Parentheses negatives: (100.50) -> -100.50
    - Trailing minus: 100.50- -> -100.50
    """
    if isinstance(raw, Decimal):
        return raw
    if isinstance(raw, int):
        return Decimal(raw)
    if isinstance(raw, float):
        # Avoid binary float drift: go through repr then Decimal is unsafe;
        # require string inputs for floats from untrusted sources.
        return Decimal(str(raw))

    text = _WHITESPACE.sub("", str(raw).strip())
    text = _CURRENCY.sub("", text)
    text = text.replace(",", "")

    negative = False
    if text.startswith("(") and text.endswith(")"):
        negative = True
        text = text[1:-1]
    elif text.endswith("-") and not text.startswith("-"):
        negative = True
        text = text[:-1]
    elif text.startswith("-"):
        negative = True
        text = text[1:]
    elif text.startswith("+"):
        text = text[1:]

    if text == "" or text == ".":
        raise ValueError(f"cannot canonicalize empty numeric claim: {raw!r}")

    try:
        value = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError(f"cannot canonicalize numeric claim: {raw!r}") from exc

    if negative:
        value = -value
    return value


def to_micro_units(value: Decimal | str | int | float) -> int:
    """Convert to int64 micro-units (value * 1_000_000), half-even rounding."""
    dec = canonicalize_number(value)
    scaled = (dec * MICRO_UNITS).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)
    as_int = int(scaled)
    # int64 bounds
    if as_int < -(2**63) or as_int > (2**63 - 1):
        raise OverflowError(f"micro-units overflow int64: {as_int}")
    return as_int


def from_micro_units(micro: int) -> Decimal:
    """Convert micro-units back to Decimal."""
    return Decimal(micro) / Decimal(MICRO_UNITS)


def format_fixed(value: Decimal | str | int | float, places: int = 2) -> str:
    """Human-readable fixed decimal string used in manifests (e.g. '450000.00')."""
    dec = canonicalize_number(value)
    quant = Decimal("1").scaleb(-places)
    return str(dec.quantize(quant, rounding=ROUND_HALF_EVEN))


def canonical_ascii_digits(value: Decimal | str | int | float) -> str:
    """
    Canonical digit string for BLAKE3 fingerprinting.

    Sign is preserved as leading '-'; digits only otherwise (no separators/dot
    ambiguity): we fingerprint the micro-unit integer ASCII form for stability.
    """
    micro = to_micro_units(value)
    return str(micro)


def blake3_digit_fingerprint(value: Decimal | str | int | float) -> str:
    """BLAKE3 hex digest over canonical ASCII digit representation."""
    payload = canonical_ascii_digits(value).encode("ascii")
    return blake3.blake3(payload).hexdigest()

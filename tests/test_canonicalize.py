from decimal import Decimal

import pytest

from prismmanifest.canonicalize import (
    blake3_digit_fingerprint,
    canonicalize_number,
    format_fixed,
    to_micro_units,
)


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("$450,000.00", Decimal("450000.00")),
        ("450000", Decimal("450000")),
        ("(10,500.00)", Decimal("-10500.00")),
        ("100.50-", Decimal("-100.50")),
        ("€1,234.56", Decimal("1234.56")),
        ("  $ 1,000 ", Decimal("1000")),
    ],
)
def test_canonicalize_number(raw, expected):
    assert canonicalize_number(raw) == expected


def test_micro_units_450000():
    assert to_micro_units("$450,000.00") == 450000 * 1_000_000


def test_fingerprint_stable():
    a = blake3_digit_fingerprint("$450,000.00")
    b = blake3_digit_fingerprint("450000.00")
    c = blake3_digit_fingerprint(Decimal("450000"))
    assert a == b == c
    assert len(a) == 64


def test_format_fixed():
    assert format_fixed("(10,500)") == "-10500.00"


def test_invalid_number():
    with pytest.raises(ValueError):
        canonicalize_number("not-a-number")

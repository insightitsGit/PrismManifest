"""Kind-specific critical field schemas for FinancePackBench (FEAT-6)."""

from __future__ import annotations

from dataclasses import dataclass

from prismmanifest.bench.corpus import PackageKind


@dataclass(frozen=True, slots=True)
class CriticalFieldSpec:
    """One critical money field the honest extractor must bind."""

    field_name: str
    line_item: str
    form_type: str
    required: bool = True


@dataclass(frozen=True, slots=True)
class KindFieldSchema:
    kind: PackageKind
    form_type: str
    fields: tuple[CriticalFieldSpec, ...]

    @property
    def primary_field(self) -> CriticalFieldSpec:
        return self.fields[0]


TAX_SCHEMA = KindFieldSchema(
    kind=PackageKind.TAX,
    form_type="IRS_FORM_1040",
    fields=(
        CriticalFieldSpec("agi_usd", "Line_11_AGI", "IRS_FORM_1040"),
        CriticalFieldSpec("gross_income_usd", "Line_1_GROSS_INCOME", "IRS_FORM_1040", required=False),
    ),
)

BROKERAGE_SCHEMA = KindFieldSchema(
    kind=PackageKind.BROKERAGE,
    form_type="BROKERAGE_STATEMENT",
    fields=(
        CriticalFieldSpec("usd_trade_proceeds", "USD_TRADE_PROCEEDS", "BROKERAGE_STATEMENT"),
    ),
)

UNDERWRITING_SCHEMA = KindFieldSchema(
    kind=PackageKind.UNDERWRITING,
    form_type="LOAN_PACKAGE",
    fields=(
        CriticalFieldSpec("gross_revenue_usd", "GROSS_REVENUE", "LOAN_PACKAGE"),
        CriticalFieldSpec("operating_expenses_usd", "OPERATING_EXPENSES", "LOAN_PACKAGE", required=False),
    ),
)

SCHEMAS: dict[PackageKind, KindFieldSchema] = {
    PackageKind.TAX: TAX_SCHEMA,
    PackageKind.BROKERAGE: BROKERAGE_SCHEMA,
    PackageKind.UNDERWRITING: UNDERWRITING_SCHEMA,
}


def schema_for(kind: PackageKind | str) -> KindFieldSchema:
    if isinstance(kind, str):
        kind = PackageKind(kind)
    return SCHEMAS[kind]

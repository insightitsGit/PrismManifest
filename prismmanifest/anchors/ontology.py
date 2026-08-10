"""Form bounding-box & line-item Anchor Ontology (System Design §3)."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class FormAnchor:
    form_type: str
    tax_year: int
    line_item: str
    label_aliases: tuple[str, ...] = ()
    line_number_prefix: str = ""
    sibling_constraints: tuple[str, ...] = ()
    bbox_prior: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)

    @property
    def anchor_id(self) -> str:
        return f"{self.form_type}|{self.tax_year}|{self.line_item}"

    def to_dict(self) -> dict:
        return {
            "form_type": self.form_type,
            "tax_year": self.tax_year,
            "line_item": self.line_item,
            "bounding_box": {
                "page": 0,
                "x0": self.bbox_prior[0],
                "y0": self.bbox_prior[1],
                "x1": self.bbox_prior[2],
                "y1": self.bbox_prior[3],
            },
            "spatial_neighbors": {
                "label_left": self.label_aliases[0] if self.label_aliases else "",
                "label_above": f"Line {self.line_number_prefix}" if self.line_number_prefix else "",
                "line_number_prefix": self.line_number_prefix,
            },
        }


@dataclass
class AnchorCatalog:
    anchors: list[FormAnchor] = field(default_factory=list)

    def add(self, anchor: FormAnchor) -> None:
        self.anchors.append(anchor)

    def get(self, form_type: str, tax_year: int, line_item: str) -> FormAnchor | None:
        for a in self.anchors:
            if a.form_type == form_type and a.tax_year == tax_year and a.line_item == line_item:
                return a
        return None

    def require(self, form_type: str, tax_year: int, line_item: str) -> FormAnchor:
        a = self.get(form_type, tax_year, line_item)
        if a is None:
            raise KeyError(f"missing anchor {form_type}|{tax_year}|{line_item}")
        return a

    @classmethod
    def irs_1040_default(cls, tax_year: int = 2024) -> AnchorCatalog:
        cat = cls()
        specs = [
            ("Line_1_GROSS_INCOME", "1", ("Gross income", "Total income"), ("Line_11_AGI",)),
            ("Line_9_TOTAL_INCOME", "9", ("Total income",), ("Line_11_AGI",)),
            ("Line_10_ADJUSTMENTS", "10", ("Adjustments", "Deductions"), ()),
            ("Line_11_AGI", "11", ("Adjusted gross income", "AGI"), ("Line_1_GROSS_INCOME", "Line_9_TOTAL_INCOME")),
            ("Line_15_TAXABLE_INCOME", "15", ("Taxable income",), ("Line_11_AGI",)),
            ("PRIOR_YEAR_INCOME", "", ("Previous year's income", "Prior year income"), ()),
        ]
        for i, (line_item, prefix, aliases, siblings) in enumerate(specs):
            cat.add(
                FormAnchor(
                    form_type="IRS_FORM_1040",
                    tax_year=tax_year,
                    line_item=line_item,
                    label_aliases=aliases,
                    line_number_prefix=prefix,
                    sibling_constraints=siblings,
                    bbox_prior=(120.0, 400.0 + i * 20.0, 240.0, 415.0 + i * 20.0),
                )
            )
        return cat

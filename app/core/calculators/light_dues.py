"""
Light Dues Calculator.

Tariff Rule (Section 1.1.1):
  Per 100 tons or part thereof of gross tonnage: R117.08
  (self-propelled visiting vessels; not hardcoded here — retrieved from PDF)
"""
from __future__ import annotations

import math
from typing import List

from app.core.calculators.base import BaseDueCalculator, get_port_rate, ceil_unit
from app.core.rules.schemas import ExtractedRule, LineItem, Citation


class LightDuesCalculator(BaseDueCalculator):
    """Computes Light Dues from the extracted tariff rule."""

    DUE_NAME = "Light Dues"

    def compute(
        self,
        rule: ExtractedRule,
        vessel_profile: dict,
        port: str,
        include_vat: bool = True,
    ) -> LineItem:
        warnings: List[str] = list(self._warn_low_confidence(rule))
        steps: List[str] = []
        inputs: dict = {}

        gross_tonnage: float = float(
            vessel_profile.get("technical_specs", {}).get("gross_tonnage", 0)
        )
        inputs["gross_tonnage"] = gross_tonnage

        # Retrieve rate table
        rate_table = get_port_rate(rule, port)
        if rate_table is None:
            warnings.append(
                "No rate table found for Light Dues. Cannot compute amount."
            )
            return LineItem(
                name=self.DUE_NAME,
                amount=None,
                formula_steps=steps,
                inputs_used=inputs,
                citations=rule.source_citations,
                confidence=rule.confidence,
                warnings=warnings,
            )

        rate = rate_table.incremental_rate
        unit = rate_table.incremental_unit or 100  # default 100 tons

        if rate is None and rate_table.base_fee is not None:
            # Some extractions may put the per-unit rate as base_fee
            rate = rate_table.base_fee

        if rate is None:
            warnings.append("Rate not extracted for Light Dues.")
            return LineItem(
                name=self.DUE_NAME,
                amount=None,
                formula_steps=steps,
                inputs_used=inputs,
                citations=rule.source_citations,
                confidence=rule.confidence,
                warnings=warnings,
            )

        inputs["rate_per_unit"] = rate
        inputs["billing_unit"] = f"per {int(unit)} tons"

        # Compute
        num_units = ceil_unit(gross_tonnage, unit)
        steps.append(f"Gross Tonnage = {gross_tonnage:,.0f} GT")
        steps.append(
            f"Billing units = ⌈{gross_tonnage:,.0f} ÷ {int(unit)}⌉ = {num_units} units"
        )
        steps.append(f"Rate = R{rate:,.2f} per {int(unit)} tons")

        amount_ex_vat = num_units * rate
        steps.append(
            f"Amount (excl. VAT) = {num_units} × R{rate:,.2f} = R{amount_ex_vat:,.2f}"
        )

        # Apply min fee if any
        if rate_table.minimum_fee and amount_ex_vat < rate_table.minimum_fee:
            steps.append(
                f"Minimum fee applied: R{amount_ex_vat:,.2f} → R{rate_table.minimum_fee:,.2f}"
            )
            amount_ex_vat = rate_table.minimum_fee

        final_amount, vat_steps = self._apply_vat(amount_ex_vat, include_vat)
        steps.extend(vat_steps)

        return LineItem(
            name=self.DUE_NAME,
            amount=round(final_amount, 2),
            formula_steps=steps,
            inputs_used=inputs,
            citations=rule.source_citations,
            confidence=rule.confidence,
            warnings=warnings,
        )

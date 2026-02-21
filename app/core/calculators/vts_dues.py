"""
VTS (Vessel Traffic Services) Dues Calculator.

Section 2.1.1:
  Per GT per port call:
    - Durban / Saldanha: R0.65 per GT
    - All other ports:   R0.54 per GT
  Minimum fee: R235.52
"""
from __future__ import annotations

from typing import List

from app.core.calculators.base import BaseDueCalculator, get_port_rate
from app.core.rules.schemas import ExtractedRule, LineItem


class VTSDuesCalculator(BaseDueCalculator):
    DUE_NAME = "VTS Dues"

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

        specs = vessel_profile.get("technical_specs", {})
        gross_tonnage = float(specs.get("gross_tonnage", 0))
        inputs["gross_tonnage"] = gross_tonnage

        # Get port-specific rate (VTS has per-GT rate — flat, not per 100)
        rate_table = get_port_rate(rule, port)
        if rate_table is None:
            warnings.append("No rate table found for VTS Dues.")
            return LineItem(
                name=self.DUE_NAME, amount=None,
                formula_steps=steps, inputs_used=inputs,
                citations=rule.source_citations, confidence=rule.confidence,
                warnings=warnings,
            )

        # VTS rate is per individual GT (not per 100)
        # The incremental_rate field holds per-GT rate when billing_unit = "per_gt"
        rate_per_gt = rate_table.incremental_rate
        if rate_per_gt is None:
            rate_per_gt = rate_table.base_fee  # some LLMs may put it in base_fee
        if rate_per_gt is None:
            warnings.append("VTS per-GT rate not found in extracted rule.")
            return LineItem(
                name=self.DUE_NAME, amount=None,
                formula_steps=steps, inputs_used=inputs,
                citations=rule.source_citations, confidence=rule.confidence,
                warnings=warnings,
            )

        min_fee = rate_table.minimum_fee or rule.min_fee or 0.0

        inputs["rate_per_gt"] = rate_per_gt
        inputs["min_fee"] = min_fee
        inputs["port"] = port

        steps.append(f"Port: {port}")
        steps.append(f"Gross Tonnage = {gross_tonnage:,.0f} GT")
        steps.append(f"VTS rate = R{rate_per_gt:.4f} per GT (port-call basis)")

        raw_amount = gross_tonnage * rate_per_gt
        steps.append(
            f"Raw amount = {gross_tonnage:,.0f} × R{rate_per_gt:.4f} = R{raw_amount:,.2f}"
        )

        if min_fee and raw_amount < min_fee:
            steps.append(
                f"Minimum fee applied: R{raw_amount:,.2f} → R{min_fee:,.2f}"
            )
            raw_amount = min_fee

        amount_ex_vat = raw_amount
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

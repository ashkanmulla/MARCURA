"""
Pilotage Dues Calculator.

Section 3.3:
  Per service = Basic Fee + (gross_tonnage / 100) × per_100_ton_rate
  For Durban: basic=18608.61, per_100_tons=9.72
  Multiplied by num_operations (arriving + departing = 2 services normally)
"""
from __future__ import annotations

from typing import List

from app.core.calculators.base import BaseDueCalculator, get_port_rate, ceil_unit
from app.core.rules.schemas import ExtractedRule, LineItem


class PilotageDuesCalculator(BaseDueCalculator):
    DUE_NAME = "Pilotage Dues"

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
        ops = vessel_profile.get("operational_data", {})

        gross_tonnage = float(specs.get("gross_tonnage", 0))
        num_operations = int(ops.get("num_operations", 2))

        inputs["gross_tonnage"] = gross_tonnage
        inputs["num_operations"] = num_operations
        inputs["port"] = port

        steps.append(f"Port: {port} (pilotage is compulsory)")
        steps.append(f"Gross Tonnage = {gross_tonnage:,.0f} GT")
        steps.append(f"Number of pilotage services = {num_operations} (enter + depart)")

        # Get port-specific rate
        rate_table = get_port_rate(rule, port)
        if rate_table is None:
            warnings.append("No rate table found for Pilotage.")
            return LineItem(
                name=self.DUE_NAME, amount=None,
                formula_steps=steps, inputs_used=inputs,
                citations=rule.source_citations, confidence=rule.confidence,
                warnings=warnings,
            )

        basic_fee = rate_table.base_fee or 0.0
        per_100t_rate = rate_table.incremental_rate or 0.0
        unit = rate_table.incremental_unit or 100

        inputs["basic_fee"] = basic_fee
        inputs["per_100t_rate"] = per_100t_rate

        steps.append(f"Basic fee per service = R{basic_fee:,.2f}")
        steps.append(f"Per {int(unit)} tons rate = R{per_100t_rate:,.4f}")

        num_units = ceil_unit(gross_tonnage, unit)
        tonnage_component = num_units * per_100t_rate
        per_service = basic_fee + tonnage_component

        steps.append(
            f"Units = ⌈{gross_tonnage:,.0f} ÷ {int(unit)}⌉ = {num_units}"
        )
        steps.append(
            f"Tonnage component = {num_units} × R{per_100t_rate:,.4f} = R{tonnage_component:,.2f}"
        )
        steps.append(
            f"Per service = R{basic_fee:,.2f} + R{tonnage_component:,.2f} = R{per_service:,.2f}"
        )

        total_ex_vat = per_service * num_operations
        steps.append(
            f"Total = R{per_service:,.2f} × {num_operations} services = R{total_ex_vat:,.2f}"
        )

        final_amount, vat_steps = self._apply_vat(total_ex_vat, include_vat)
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

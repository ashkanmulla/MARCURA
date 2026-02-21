"""
Towage (Tug) Dues Calculator.

Section 3.6:
  Tiered rates per service based on vessel gross tonnage × number of operations.
  Durban rates applied for Durban port calls.
"""
from __future__ import annotations

import math
from typing import List, Optional

from app.core.calculators.base import BaseDueCalculator, get_port_rate, ceil_unit
from app.core.rules.schemas import ExtractedRule, LineItem, RateTable


class TowageDuesCalculator(BaseDueCalculator):
    DUE_NAME = "Towage Dues"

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

        steps.append(f"Port: {port}")
        steps.append(f"Gross Tonnage = {gross_tonnage:,.0f} GT")
        steps.append(f"Number of operations (in+out) = {num_operations}")

        # Find the best matching rate table for this tonnage band + port
        rate_table = self._find_tonnage_band(rule, port, gross_tonnage)

        if rate_table is None:
            warnings.append(
                f"No rate table found for Towage at GT={gross_tonnage:,.0f}, port={port}."
            )
            return LineItem(
                name=self.DUE_NAME, amount=None,
                formula_steps=steps, inputs_used=inputs,
                citations=rule.source_citations, confidence=rule.confidence,
                warnings=warnings,
            )

        base_fee = rate_table.base_fee or 0.0
        incremental_rate = rate_table.incremental_rate or 0.0
        incremental_unit = rate_table.incremental_unit or 100
        min_tonnage = rate_table.min_tonnage or 0

        inputs["base_fee_for_band"] = base_fee
        inputs["incremental_rate"] = incremental_rate
        inputs["band_min_tonnage"] = min_tonnage

        steps.append(
            f"Rate band: min={min_tonnage:,.0f} GT, "
            f"base_fee=R{base_fee:,.2f}, "
            f"incr=R{incremental_rate:,.2f} per {int(incremental_unit)} GT"
        )

        # Incremental tonnage above band minimum
        excess_tonnage = max(gross_tonnage - min_tonnage, 0)
        excess_units = ceil_unit(excess_tonnage, incremental_unit) if excess_tonnage > 0 else 0

        per_service = base_fee + (excess_units * incremental_rate)
        steps.append(
            f"Excess GT above {min_tonnage:,.0f} = {excess_tonnage:,.0f} GT"
        )
        steps.append(
            f"Incremental units = ⌈{excess_tonnage:,.0f} ÷ {int(incremental_unit)}⌉ = {excess_units}"
        )
        steps.append(
            f"Per service = R{base_fee:,.2f} + ({excess_units} × R{incremental_rate:,.2f}) "
            f"= R{per_service:,.2f}"
        )

        # Total for all operations
        total_ex_vat = per_service * num_operations
        steps.append(
            f"Total = R{per_service:,.2f} × {num_operations} operations = R{total_ex_vat:,.2f}"
        )

        # Apply minimum fee if present
        if rate_table.minimum_fee and total_ex_vat < rate_table.minimum_fee:
            steps.append(
                f"Minimum fee applied: R{total_ex_vat:,.2f} → R{rate_table.minimum_fee:,.2f}"
            )
            total_ex_vat = rate_table.minimum_fee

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

    def _find_tonnage_band(
        self, rule: ExtractedRule, port: str, tonnage: float
    ) -> Optional[RateTable]:
        """Find the rate table band matching port + tonnage range."""
        port_lower = port.lower()
        candidates = []

        for rt in rule.rate_tables:
            # Check port match
            port_ok = (
                rt.port is None
                or rt.port.lower() == port_lower
                or port_lower in (rt.port or "").lower()
                or (rt.port or "").lower() in port_lower
            )
            if not port_ok:
                continue

            # Check tonnage band
            min_t = rt.min_tonnage if rt.min_tonnage is not None else 0
            max_t = rt.max_tonnage if rt.max_tonnage is not None else float("inf")

            if min_t <= tonnage <= max_t:
                band_width = max_t - min_t
                candidates.append((band_width, rt))

        if candidates:
            # Prefer narrowest matching band
            candidates.sort(key=lambda x: x[0])
            return candidates[0][1]

        # Fallback to any port-matching rate
        for rt in rule.rate_tables:
            port_ok = rt.port is None or port_lower in (rt.port or "").lower()
            if port_ok:
                return rt

        return None

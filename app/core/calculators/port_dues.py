"""
Port Dues Calculator.

Section 4.1.1:
  Basic fee per 100 tons + per 100 tons per 24h period (pro-rata)
  Reductions: 35% for non-cargo / coasters / passenger vessels
  Surcharge: 20% after 30 days if not engaged in cargo working
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta
from typing import List, Optional

from app.core.calculators.base import BaseDueCalculator, get_port_rate, ceil_unit
from app.core.rules.schemas import ExtractedRule, LineItem


class PortDuesCalculator(BaseDueCalculator):
    DUE_NAME = "Port Dues"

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
        inputs["gross_tonnage"] = gross_tonnage

        # Calculate days in port
        arrival_str = ops.get("arrival_time")
        departure_str = ops.get("departure_time")
        days_alongside_raw = ops.get("days_alongside")

        # Prefer explicit days_alongside when provided
        if days_alongside_raw is not None:
            try:
                days_in_port = float(days_alongside_raw)
            except Exception:
                days_in_port = 1.0
        elif arrival_str and departure_str:
            try:
                arrival = datetime.fromisoformat(str(arrival_str))
                departure = datetime.fromisoformat(str(departure_str))
                total_hours = (departure - arrival).total_seconds() / 3600
                days_in_port = total_hours / 24
            except Exception:
                days_in_port = 1.0
        else:
            days_in_port = 1.0

        inputs["days_in_port"] = round(days_in_port, 3)

        # Get rate table
        rate_table = get_port_rate(rule, port)
        if rate_table is None:
            warnings.append("No rate table found for Port Dues.")
            return LineItem(
                name=self.DUE_NAME, amount=None,
                formula_steps=steps, inputs_used=inputs,
                citations=rule.source_citations, confidence=rule.confidence,
                warnings=warnings,
            )

        # Extract rates from the rule
        # Port dues structure: basic_fee (entry) + incremental per 24h
        basic_fee_rate = rate_table.base_fee  # per 100 GT - entry fee
        incremental_rate = rate_table.incremental_rate  # per 100 GT per 24h
        unit = rate_table.incremental_unit or 100

        if basic_fee_rate is None:
            warnings.append("Basic fee rate not found in extracted rule for Port Dues.")
            basic_fee_rate = 0.0

        if incremental_rate is None:
            warnings.append("Incremental rate not found in extracted rule for Port Dues.")
            incremental_rate = 0.0

        inputs["basic_fee_rate"] = basic_fee_rate
        inputs["incremental_rate"] = incremental_rate
        inputs["billing_unit"] = f"per {int(unit)} GT"

        num_units = ceil_unit(gross_tonnage, unit)
        steps.append(f"Gross Tonnage = {gross_tonnage:,.0f} GT")
        steps.append(f"Units = ⌈{gross_tonnage:,.0f} ÷ {int(unit)}⌉ = {num_units}")
        steps.append(f"Days in port = {days_in_port:.3f} days ({days_in_port*24:.1f} hrs)")

        # Basic fee (entry charge)
        basic_component = num_units * basic_fee_rate
        steps.append(
            f"Basic entry fee = {num_units} × R{basic_fee_rate:,.2f} = R{basic_component:,.2f}"
        )

        # Incremental per 24h (pro-rata)
        # Per 24h period, part thereof pro-rata
        incremental_component = num_units * incremental_rate * days_in_port
        steps.append(
            f"Incremental fee = {num_units} × R{incremental_rate:,.2f} × {days_in_port:.3f} days "
            f"= R{incremental_component:,.2f}"
        )

        amount_ex_vat = basic_component + incremental_component
        steps.append(
            f"Total (excl. VAT) = R{basic_component:,.2f} + R{incremental_component:,.2f} "
            f"= R{amount_ex_vat:,.2f}"
        )

        # Check for reductions
        # Exporting cargo = cargo working vessel → no 35% reduction normally
        activity = ops.get("activity", "").lower()
        is_cargo_working = any(
            kw in activity for kw in ["export", "import", "loading", "discharging", "cargo"]
        )
        steps.append(
            f"Activity: '{ops.get('activity', 'N/A')}' — cargo working: {is_cargo_working}"
        )

        # Check <12 hour reduction (15%)
        if days_in_port < 0.5:
            reduction_15 = amount_ex_vat * 0.15
            amount_ex_vat -= reduction_15
            steps.append(f"15% reduction (< 12 hours stay): -R{reduction_15:,.2f}")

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

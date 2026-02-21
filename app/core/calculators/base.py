"""
Base calculator class.
All due calculators inherit from this; they receive an ExtractedRule
and vessel profile, then compute deterministically.
"""
from __future__ import annotations

import math
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Tuple

from app.core.rules.schemas import ExtractedRule, LineItem, Citation, RateTable


def ceil_unit(value: float, unit: float) -> int:
    """Return ceiling of (value / unit) — used for 'per 100 tons or part thereof'."""
    return math.ceil(value / unit)


def get_port_rate(rule: ExtractedRule, port: str) -> Optional[RateTable]:
    """
    Select the best matching RateTable for a given port.
    Priority: exact port match > None (all ports).
    """
    port_lower = port.lower()

    # Exact match
    for rt in rule.rate_tables:
        if rt.port and rt.port.lower() == port_lower:
            return rt

    # Partial match (e.g., "Durban" matches "port of durban")
    for rt in rule.rate_tables:
        if rt.port and (port_lower in rt.port.lower() or rt.port.lower() in port_lower):
            return rt

    # Fallback: first table with no port specified (applies to all)
    for rt in rule.rate_tables:
        if rt.port is None:
            return rt

    # Last resort: first rate table
    if rule.rate_tables:
        return rule.rate_tables[0]

    return None


def get_tonnage_rate(
    rule: ExtractedRule, port: str, tonnage: float
) -> Optional[RateTable]:
    """
    Select the rate table band matching a specific tonnage value.
    Used for tiered Towage tariffs.
    """
    port_lower = port.lower()
    candidates = []

    for rt in rule.rate_tables:
        port_match = (
            rt.port is None
            or rt.port.lower() == port_lower
            or port_lower in (rt.port or "").lower()
        )
        if not port_match:
            continue

        in_band = True
        if rt.min_tonnage is not None and tonnage < rt.min_tonnage:
            in_band = False
        if rt.max_tonnage is not None and tonnage > rt.max_tonnage:
            in_band = False

        if in_band:
            candidates.append(rt)

    # Prefer narrower band
    if candidates:
        candidates.sort(
            key=lambda r: (
                (r.max_tonnage or float("inf")) - (r.min_tonnage or 0)
            )
        )
        return candidates[0]

    # Fallback: any port rate
    return get_port_rate(rule, port)


class BaseDueCalculator(ABC):
    """Abstract base for all port due calculators."""

    DUE_NAME: str = "Unknown Due"

    def __init__(self, vat_rate: float = 0.15):
        self.vat_rate = vat_rate

    @abstractmethod
    def compute(
        self,
        rule: ExtractedRule,
        vessel_profile: dict,
        port: str,
        include_vat: bool = True,
    ) -> LineItem:
        """Compute the due amount from the extracted rule and vessel profile."""
        ...

    def _apply_vat(self, amount: float, include_vat: bool) -> Tuple[float, List[str]]:
        """Return (final_amount, vat_steps)."""
        steps = []
        if include_vat:
            vat = amount * self.vat_rate
            final = amount + vat
            steps.append(
                f"VAT ({self.vat_rate*100:.0f}%) = {amount:,.2f} × {self.vat_rate} = {vat:,.2f}"
            )
            steps.append(f"Total incl. VAT = {amount:,.2f} + {vat:,.2f} = {final:,.2f}")
            return final, steps
        return amount, ["VAT excluded (include_vat=false)"]

    def _warn_low_confidence(self, rule: ExtractedRule) -> List[str]:
        warnings = []
        if rule.confidence < 0.5:
            warnings.append(
                f"Low confidence ({rule.confidence:.2f}) in extracted rule for '{self.DUE_NAME}'. "
                "Result may be inaccurate — review retrieved evidence."
            )
        return warnings

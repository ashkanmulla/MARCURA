"""
Additional VTS Dues tests — kept separate for clarity.
The main VTS tests live in test_light_dues.py (class TestVTSDues).
This file provides integration-style tests with different vessel profiles.
"""
import pytest
from app.core.calculators.vts_dues import VTSDuesCalculator
from app.core.rules.schemas import ExtractedRule, RateTable, Citation


def make_vts_rule() -> ExtractedRule:
    return ExtractedRule(
        due_name="VTS Dues",
        basis="gross_tonnage",
        billing_unit="per_gt",
        rate_tables=[
            RateTable(port="Durban", incremental_rate=0.65, incremental_unit=1, minimum_fee=235.52),
            RateTable(port="Saldanha Bay", incremental_rate=0.65, incremental_unit=1, minimum_fee=235.52),
            RateTable(port=None, incremental_rate=0.54, incremental_unit=1, minimum_fee=235.52),
        ],
        confidence=0.95,
        source_citations=[Citation(page=11, section="2.1.1", quote="per GT per port call", confidence=0.95)],
    )


@pytest.mark.parametrize("port,gt,expected_ex_vat", [
    ("Durban", 51300, 33345.0),      # 51300 × 0.65
    ("Richards Bay", 51300, 27702.0), # 51300 × 0.54
    ("Cape Town", 20000, 10800.0),    # 20000 × 0.54
    ("Durban", 200, 235.52),          # min fee kicks in
])
def test_vts_parametrized(port, gt, expected_ex_vat):
    calc = VTSDuesCalculator(vat_rate=0.15)
    rule = make_vts_rule()
    profile = {
        "technical_specs": {"gross_tonnage": gt, "loa_meters": 100, "dwt": gt * 1.5},
        "operational_data": {"num_operations": 1},
    }
    item = calc.compute(rule, profile, port, include_vat=False)
    assert item.amount is not None, f"Expected amount for {port}, got None"
    assert abs(item.amount - expected_ex_vat) < 0.5, (
        f"{port} GT={gt}: expected {expected_ex_vat}, got {item.amount}"
    )

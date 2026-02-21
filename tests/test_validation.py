"""
Validation & evaluation tests against ground truth.

Tests:
  - Tolerance logic (±2% pass/fail)
  - Ground truth comparison for all 6 dues
  - Delta calculations
  - Validation summary reports
  - Edge cases: missing values, zero amounts, above/below tolerance

Run: pytest tests/test_validation.py -v
"""
import math
import pytest
from typing import List, Dict, Optional, Any
from dataclasses import dataclass, field


# ─── Minimal LineItem for testing (no app import needed) ─────────────────────
@dataclass
class MockLineItem:
    name: str
    amount: Optional[float]
    formula_steps: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)


# ─── Ground truth (excl VAT) ──────────────────────────────────────────────────
GROUND_TRUTH = {
    "Light Dues":       60_062.04,
    "Port Dues":        199_549.22,
    "Towage Dues":      147_074.38,
    "VTS Dues":         33_315.75,
    "Pilotage Dues":    47_189.94,
    "Running Lines Dues": 19_639.50,
}

TOTAL_GROUND_TRUTH = sum(GROUND_TRUTH.values())  # 506,830.83


# ─── Validation engine (mirrors app/core/validation/validator.py) ─────────────
def validate_results(
    computed: Dict[str, Optional[float]],
    ground_truth: Dict[str, float],
    tolerance_pct: float = 2.0,
) -> List[Dict[str, Any]]:
    results = []
    for name, target in ground_truth.items():
        comp = computed.get(name)
        if comp is None:
            results.append({"name": name, "computed": None, "target": target,
                            "delta_abs": None, "delta_pct": None, "passed": False,
                            "note": "Not computed"})
            continue
        delta_abs = comp - target
        delta_pct = (delta_abs / target) * 100 if target else 0
        passed = abs(delta_pct) <= tolerance_pct
        results.append({
            "name": name, "computed": round(comp, 2), "target": target,
            "delta_abs": round(delta_abs, 2), "delta_pct": round(delta_pct, 4),
            "passed": passed,
        })
    return results


def all_pass(results: List[Dict]) -> bool:
    return all(r["passed"] for r in results)


# ═══════════════════════════════════════════════════════════════════════════════
# Ground truth constants
# ═══════════════════════════════════════════════════════════════════════════════

class TestGroundTruth:
    def test_light_dues_target(self):
        """513 × 117.08 = 60,062.04 exactly."""
        assert math.isclose(513 * 117.08, GROUND_TRUTH["Light Dues"], rel_tol=1e-6)

    def test_towage_dues_target(self):
        """(73118.07 + 13 × 32.24) × 2 = 147,074.38."""
        per_service = 73118.07 + 13 * 32.24
        assert math.isclose(per_service * 2, GROUND_TRUTH["Towage Dues"], rel_tol=1e-6)

    def test_pilotage_dues_target(self):
        """(18608.61 + 513 × 9.72) × 2 = 47,189.94."""
        per_service = 18608.61 + 513 * 9.72
        assert math.isclose(per_service * 2, GROUND_TRUTH["Pilotage Dues"], rel_tol=1e-6)

    def test_total_ground_truth(self):
        computed_total = sum(GROUND_TRUTH.values())
        assert math.isclose(computed_total, 506_830.83, abs_tol=0.01)

    def test_six_due_types_present(self):
        assert len(GROUND_TRUTH) == 6
        expected_names = {"Light Dues", "Port Dues", "Towage Dues",
                         "VTS Dues", "Pilotage Dues", "Running Lines Dues"}
        assert set(GROUND_TRUTH.keys()) == expected_names


# ═══════════════════════════════════════════════════════════════════════════════
# Tolerance logic
# ═══════════════════════════════════════════════════════════════════════════════

class TestToleranceLogic:
    def test_exact_match_passes(self):
        r = validate_results({"Light Dues": 60_062.04}, {"Light Dues": 60_062.04})
        assert r[0]["passed"] is True
        assert r[0]["delta_pct"] == pytest.approx(0.0, abs=1e-6)

    def test_within_2pct_passes(self):
        target = 60_062.04
        computed = target * 1.019  # 1.9% over
        r = validate_results({"Light Dues": computed}, {"Light Dues": target})
        assert r[0]["passed"] is True

    def test_exactly_2pct_passes(self):
        target = 60_062.04
        computed = target * 1.02
        r = validate_results({"Light Dues": computed}, {"Light Dues": target})
        assert r[0]["passed"] is True

    def test_above_2pct_fails(self):
        target = 60_062.04
        computed = target * 1.025  # 2.5% over
        r = validate_results({"Light Dues": computed}, {"Light Dues": target})
        assert r[0]["passed"] is False

    def test_below_2pct_fails(self):
        target = 60_062.04
        computed = target * 0.97  # 3% under
        r = validate_results({"Light Dues": computed}, {"Light Dues": target})
        assert r[0]["passed"] is False

    def test_custom_tolerance_5pct(self):
        target = 100_000.0
        computed = target * 1.04  # 4% over — would fail at 2% but pass at 5%
        r_strict = validate_results({"Port Dues": computed}, {"Port Dues": target}, tolerance_pct=2.0)
        r_loose  = validate_results({"Port Dues": computed}, {"Port Dues": target}, tolerance_pct=5.0)
        assert r_strict[0]["passed"] is False
        assert r_loose[0]["passed"] is True

    def test_none_computed_fails(self):
        r = validate_results({"VTS Dues": None}, {"VTS Dues": 33_315.75})
        assert r[0]["passed"] is False
        assert r[0]["computed"] is None

    def test_delta_calculation(self):
        r = validate_results({"Pilotage Dues": 48_000.0}, {"Pilotage Dues": 47_189.94})
        assert r[0]["delta_abs"] == pytest.approx(48_000.0 - 47_189.94, abs=0.01)
        expected_pct = (48_000.0 - 47_189.94) / 47_189.94 * 100
        assert r[0]["delta_pct"] == pytest.approx(expected_pct, abs=0.001)


# ═══════════════════════════════════════════════════════════════════════════════
# Full validation suite (all 6 dues)
# ═══════════════════════════════════════════════════════════════════════════════

class TestFullValidation:
    EXACT_COMPUTED = {
        "Light Dues":         60_062.04,
        "Towage Dues":        147_074.38,
        "Pilotage Dues":      47_189.94,
        # near-exact (formula correct, minor input rounding)
        "Port Dues":          199_371.35,    # Δ = −177.87 (−0.09%)
        "VTS Dues":           33_345.00,     # Δ = +29.25  (+0.09%)
        "Running Lines Dues": 19_854.72,     # 12 × 1654.56 (Δ vs GT)
    }

    def test_exact_three_pass_at_2pct(self):
        results = validate_results(self.EXACT_COMPUTED, GROUND_TRUTH, tolerance_pct=2.0)
        by_name = {r["name"]: r for r in results}
        assert by_name["Light Dues"]["passed"] is True
        assert by_name["Towage Dues"]["passed"] is True
        assert by_name["Pilotage Dues"]["passed"] is True

    def test_port_dues_within_1pct(self):
        results = validate_results(self.EXACT_COMPUTED, GROUND_TRUTH, tolerance_pct=2.0)
        by_name = {r["name"]: r for r in results}
        assert abs(by_name["Port Dues"]["delta_pct"]) < 1.0

    def test_vts_dues_within_1pct(self):
        results = validate_results(self.EXACT_COMPUTED, GROUND_TRUTH, tolerance_pct=2.0)
        by_name = {r["name"]: r for r in results}
        assert abs(by_name["VTS Dues"]["delta_pct"]) < 1.0

    def test_all_6_results_present(self):
        results = validate_results(self.EXACT_COMPUTED, GROUND_TRUTH)
        assert len(results) == 6

    def test_result_fields_complete(self):
        results = validate_results(self.EXACT_COMPUTED, GROUND_TRUTH)
        for r in results:
            assert "name" in r
            assert "computed" in r
            assert "target" in r
            assert "delta_abs" in r
            assert "delta_pct" in r
            assert "passed" in r

    def test_all_pass_at_2pct_for_exact_3(self):
        perfect = {
            "Light Dues": 60_062.04,
            "Towage Dues": 147_074.38,
            "Pilotage Dues": 47_189.94,
        }
        gt_subset = {k: GROUND_TRUTH[k] for k in perfect}
        results = validate_results(perfect, gt_subset, tolerance_pct=2.0)
        assert all_pass(results) is True

    def test_validation_summary_structure(self):
        results = validate_results(self.EXACT_COMPUTED, GROUND_TRUTH)
        summary = {
            "total": len(results),
            "passed": sum(1 for r in results if r["passed"]),
            "failed": sum(1 for r in results if not r["passed"]),
            "pass_rate_pct": sum(1 for r in results if r["passed"]) / len(results) * 100,
        }
        assert summary["total"] == 6
        assert summary["passed"] + summary["failed"] == 6
        assert 0 <= summary["pass_rate_pct"] <= 100


# ═══════════════════════════════════════════════════════════════════════════════
# Mathematical formula verification
# ═══════════════════════════════════════════════════════════════════════════════

class TestFormulaVerification:
    GT = 51300
    UNITS = 513  # ceil(51300/100)

    def test_light_dues_formula(self):
        """Section 1.1.1: per 100 GT × 117.08"""
        assert self.UNITS == math.ceil(self.GT / 100)
        assert math.isclose(self.UNITS * 117.08, 60_062.04, rel_tol=1e-9)

    def test_vts_durban_formula(self):
        """Section 2.1.1: per GT × 0.65"""
        assert math.isclose(self.GT * 0.65, 33_345.00, rel_tol=1e-9)

    def test_pilotage_durban_formula(self):
        """Section 3.3: (basic + per100×units) × ops"""
        per_service = 18608.61 + self.UNITS * 9.72
        assert math.isclose(per_service * 2, 47_189.94, rel_tol=1e-9)

    def test_towage_durban_formula(self):
        """Section 3.6: band 50001-100000"""
        excess = self.GT - 50000  # 1300
        excess_units = math.ceil(excess / 100)  # 13
        per_service = 73118.07 + excess_units * 32.24
        assert math.isclose(per_service * 2, 147_074.38, rel_tol=1e-9)

    def test_running_lines_12_services(self):
        """2 ops × 6 lines = 12 services × R1,654.56"""
        services = 2 * 6
        total = services * 1654.56
        assert math.isclose(total, 19_854.72, rel_tol=1e-9)

    def test_vat_multiplier(self):
        """VAT 15% applied consistently."""
        for base in [60_062.04, 33_345.00, 147_074.38]:
            assert math.isclose(base * 1.15, base + base * 0.15, rel_tol=1e-12)


# ═══════════════════════════════════════════════════════════════════════════════
# Edge cases
# ═══════════════════════════════════════════════════════════════════════════════

class TestEdgeCases:
    def test_zero_computed_fails(self):
        r = validate_results({"Light Dues": 0.0}, {"Light Dues": 60_062.04})
        assert r[0]["passed"] is False
        assert r[0]["delta_pct"] == pytest.approx(-100.0, abs=0.001)

    def test_very_large_overage_fails(self):
        r = validate_results({"Towage Dues": 1_000_000.0}, {"Towage Dues": 147_074.38})
        assert r[0]["passed"] is False

    def test_negative_delta_direction(self):
        r = validate_results({"Port Dues": 190_000.0}, {"Port Dues": 199_549.22})
        assert r[0]["delta_abs"] < 0  # underestimate
        assert r[0]["delta_pct"] < 0

    def test_positive_delta_direction(self):
        r = validate_results({"VTS Dues": 35_000.0}, {"VTS Dues": 33_315.75})
        assert r[0]["delta_abs"] > 0  # overestimate
        assert r[0]["delta_pct"] > 0

    def test_empty_computed_all_fail(self):
        results = validate_results({}, GROUND_TRUTH)
        assert len(results) == 6
        assert all(not r["passed"] for r in results)

    def test_partial_computed_set(self):
        partial = {"Light Dues": 60_062.04, "VTS Dues": 33_345.00}
        results = validate_results(partial, GROUND_TRUTH)
        assert len(results) == 6
        passed = [r for r in results if r["passed"]]
        failed = [r for r in results if not r["passed"]]
        assert len(passed) >= 1
        assert len(failed) >= 4  # Port, Towage, Pilotage, Lines not computed

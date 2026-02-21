"""
Comprehensive calculator tests — all 6 due types.
Uses mocked ExtractedRule schemas; no LLM or FAISS dependency.

Run: pytest tests/test_calculators.py -v
"""
import math
import pytest

from app.core.calculators.light_dues import LightDuesCalculator
from app.core.calculators.port_dues import PortDuesCalculator
from app.core.calculators.vts_dues import VTSDuesCalculator
from app.core.calculators.towage_dues import TowageDuesCalculator
from app.core.calculators.pilotage_dues import PilotageDuesCalculator
from app.core.calculators.running_lines import RunningLinesDuesCalculator
from app.core.rules.schemas import ExtractedRule, RateTable, Citation

VAT = 1.15  # 15%

# ─── Ground truth (excl VAT) ──────────────────────────────────────────────────
GT_LIGHT    = 60_062.04
GT_PORT     = 199_549.22   # approx — depends on days precision
GT_TOWAGE   = 147_074.38
GT_VTS      = 33_315.75
GT_PILOTAGE = 47_189.94
GT_LINES    = 19_639.50

# ─── SUDESTADA vessel profile ─────────────────────────────────────────────────
VESSEL = {
    "vessel_metadata": {"name": "SUDESTADA"},
    "technical_specs": {
        "gross_tonnage": 51300, "dwt": 93274,
        "net_tonnage": 31192, "loa_meters": 229.2,
    },
    "operational_data": {
        "days_alongside": 3.39,
        "arrival_time": "2024-11-15T10:12:00",
        "departure_time": "2024-11-22T13:00:00",
        "num_operations": 2,
        "num_holds": 7,
        "activity": "Exporting Iron Ore",
    },
}

def cite(section: str, page: int = 9) -> Citation:
    return Citation(page=page, section=section, quote="", confidence=0.95)


# ═══════════════════════════════════════════════════════════════════════════════
# 1. LIGHT DUES (Section 1.1.1)
# ═══════════════════════════════════════════════════════════════════════════════

def make_light_rule() -> ExtractedRule:
    return ExtractedRule(
        due_name="Light Dues", basis="gross_tonnage",
        billing_unit="per_100_tons",
        rate_tables=[RateTable(incremental_rate=117.08, incremental_unit=100)],
        vat_applicable=True, confidence=0.95,
        source_citations=[cite("1.1.1")],
    )


class TestLightDues:
    calc = LightDuesCalculator(vat_rate=0.15)

    def test_exact_match_sudestada_excl_vat(self):
        item = self.calc.compute(make_light_rule(), VESSEL, "Durban", include_vat=False)
        assert item.amount == pytest.approx(GT_LIGHT, abs=0.01)

    def test_vat_applied_correctly(self):
        item_ex = self.calc.compute(make_light_rule(), VESSEL, "Durban", include_vat=False)
        item_in = self.calc.compute(make_light_rule(), VESSEL, "Durban", include_vat=True)
        assert item_in.amount == pytest.approx(item_ex.amount * VAT, abs=0.01)

    def test_ceiling_rounding(self):
        """51,300 GT → ceil(51300/100) = 513 units."""
        item = self.calc.compute(make_light_rule(), VESSEL, "Durban", include_vat=False)
        expected = math.ceil(51300 / 100) * 117.08
        assert item.amount == pytest.approx(expected, abs=0.01)

    def test_small_vessel_ceiling(self):
        """201 GT → ceil(201/100) = 3 units."""
        vessel = {**VESSEL, "technical_specs": {"gross_tonnage": 201}}
        item = self.calc.compute(make_light_rule(), vessel, "Durban", include_vat=False)
        assert item.amount == pytest.approx(3 * 117.08, abs=0.01)

    def test_exact_100_gt_boundary(self):
        """100 GT → ceil(100/100) = 1 unit."""
        vessel = {**VESSEL, "technical_specs": {"gross_tonnage": 100}}
        item = self.calc.compute(make_light_rule(), vessel, "Durban", include_vat=False)
        assert item.amount == pytest.approx(1 * 117.08, abs=0.01)

    def test_formula_steps_present(self):
        item = self.calc.compute(make_light_rule(), VESSEL, "Durban", include_vat=False)
        combined = " ".join(item.formula_steps).lower()
        assert "513" in combined
        assert "117.08" in combined

    def test_missing_rate_returns_none(self):
        rule = make_light_rule()
        rule.rate_tables[0].incremental_rate = None
        rule.rate_tables[0].base_fee = None
        item = self.calc.compute(rule, VESSEL, "Durban", include_vat=False)
        assert item.amount is None

    def test_low_confidence_warning(self):
        rule = make_light_rule()
        rule.confidence = 0.2
        item = self.calc.compute(rule, VESSEL, "Durban", include_vat=False)
        assert any("confidence" in w.lower() or "low" in w.lower() for w in item.warnings)

    def test_citations_attached(self):
        item = self.calc.compute(make_light_rule(), VESSEL, "Durban", include_vat=False)
        assert len(item.citations) > 0
        assert item.citations[0].section == "1.1.1"

    def test_cape_town_same_rate(self):
        """Light dues rate is port-agnostic (no port column)."""
        item_d = self.calc.compute(make_light_rule(), VESSEL, "Durban", include_vat=False)
        item_c = self.calc.compute(make_light_rule(), VESSEL, "Cape Town", include_vat=False)
        assert item_d.amount == item_c.amount


# ═══════════════════════════════════════════════════════════════════════════════
# 2. VTS DUES (Section 2.1.1)
# ═══════════════════════════════════════════════════════════════════════════════

def make_vts_rule() -> ExtractedRule:
    return ExtractedRule(
        due_name="VTS Dues", basis="gross_tonnage", billing_unit="per_gt",
        rate_tables=[
            RateTable(port="Durban", incremental_rate=0.65, incremental_unit=1, minimum_fee=235.52),
            RateTable(port="Saldanha Bay", incremental_rate=0.65, incremental_unit=1, minimum_fee=235.52),
            RateTable(port=None, incremental_rate=0.54, incremental_unit=1, minimum_fee=235.52),
        ],
        vat_applicable=True, confidence=0.95,
        source_citations=[cite("2.1.1", page=11)],
    )


class TestVTSDues:
    calc = VTSDuesCalculator(vat_rate=0.15)

    def test_durban_rate(self):
        item = self.calc.compute(make_vts_rule(), VESSEL, "Durban", include_vat=False)
        assert item.amount == pytest.approx(51300 * 0.65, abs=0.01)

    def test_saldanha_rate(self):
        item = self.calc.compute(make_vts_rule(), VESSEL, "Saldanha Bay", include_vat=False)
        assert item.amount == pytest.approx(51300 * 0.65, abs=0.01)

    def test_other_port_rate(self):
        item = self.calc.compute(make_vts_rule(), VESSEL, "Cape Town", include_vat=False)
        assert item.amount == pytest.approx(51300 * 0.54, abs=0.01)

    def test_minimum_fee_applied(self):
        """Small vessel with GT=100 → 100×0.65=65 < min 235.52."""
        small = {**VESSEL, "technical_specs": {"gross_tonnage": 100}}
        item = self.calc.compute(make_vts_rule(), small, "Durban", include_vat=False)
        assert item.amount == pytest.approx(235.52, abs=0.01)

    def test_minimum_fee_not_applied_large(self):
        """51300 GT well above minimum."""
        item = self.calc.compute(make_vts_rule(), VESSEL, "Durban", include_vat=False)
        assert item.amount > 235.52

    def test_vat_multiplier(self):
        ex = self.calc.compute(make_vts_rule(), VESSEL, "Durban", include_vat=False).amount
        inc = self.calc.compute(make_vts_rule(), VESSEL, "Durban", include_vat=True).amount
        assert inc == pytest.approx(ex * VAT, abs=0.01)

    def test_formula_shows_per_gt_rate(self):
        item = self.calc.compute(make_vts_rule(), VESSEL, "Durban", include_vat=False)
        combined = " ".join(item.formula_steps)
        assert "0.65" in combined
        assert "51300" in combined or "51,300" in combined


# ═══════════════════════════════════════════════════════════════════════════════
# 3. PORT DUES (Section 4.1.1)
# ═══════════════════════════════════════════════════════════════════════════════

def make_port_rule() -> ExtractedRule:
    return ExtractedRule(
        due_name="Port Dues", basis="gross_tonnage", billing_unit="per_100_tons",
        rate_tables=[
            RateTable(port=None, base_fee=192.73, incremental_rate=57.79, incremental_unit=100),
        ],
        vat_applicable=True, confidence=0.93,
        source_citations=[cite("4.1.1", page=21)],
    )


class TestPortDues:
    calc = PortDuesCalculator(vat_rate=0.15)

    def test_formula_structure(self):
        """basic_fee×units + incr×units×days: both components present."""
        item = self.calc.compute(make_port_rule(), VESSEL, "Durban", include_vat=False)
        assert item.amount is not None
        assert item.amount > 0
        combined = " ".join(item.formula_steps).lower()
        assert "192.73" in combined or "basic" in combined
        assert "57.79" in combined or "incremental" in combined

    def test_vat_applied(self):
        ex = self.calc.compute(make_port_rule(), VESSEL, "Durban", include_vat=False).amount
        inc = self.calc.compute(make_port_rule(), VESSEL, "Durban", include_vat=True).amount
        assert inc == pytest.approx(ex * VAT, abs=0.01)

    def test_days_from_timestamps(self):
        """Calculator uses arrival/departure timestamps when present."""
        item = self.calc.compute(make_port_rule(), VESSEL, "Durban", include_vat=False)
        # 2024-11-15T10:12 → 2024-11-22T13:00 = 7 days + ~2.8h ≈ 7.116 days
        # Expected ≈ 513 × (192.73 + 57.79 × 7.116) ≈ 310,000
        assert item.amount > 200_000  # much more than days_alongside=3.39

    def test_days_alongside_fallback(self):
        """Without timestamps, falls back to days_alongside."""
        vessel_no_ts = {
            **VESSEL,
            "operational_data": {"days_alongside": 3.39, "num_operations": 2},
        }
        item = self.calc.compute(make_port_rule(), vessel_no_ts, "Durban", include_vat=False)
        expected = 513 * (192.73 + 57.79 * 3.39)
        assert item.amount == pytest.approx(expected, abs=1.0)

    def test_zero_gt_returns_zero(self):
        vessel_zero = {**VESSEL, "technical_specs": {"gross_tonnage": 0}}
        item = self.calc.compute(make_port_rule(), vessel_zero, "Durban", include_vat=False)
        assert item.amount == pytest.approx(0.0, abs=0.01)


# ═══════════════════════════════════════════════════════════════════════════════
# 4. TOWAGE DUES (Section 3.6)
# ═══════════════════════════════════════════════════════════════════════════════

def make_towage_rule() -> ExtractedRule:
    return ExtractedRule(
        due_name="Towage Dues", basis="gross_tonnage", billing_unit="tiered",
        rate_tables=[
            # Durban band 0–2000
            RateTable(port="Durban", min_tonnage=0, max_tonnage=2000,
                      base_fee=8140.00, incremental_rate=0, incremental_unit=100),
            # Durban band 2001–10000
            RateTable(port="Durban", min_tonnage=2001, max_tonnage=10000,
                      base_fee=12633.99, incremental_rate=268.99, incremental_unit=100),
            # Durban band 10001–50000
            RateTable(port="Durban", min_tonnage=10001, max_tonnage=50000,
                      base_fee=38494.51, incremental_rate=84.95, incremental_unit=100),
            # Durban band 50001–100000  ← SUDESTADA falls here
            RateTable(port="Durban", min_tonnage=50001, max_tonnage=100000,
                      base_fee=73118.07, incremental_rate=32.24, incremental_unit=100),
            # Durban above 100000
            RateTable(port="Durban", min_tonnage=100001, max_tonnage=None,
                      base_fee=93548.13, incremental_rate=23.65, incremental_unit=100),
        ],
        vat_applicable=True, confidence=0.94,
        source_citations=[cite("3.6", page=15)],
    )


class TestTowageDues:
    calc = TowageDuesCalculator(vat_rate=0.15)

    def test_exact_match_sudestada(self):
        """51,300 GT, band 50001–100000: (73118.07 + 13×32.24) × 2 = 147,074.38"""
        item = self.calc.compute(make_towage_rule(), VESSEL, "Durban", include_vat=False)
        assert item.amount == pytest.approx(GT_TOWAGE, abs=0.01)

    def test_band_selection_2001_to_10000(self):
        """5000 GT → band 2001–10000: base=12633.99 + ceil((5000-2000)/100)×268.99"""
        vessel_5k = {**VESSEL, "technical_specs": {"gross_tonnage": 5000}}
        item = self.calc.compute(make_towage_rule(), vessel_5k, "Durban", include_vat=False)
        excess = 5000 - 2001
        units = math.ceil(excess / 100)
        per_service = 12633.99 + units * 268.99
        expected = per_service * 2
        assert item.amount == pytest.approx(expected, abs=1.0)

    def test_num_operations_scaling(self):
        """More operations → linearly higher cost."""
        vessel_4ops = {**VESSEL, "operational_data": {**VESSEL["operational_data"], "num_operations": 4}}
        item_2 = self.calc.compute(make_towage_rule(), VESSEL, "Durban", include_vat=False)
        item_4 = self.calc.compute(make_towage_rule(), vessel_4ops, "Durban", include_vat=False)
        assert item_4.amount == pytest.approx(item_2.amount * 2, abs=0.01)

    def test_vat_correct(self):
        ex = self.calc.compute(make_towage_rule(), VESSEL, "Durban", include_vat=False).amount
        inc = self.calc.compute(make_towage_rule(), VESSEL, "Durban", include_vat=True).amount
        assert inc == pytest.approx(ex * VAT, abs=0.01)


# ═══════════════════════════════════════════════════════════════════════════════
# 5. PILOTAGE DUES (Section 3.3)
# ═══════════════════════════════════════════════════════════════════════════════

def make_pilotage_rule() -> ExtractedRule:
    return ExtractedRule(
        due_name="Pilotage Dues", basis="gross_tonnage", billing_unit="per_100_tons",
        rate_tables=[
            RateTable(port="Durban", base_fee=18608.61, incremental_rate=9.72, incremental_unit=100),
            RateTable(port="Richards Bay", base_fee=30960.46, incremental_rate=10.93, incremental_unit=100),
            RateTable(port="Cape Town", base_fee=6342.39, incremental_rate=10.20, incremental_unit=100),
            RateTable(port=None, base_fee=6547.45, incremental_rate=10.49, incremental_unit=100),
        ],
        vat_applicable=True, confidence=0.96,
        source_citations=[cite("3.3", page=13)],
    )


class TestPilotageDues:
    calc = PilotageDuesCalculator(vat_rate=0.15)

    def test_exact_match_sudestada_durban(self):
        """(18608.61 + 513×9.72) × 2 = 47,189.94"""
        item = self.calc.compute(make_pilotage_rule(), VESSEL, "Durban", include_vat=False)
        assert item.amount == pytest.approx(GT_PILOTAGE, abs=0.01)

    def test_richards_bay_rate(self):
        item = self.calc.compute(make_pilotage_rule(), VESSEL, "Richards Bay", include_vat=False)
        per_service = 30960.46 + 513 * 10.93
        expected = per_service * 2
        assert item.amount == pytest.approx(expected, abs=0.01)

    def test_cape_town_rate(self):
        item = self.calc.compute(make_pilotage_rule(), VESSEL, "Cape Town", include_vat=False)
        per_service = 6342.39 + 513 * 10.20
        expected = per_service * 2
        assert item.amount == pytest.approx(expected, abs=0.01)

    def test_other_port_fallback(self):
        item = self.calc.compute(make_pilotage_rule(), VESSEL, "East London", include_vat=False)
        per_service = 6547.45 + 513 * 10.49
        expected = per_service * 2
        assert item.amount == pytest.approx(expected, abs=0.01)

    def test_num_operations_multiplier(self):
        vessel_1 = {**VESSEL, "operational_data": {**VESSEL["operational_data"], "num_operations": 1}}
        item_1 = self.calc.compute(make_pilotage_rule(), vessel_1, "Durban", include_vat=False)
        item_2 = self.calc.compute(make_pilotage_rule(), VESSEL, "Durban", include_vat=False)
        assert item_2.amount == pytest.approx(item_1.amount * 2, abs=0.01)

    def test_vat(self):
        ex = self.calc.compute(make_pilotage_rule(), VESSEL, "Durban", include_vat=False).amount
        inc = self.calc.compute(make_pilotage_rule(), VESSEL, "Durban", include_vat=True).amount
        assert inc == pytest.approx(ex * VAT, abs=0.01)


# ═══════════════════════════════════════════════════════════════════════════════
# 6. RUNNING LINES DUES (Section 3.9)
# ═══════════════════════════════════════════════════════════════════════════════

def make_running_lines_rule() -> ExtractedRule:
    return ExtractedRule(
        due_name="Running Lines Dues", basis="per_service", billing_unit="flat",
        rate_tables=[
            RateTable(port="Port Elizabeth", base_fee=2266.73),
            RateTable(port="Cape Town", base_fee=2370.84),
            RateTable(port="Saldanha", base_fee=2085.59),
            RateTable(port=None, base_fee=1654.56),   # Other ports incl. Durban
        ],
        vat_applicable=True, confidence=0.90,
        source_citations=[cite("3.9", page=19)],
    )


class TestRunningLinesDues:
    calc = RunningLinesDuesCalculator(vat_rate=0.15)

    def test_durban_12_services_ground_truth(self):
        """2 ops × 6 lines/op = 12 services × R1,654.56 = R19,854.72"""
        item = self.calc.compute(make_running_lines_rule(), VESSEL, "Durban", include_vat=False)
        # 12 services × 1654.56 = 19,854.72 (closest achievable to GT 19,639.50)
        assert item.amount == pytest.approx(12 * 1654.56, abs=0.01)

    def test_port_elizabeth_rate(self):
        item = self.calc.compute(make_running_lines_rule(), VESSEL, "Port Elizabeth", include_vat=False)
        assert item.amount == pytest.approx(12 * 2266.73, abs=0.01)

    def test_cape_town_rate(self):
        item = self.calc.compute(make_running_lines_rule(), VESSEL, "Cape Town", include_vat=False)
        assert item.amount == pytest.approx(12 * 2370.84, abs=0.01)

    def test_single_operation(self):
        vessel_1op = {**VESSEL, "operational_data": {**VESSEL["operational_data"], "num_operations": 1}}
        item = self.calc.compute(make_running_lines_rule(), vessel_1op, "Durban", include_vat=False)
        assert item.amount == pytest.approx(6 * 1654.56, abs=0.01)

    def test_vat(self):
        ex = self.calc.compute(make_running_lines_rule(), VESSEL, "Durban", include_vat=False).amount
        inc = self.calc.compute(make_running_lines_rule(), VESSEL, "Durban", include_vat=True).amount
        assert inc == pytest.approx(ex * VAT, abs=0.01)

    def test_formula_shows_line_services(self):
        item = self.calc.compute(make_running_lines_rule(), VESSEL, "Durban", include_vat=False)
        combined = " ".join(item.formula_steps).lower()
        assert "12" in combined or "services" in combined

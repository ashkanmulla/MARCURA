"""
Unit tests for Light Dues and VTS Dues calculators.
Uses mocked ExtractedRule schemas — no LLM or FAISS dependency.
"""
import pytest
from app.core.calculators.light_dues import LightDuesCalculator
from app.core.calculators.vts_dues import VTSDuesCalculator
from app.core.rules.schemas import ExtractedRule, RateTable, Citation

# ─── Mock rule schemas (simulating LLM extraction output) ────────────────────

def make_light_dues_rule() -> ExtractedRule:
    """Mock extracted Light Dues rule as LLM would produce it."""
    return ExtractedRule(
        due_name="Light Dues",
        basis="gross_tonnage",
        billing_unit="per_100_tons",
        rate_tables=[
            RateTable(
                port=None,           # applies to all ports
                min_tonnage=None,
                max_tonnage=None,
                base_fee=None,
                incremental_rate=117.08,  # per 100 GT
                incremental_unit=100,
                minimum_fee=None,
            )
        ],
        vat_applicable=True,
        confidence=0.92,
        source_citations=[
            Citation(page=9, section="1.1.1", quote="Per 100 tons or part thereof…117.08", confidence=0.92)
        ],
    )


def make_vts_rule_durban() -> ExtractedRule:
    """Mock extracted VTS rule for Durban."""
    return ExtractedRule(
        due_name="VTS Dues",
        basis="gross_tonnage",
        billing_unit="per_gt",
        rate_tables=[
            RateTable(port="Durban", min_tonnage=None, max_tonnage=None,
                      base_fee=None, incremental_rate=0.65, incremental_unit=1, minimum_fee=235.52),
            RateTable(port="Saldanha Bay", min_tonnage=None, max_tonnage=None,
                      base_fee=None, incremental_rate=0.65, incremental_unit=1, minimum_fee=235.52),
            RateTable(port=None, min_tonnage=None, max_tonnage=None,
                      base_fee=None, incremental_rate=0.54, incremental_unit=1, minimum_fee=235.52),
        ],
        vat_applicable=True,
        confidence=0.95,
        source_citations=[
            Citation(page=11, section="2.1.1", quote="Durban and Saldanha Bay…0.65", confidence=0.95)
        ],
    )


VESSEL_PROFILE = {
    "vessel_metadata": {"name": "SUDESTADA"},
    "technical_specs": {
        "gross_tonnage": 51300,
        "loa_meters": 229.2,
        "dwt": 93274,
    },
    "operational_data": {
        "arrival_time": "2024-11-15T10:12:00",
        "departure_time": "2024-11-22T13:00:00",
        "days_alongside": 3.39,
        "activity": "Exporting Iron Ore",
        "num_operations": 2,
    },
}

VAT_RATE = 0.15

# ─── Light Dues Tests ─────────────────────────────────────────────────────────

class TestLightDues:
    def setup_method(self):
        self.calc = LightDuesCalculator(vat_rate=VAT_RATE)
        self.rule = make_light_dues_rule()

    def test_light_dues_amount_excl_vat(self):
        """Test Light Dues calculation without VAT."""
        item = self.calc.compute(self.rule, VESSEL_PROFILE, "Durban", include_vat=False)
        assert item.amount is not None
        # 51300 GT / 100 = 513 units × 117.08 = 60,062.04 (no VAT)
        assert abs(item.amount - 60_062.04) < 1.0, f"Expected ~60062.04, got {item.amount}"

    def test_light_dues_amount_incl_vat(self):
        """Test Light Dues with 15% VAT applied."""
        item = self.calc.compute(self.rule, VESSEL_PROFILE, "Durban", include_vat=True)
        expected_excl_vat = 60_062.04
        expected_incl_vat = expected_excl_vat * 1.15
        assert item.amount is not None
        assert abs(item.amount - expected_incl_vat) < 2.0, (
            f"Expected ~{expected_incl_vat:.2f}, got {item.amount}"
        )

    def test_light_dues_ceil_rounding(self):
        """Units must use ceiling division (part thereof rule)."""
        # 51300 / 100 = 513.0 exactly → 513 units
        item = self.calc.compute(self.rule, VESSEL_PROFILE, "Durban", include_vat=False)
        assert "513" in " ".join(item.formula_steps)

    def test_light_dues_formula_steps_present(self):
        item = self.calc.compute(self.rule, VESSEL_PROFILE, "Durban", include_vat=True)
        assert len(item.formula_steps) >= 3
        steps_text = " ".join(item.formula_steps).lower()
        assert "vat" in steps_text

    def test_light_dues_citations(self):
        item = self.calc.compute(self.rule, VESSEL_PROFILE, "Durban", include_vat=True)
        assert len(item.citations) >= 1
        assert item.citations[0].page == 9

    def test_light_dues_low_confidence_warning(self):
        """Low-confidence rule should generate a warning."""
        low_conf_rule = make_light_dues_rule()
        low_conf_rule.confidence = 0.3
        item = self.calc.compute(low_conf_rule, VESSEL_PROFILE, "Durban", include_vat=False)
        assert any("low confidence" in w.lower() for w in item.warnings)

    def test_light_dues_missing_rate_returns_null(self):
        """If rate_table has no rate, amount should be None."""
        empty_rule = ExtractedRule(
            due_name="Light Dues",
            basis="gross_tonnage",
            billing_unit="per_100_tons",
            rate_tables=[RateTable(port=None)],
            confidence=0.8,
        )
        item = self.calc.compute(empty_rule, VESSEL_PROFILE, "Durban", include_vat=False)
        assert item.amount is None
        assert len(item.warnings) > 0


# ─── VTS Dues Tests ───────────────────────────────────────────────────────────

class TestVTSDues:
    def setup_method(self):
        self.calc = VTSDuesCalculator(vat_rate=VAT_RATE)
        self.rule = make_vts_rule_durban()

    def test_vts_durban_rate_selected(self):
        """Durban should use R0.65/GT rate."""
        item = self.calc.compute(self.rule, VESSEL_PROFILE, "Durban", include_vat=False)
        assert item.amount is not None
        # 51300 × 0.65 = 33345
        assert abs(item.amount - 33_345.0) < 1.0, f"Expected 33345.00, got {item.amount}"

    def test_vts_other_port_rate(self):
        """Non-Durban port should use R0.54/GT rate."""
        item = self.calc.compute(self.rule, VESSEL_PROFILE, "Cape Town", include_vat=False)
        assert item.amount is not None
        # 51300 × 0.54 = 27702
        assert abs(item.amount - 27_702.0) < 1.0, f"Expected 27702.00, got {item.amount}"

    def test_vts_minimum_fee_applied(self):
        """Very small vessel should get minimum fee."""
        tiny_profile = {
            "technical_specs": {"gross_tonnage": 100, "loa_meters": 10, "dwt": 200},
            "operational_data": {"num_operations": 1},
        }
        item = self.calc.compute(self.rule, tiny_profile, "Durban", include_vat=False)
        assert item.amount is not None
        assert item.amount >= 235.52

    def test_vts_incl_vat(self):
        """VTS with VAT should be 15% more than excl-VAT."""
        item_ex = self.calc.compute(self.rule, VESSEL_PROFILE, "Durban", include_vat=False)
        item_in = self.calc.compute(self.rule, VESSEL_PROFILE, "Durban", include_vat=True)
        assert item_ex.amount is not None and item_in.amount is not None
        ratio = item_in.amount / item_ex.amount
        assert abs(ratio - 1.15) < 0.001, f"VAT ratio should be 1.15, got {ratio}"

    def test_vts_formula_steps(self):
        item = self.calc.compute(self.rule, VESSEL_PROFILE, "Durban", include_vat=False)
        assert len(item.formula_steps) >= 2
        steps = " ".join(item.formula_steps)
        assert "0.65" in steps or "GT" in steps

    def test_vts_no_rate_table_returns_null(self):
        empty_rule = ExtractedRule(
            due_name="VTS Dues",
            basis="gross_tonnage",
            billing_unit="per_gt",
            rate_tables=[],
            confidence=0.5,
        )
        item = self.calc.compute(empty_rule, VESSEL_PROFILE, "Durban", include_vat=False)
        assert item.amount is None

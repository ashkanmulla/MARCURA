"""
Shared pytest fixtures and configuration.
"""
import pytest
from typing import List
from app.core.ingestion.chunker import Chunk
from app.core.rules.schemas import ExtractedRule, RateTable, Citation


@pytest.fixture
def sudestada_vessel():
    return {
        "vessel_metadata": {"name": "SUDESTADA", "built_year": 2010, "flag": "MLT - Malta"},
        "technical_specs": {
            "type": "Bulk Carrier", "dwt": 93274,
            "gross_tonnage": 51300, "net_tonnage": 31192,
            "loa_meters": 229.2, "beam_meters": 38.0,
        },
        "operational_data": {
            "cargo_quantity_mt": 40000,
            "days_alongside": 3.39,
            "arrival_time": "2024-11-15T10:12:00",
            "departure_time": "2024-11-22T13:00:00",
            "activity": "Exporting Iron Ore",
            "num_operations": 2,
            "num_holds": 7,
        },
    }


@pytest.fixture
def light_dues_rule():
    return ExtractedRule(
        due_name="Light Dues", basis="gross_tonnage", billing_unit="per_100_tons",
        rate_tables=[RateTable(incremental_rate=117.08, incremental_unit=100)],
        vat_applicable=True, confidence=0.95,
        source_citations=[Citation(page=9, section="1.1.1", quote="Per 100 tons…117.08", confidence=0.95)],
    )


@pytest.fixture
def vts_rule():
    return ExtractedRule(
        due_name="VTS Dues", basis="gross_tonnage", billing_unit="per_gt",
        rate_tables=[
            RateTable(port="Durban", incremental_rate=0.65, incremental_unit=1, minimum_fee=235.52),
            RateTable(port=None, incremental_rate=0.54, incremental_unit=1, minimum_fee=235.52),
        ],
        vat_applicable=True, confidence=0.95,
        source_citations=[Citation(page=11, section="2.1.1", quote="Durban…0.65", confidence=0.95)],
    )


@pytest.fixture
def ground_truth():
    return {
        "Light Dues":           60_062.04,
        "Port Dues":           199_549.22,
        "Towage Dues":         147_074.38,
        "VTS Dues":             33_315.75,
        "Pilotage Dues":        47_189.94,
        "Running Lines Dues":   19_639.50,
    }


@pytest.fixture
def sample_chunks() -> List[Chunk]:
    return [
        Chunk(chunk_id=f"c{i}", text=f"Tariff section {i} content rate {i*10}.00",
              page_numbers=[i+1], section=f"1.{i}", subsection=f"1.{i}.1",
              title=f"Section {i}", chunk_type="text", metadata={"doc_id": "testdoc"})
        for i in range(10)
    ]

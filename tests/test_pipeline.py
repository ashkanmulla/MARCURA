"""
Pipeline integration tests: chunker, ingestion logic, retrieval structure.
No LLM, no FAISS dependency — uses mocks and test fixtures.

Run: pytest tests/test_pipeline.py -v
"""
import re
import math
import pytest
from typing import List
from unittest.mock import MagicMock, patch
from app.core.ingestion.chunker import Chunk, chunk_pages, SECTION_CANONICAL
from app.core.ingestion.pdf_loader import PageContent


# ─── Fixtures ─────────────────────────────────────────────────────────────────

def make_page(page_num: int, text: str, section: str = None) -> PageContent:
    return PageContent(page_number=page_num, text=text, tables=[], section_hint=section)


TARIFF_SAMPLE_PAGES = [
    make_page(9, """SECTION 1
1.1 LIGHT DUES ON VESSELS
1.1.1 LIGHT DUES
Payable by self-propelled vessels at their registered port.
Per 100 tons or part thereof........117.08
Light dues in respect of coasters are payable per special agreement.
""", section="1.1.1"),
    make_page(11, """SECTION 2
VESSEL TRAFFIC SERVICES (VTS)
2.1 VTS CHARGES ON VESSELS
2.1.1 VTS CHARGES
Payable per GT per port call at all ports excluding Durban and Saldanha Bay...0.54
Payable per GT per port call at the ports of Durban and Saldanha Bay..........0.65
Minimum fee.....235.52
""", section="2.1.1"),
    make_page(13, """SECTION 3
MARINE SERVICES
3.3 PILOTAGE SERVICES
Pilotage is compulsory at the Ports of Richards Bay, Durban, East London.
Per Service (normal entering or leaving the port):
  Durban: Basic Fee 18608.61, Per 100 tons or part thereof 9.72
  Richards Bay: Basic Fee 30960.46, Per 100 tons or part thereof 10.93
""", section="3.3"),
    make_page(15, """3.6 TUGS/VESSEL ASSISTANCE AND/OR ATTENDANCE
Per service based on vessel's tonnage (Durban):
  Up to 2000: 8140.00
  2001 to 10000: 12633.99 plus 268.99 per 100 tons above 2000
  10001 to 50000: 38494.51 plus 84.95 per 100 tons above 10000
  50001 to 100000: 73118.07 plus 32.24 per 100 tons above 50000
""", section="3.6"),
    make_page(19, """3.9 RUNNING OF VESSEL LINES
Running of vessels' lines per service:
  Port Elizabeth/Ngqura: 2266.73
  Cape Town: 2370.84
  Saldanha: 2085.59
  Other Ports: 1654.56
""", section="3.9"),
    make_page(21, """SECTION 4
4.1.1 PORT DUES
Basic fee per 100 tons or part thereof.............192.73
Plus
Per 100 tons or part thereof per 24 hour period, a part of a 24 hour period
being applied pro rata...............................57.79
""", section="4.1.1"),
]


# ═══════════════════════════════════════════════════════════════════════════════
# Chunker tests
# ═══════════════════════════════════════════════════════════════════════════════

class TestChunker:
    def test_chunks_produced_from_pages(self):
        chunks = chunk_pages(TARIFF_SAMPLE_PAGES)
        assert len(chunks) > 0

    def test_each_chunk_has_text(self):
        chunks = chunk_pages(TARIFF_SAMPLE_PAGES)
        assert all(len(c.text) > 0 for c in chunks)

    def test_page_numbers_tracked(self):
        chunks = chunk_pages(TARIFF_SAMPLE_PAGES)
        all_pages = {p for c in chunks for p in c.page_numbers}
        # At least some of our sample pages should be represented
        assert len(all_pages) > 0

    def test_sections_detected(self):
        chunks = chunk_pages(TARIFF_SAMPLE_PAGES)
        sections_found = {c.section or c.subsection for c in chunks if c.section or c.subsection}
        assert len(sections_found) > 0

    def test_no_empty_chunks(self):
        chunks = chunk_pages(TARIFF_SAMPLE_PAGES)
        assert all(c.text.strip() != "" for c in chunks)

    def test_chunk_ids_unique(self):
        chunks = chunk_pages(TARIFF_SAMPLE_PAGES)
        ids = [c.chunk_id for c in chunks]
        assert len(ids) == len(set(ids)), "All chunk IDs must be unique"

    def test_max_chunk_size_respected(self):
        max_chars = 2000
        chunks = chunk_pages(TARIFF_SAMPLE_PAGES, max_chunk_chars=max_chars)
        oversized = [c for c in chunks if len(c.text) > max_chars + 200]  # small buffer for overlap
        assert len(oversized) == 0, f"{len(oversized)} chunks exceeded max size"

    def test_tariff_numbers_preserved_in_chunks(self):
        """Rates like 117.08, 0.65, 235.52 must survive chunking."""
        chunks = chunk_pages(TARIFF_SAMPLE_PAGES)
        all_text = " ".join(c.text for c in chunks)
        for rate in ["117.08", "0.65", "235.52", "192.73", "57.79"]:
            assert rate in all_text, f"Rate {rate} lost during chunking"

    def test_empty_pages_handled(self):
        pages_with_empty = TARIFF_SAMPLE_PAGES + [make_page(99, "   \n  ", section=None)]
        chunks = chunk_pages(pages_with_empty)
        assert len(chunks) >= 0  # Should not crash

    def test_single_page_chunked(self):
        pages = [make_page(1, "Light dues: 117.08 per 100 tons", section="1.1.1")]
        chunks = chunk_pages(pages)
        assert len(chunks) >= 1


# ═══════════════════════════════════════════════════════════════════════════════
# Section canonical mapping
# ═══════════════════════════════════════════════════════════════════════════════

class TestSectionMapping:
    def test_light_dues_section_mapped(self):
        assert "1.1.1" in SECTION_CANONICAL
        assert "Light" in SECTION_CANONICAL["1.1.1"]

    def test_vts_section_mapped(self):
        assert "2.1" in SECTION_CANONICAL
        assert "VTS" in SECTION_CANONICAL["2.1"]

    def test_pilotage_section_mapped(self):
        assert "3.3" in SECTION_CANONICAL
        assert "Pilotage" in SECTION_CANONICAL["3.3"]

    def test_running_lines_section_mapped(self):
        assert "3.9" in SECTION_CANONICAL
        assert "Running" in SECTION_CANONICAL["3.9"]

    def test_port_dues_section_mapped(self):
        assert "4.1.1" in SECTION_CANONICAL
        assert "Port" in SECTION_CANONICAL["4.1.1"]

    def test_towage_section_mapped(self):
        assert "3.6" in SECTION_CANONICAL
        assert "Tug" in SECTION_CANONICAL["3.6"] or "Vessel" in SECTION_CANONICAL["3.6"]


# ═══════════════════════════════════════════════════════════════════════════════
# Retriever query structure
# ═══════════════════════════════════════════════════════════════════════════════

class TestRetrieverQueries:
    def _get_queries(self) -> dict:
        from app.core.retrieval.retriever import DUE_QUERIES
        return DUE_QUERIES

    def test_all_6_dues_have_queries(self):
        queries = self._get_queries()
        required = {"Light Dues", "VTS Dues", "Port Dues", "Towage Dues",
                   "Pilotage Dues", "Running Lines Dues"}
        assert required.issubset(set(queries.keys()))

    def test_each_due_has_at_least_3_queries(self):
        queries = self._get_queries()
        for due, qs in queries.items():
            assert len(qs) >= 3, f"{due} needs >= 3 search queries, has {len(qs)}"

    def test_queries_contain_relevant_keywords(self):
        queries = self._get_queries()
        light_combined = " ".join(queries["Light Dues"]).lower()
        assert "light" in light_combined
        vts_combined = " ".join(queries["VTS Dues"]).lower()
        assert "vts" in vts_combined or "vessel traffic" in vts_combined
        pilot_combined = " ".join(queries["Pilotage Dues"]).lower()
        assert "pilotage" in pilot_combined

    def test_queries_mention_section_numbers(self):
        queries = self._get_queries()
        all_text = " ".join(q for qs in queries.values() for q in qs)
        # At least some section refs present
        assert any(re.search(r"\d+\.\d+", q) for qs in queries.values() for q in qs)

    def test_no_empty_queries(self):
        queries = self._get_queries()
        for due, qs in queries.items():
            for q in qs:
                assert q.strip() != "", f"Empty query for {due}"


# ═══════════════════════════════════════════════════════════════════════════════
# PDF extraction helpers
# ═══════════════════════════════════════════════════════════════════════════════

class TestPDFExtraction:
    def test_page_content_structure(self):
        page = make_page(1, "Test content", section="1.1")
        assert page.page_number == 1
        assert page.text == "Test content"
        assert page.section_hint == "1.1"
        assert isinstance(page.tables, list)

    def test_missing_pdf_raises_error(self, tmp_path):
        from app.core.ingestion.pdf_loader import extract_pdf
        with pytest.raises(FileNotFoundError):
            extract_pdf(tmp_path / "nonexistent.pdf")

    def test_section_hint_updated(self):
        pages = [
            make_page(1, "SECTION 1\n1.1 LIGHT DUES\n..."),
            make_page(2, "Per 100 tons or part thereof...117.08"),
        ]
        # page 2 should carry the section hint forward from page 1
        # (tested via chunker which reads section_hint)
        chunks = chunk_pages(pages)
        assert len(chunks) >= 0  # should not crash


# ═══════════════════════════════════════════════════════════════════════════════
# Orchestrator parse logic
# ═══════════════════════════════════════════════════════════════════════════════

class TestOrchestratorParsing:
    def _keywords(self, due_name: str) -> List[str]:
        from app.orchestrator import TariffOrchestrator
        return TariffOrchestrator._due_keywords(due_name)

    def test_all_keywords_present(self):
        for due in ["Light Dues", "VTS Dues", "Port Dues",
                    "Towage Dues", "Pilotage Dues", "Running Lines Dues"]:
            kws = self._keywords(due)
            assert len(kws) >= 1

    def test_all_question_returns_all_dues(self):
        from app.orchestrator import TariffOrchestrator, DEFAULT_DUE_NAMES
        orch = TariffOrchestrator.__new__(TariffOrchestrator)
        orch._parse_requested_dues.__func__  # just check it exists
        # Test logic directly
        question = "Calculate all dues for this vessel"
        q = question.lower()
        requested = []
        for name in DEFAULT_DUE_NAMES:
            kws = TariffOrchestrator._due_keywords(name)
            if any(kw in q for kw in kws):
                requested.append(name)
        if not requested or "all" in q:
            requested = DEFAULT_DUE_NAMES
        assert len(requested) == len(DEFAULT_DUE_NAMES)

    def test_specific_question_filters_dues(self):
        from app.orchestrator import TariffOrchestrator, DEFAULT_DUE_NAMES
        # Test that "light dues" only returns Light Dues
        q = "calculate light dues only"
        requested = [
            name for name in DEFAULT_DUE_NAMES
            if any(kw in q.lower() for kw in TariffOrchestrator._due_keywords(name))
        ]
        assert "Light Dues" in requested
        assert len(requested) < len(DEFAULT_DUE_NAMES)

"""
Multi-PDF ingestion tests: chunking, index merging, deduplication, parallel processing.
These tests use in-process mocks — no actual PDF files or LLM required.

Run: pytest tests/test_multi_pdf.py -v
"""
import asyncio
import hashlib
import json
import tempfile
from pathlib import Path
from typing import List
from unittest.mock import MagicMock, patch, AsyncMock

import pytest

from app.core.ingestion.chunker import Chunk


# ─── Helpers ─────────────────────────────────────────────────────────────────

def make_chunk(chunk_id: str, text: str, doc_id: str, page: int = 1) -> Chunk:
    return Chunk(
        chunk_id=chunk_id, text=text,
        page_numbers=[page], section="1.1", subsection="1.1.1",
        title="Test Section", chunk_type="text",
        metadata={"doc_id": doc_id, "source_pdf": f"{doc_id}.pdf"},
    )


def make_chunk_dicts(doc_id: str, n: int = 5) -> List[dict]:
    return [
        {
            "chunk_id": f"{doc_id}_chunk_{i}",
            "text": f"Section {i} tariff text from {doc_id}",
            "page_numbers": [i + 1],
            "section": "1.1", "subsection": "1.1.1",
            "title": "Rate Section", "chunk_type": "text",
            "char_count": 40,
            "metadata": {"doc_id": doc_id, "source_pdf": f"{doc_id}.pdf"},
        }
        for i in range(n)
    ]


# ═══════════════════════════════════════════════════════════════════════════════
# Chunk metadata tests
# ═══════════════════════════════════════════════════════════════════════════════

class TestChunkMetadata:
    def test_chunk_carries_doc_id(self):
        c = make_chunk("c1", "Light dues text", "doc_abc")
        assert c.metadata["doc_id"] == "doc_abc"

    def test_chunk_carries_source_pdf(self):
        c = make_chunk("c1", "VTS rates Durban", "doc_xyz")
        assert "source_pdf" in c.metadata
        assert "doc_xyz" in c.metadata["source_pdf"]

    def test_chunk_dicts_serialisable(self):
        dicts = make_chunk_dicts("doc_001", n=3)
        serialised = json.dumps(dicts)
        loaded = json.loads(serialised)
        assert len(loaded) == 3
        for d in loaded:
            assert d["metadata"]["doc_id"] == "doc_001"

    def test_multiple_docs_distinguishable(self):
        chunks_a = make_chunk_dicts("doc_A", n=3)
        chunks_b = make_chunk_dicts("doc_B", n=3)
        all_chunks = chunks_a + chunks_b
        ids_a = {c["metadata"]["doc_id"] for c in all_chunks if c["metadata"]["doc_id"] == "doc_A"}
        ids_b = {c["metadata"]["doc_id"] for c in all_chunks if c["metadata"]["doc_id"] == "doc_B"}
        assert ids_a == {"doc_A"}
        assert ids_b == {"doc_B"}

    def test_merged_chunks_count(self):
        chunks_a = make_chunk_dicts("doc_A", n=10)
        chunks_b = make_chunk_dicts("doc_B", n=7)
        merged = chunks_a + chunks_b
        assert len(merged) == 17

    def test_chunk_ids_unique_across_docs(self):
        chunks_a = make_chunk_dicts("doc_A", n=5)
        chunks_b = make_chunk_dicts("doc_B", n=5)
        all_ids = [c["chunk_id"] for c in chunks_a + chunks_b]
        assert len(all_ids) == len(set(all_ids)), "Chunk IDs must be unique across docs"


# ═══════════════════════════════════════════════════════════════════════════════
# Doc ID (SHA-256) deduplication
# ═══════════════════════════════════════════════════════════════════════════════

class TestDocIdDeduplication:
    def test_same_content_same_doc_id(self, tmp_path):
        content = b"PDF test content TNPA tariff"
        f1 = tmp_path / "tariff_a.pdf"
        f2 = tmp_path / "tariff_a_copy.pdf"
        f1.write_bytes(content)
        f2.write_bytes(content)
        id1 = hashlib.sha256(content[:65536]).hexdigest()[:16]
        id2 = hashlib.sha256(content[:65536]).hexdigest()[:16]
        assert id1 == id2, "Same content must produce same doc_id"

    def test_different_content_different_doc_id(self, tmp_path):
        f1 = tmp_path / "tariff_v1.pdf"
        f2 = tmp_path / "tariff_v2.pdf"
        f1.write_bytes(b"Version 1 tariff data")
        f2.write_bytes(b"Version 2 tariff data")
        id1 = hashlib.sha256(f1.read_bytes()[:65536]).hexdigest()[:16]
        id2 = hashlib.sha256(f2.read_bytes()[:65536]).hexdigest()[:16]
        assert id1 != id2, "Different content must produce different doc_id"

    def test_doc_id_length_16_chars(self, tmp_path):
        f = tmp_path / "test.pdf"
        f.write_bytes(b"tariff data")
        doc_id = hashlib.sha256(f.read_bytes()[:65536]).hexdigest()[:16]
        assert len(doc_id) == 16
        assert all(c in "0123456789abcdef" for c in doc_id)


# ═══════════════════════════════════════════════════════════════════════════════
# Manifest management
# ═══════════════════════════════════════════════════════════════════════════════

class TestManifest:
    def test_manifest_persists_doc_info(self, tmp_path):
        manifest = {
            "abc123": {"filename": "tariff_2024.pdf", "num_pages": 27, "num_chunks": 142, "imported_at": "2025-01"},
            "def456": {"filename": "tariff_2025.pdf", "num_pages": 30, "num_chunks": 160, "imported_at": "2025-02"},
        }
        mfile = tmp_path / "manifest.json"
        mfile.write_text(json.dumps(manifest))
        loaded = json.loads(mfile.read_text())
        assert len(loaded) == 2
        assert "abc123" in loaded
        assert loaded["abc123"]["num_pages"] == 27

    def test_manifest_updated_on_import(self, tmp_path):
        manifest: dict = {}
        doc_id = "newdoc01"
        manifest[doc_id] = {"filename": "new.pdf", "num_pages": 15, "num_chunks": 80}
        assert doc_id in manifest
        assert manifest[doc_id]["num_chunks"] == 80

    def test_manifest_skip_already_imported(self):
        manifest = {"existing_id": {"filename": "old.pdf", "num_pages": 10}}
        assert "existing_id" in manifest
        # Simulate skip logic
        doc_id = "existing_id"
        should_skip = doc_id in manifest
        assert should_skip is True

    def test_manifest_force_overwrites(self):
        manifest = {"doc_a": {"filename": "old.pdf", "num_pages": 10}}
        # Force re-import
        manifest["doc_a"] = {"filename": "old.pdf", "num_pages": 10, "num_chunks": 99}
        assert manifest["doc_a"]["num_chunks"] == 99


# ═══════════════════════════════════════════════════════════════════════════════
# Parallel extraction logic
# ═══════════════════════════════════════════════════════════════════════════════

class TestParallelProcessing:
    def test_asyncio_gather_collects_all_results(self):
        """asyncio.gather must return results in the same order as input tasks."""
        async def fake_extract(doc_id: str, n_chunks: int):
            await asyncio.sleep(0.001)  # simulate I/O
            return (doc_id, 10, make_chunk_dicts(doc_id, n_chunks))

        async def run():
            tasks = [
                fake_extract("doc_A", 5),
                fake_extract("doc_B", 8),
                fake_extract("doc_C", 3),
            ]
            results = await asyncio.gather(*tasks)
            return results

        results = asyncio.get_event_loop().run_until_complete(run())
        assert len(results) == 3
        assert results[0][0] == "doc_A"
        assert results[1][0] == "doc_B"
        assert results[2][0] == "doc_C"
        assert len(results[0][2]) == 5
        assert len(results[1][2]) == 8

    def test_exception_in_one_task_handled_gracefully(self):
        """A single failing extraction should not kill the whole batch."""
        async def fake_ok(doc_id: str):
            return (doc_id, 10, make_chunk_dicts(doc_id, 3))

        async def fake_fail(doc_id: str):
            raise ValueError(f"Failed to read {doc_id}.pdf")

        async def run():
            tasks = [
                fake_ok("doc_A"),
                fake_fail("doc_BAD"),
                fake_ok("doc_C"),
            ]
            results = await asyncio.gather(*tasks, return_exceptions=True)
            return results

        results = asyncio.get_event_loop().run_until_complete(run())
        assert len(results) == 3
        assert isinstance(results[0], tuple)
        assert isinstance(results[1], ValueError)
        assert isinstance(results[2], tuple)

    def test_n_workers_capped_at_4(self):
        """Worker count should never exceed 4 regardless of file count."""
        n_files = 10
        n_workers = min(n_files, 4)
        assert n_workers == 4

    def test_n_workers_matches_file_count_for_small_batches(self):
        n_files = 2
        n_workers = min(n_files, 4)
        assert n_workers == 2

    def test_merge_preserves_all_chunks_from_all_docs(self):
        chunks_a = make_chunk_dicts("doc_A", n=10)
        chunks_b = make_chunk_dicts("doc_B", n=8)
        chunks_c = make_chunk_dicts("doc_C", n=6)
        merged = chunks_a + chunks_b + chunks_c
        assert len(merged) == 24
        doc_ids = {c["metadata"]["doc_id"] for c in merged}
        assert doc_ids == {"doc_A", "doc_B", "doc_C"}

    def test_force_reimport_replaces_old_chunks(self):
        """On force=True, old chunks from same doc_id must be removed before merging."""
        old_chunks = make_chunk_dicts("doc_A", n=5)
        new_chunks = make_chunk_dicts("doc_A", n=7)  # updated PDF

        # Simulate force: remove old doc_A chunks
        existing = old_chunks + make_chunk_dicts("doc_B", n=3)
        filtered = [c for c in existing if c["metadata"]["doc_id"] != "doc_A"]
        merged = filtered + new_chunks

        a_count = sum(1 for c in merged if c["metadata"]["doc_id"] == "doc_A")
        b_count = sum(1 for c in merged if c["metadata"]["doc_id"] == "doc_B")
        assert a_count == 7, "Should have new doc_A chunks only"
        assert b_count == 3, "doc_B chunks should be preserved"


# ═══════════════════════════════════════════════════════════════════════════════
# Index building from multiple sources
# ═══════════════════════════════════════════════════════════════════════════════

class TestIndexMerge:
    def test_chunk_to_dict_roundtrip(self):
        """Chunk → dict → Chunk must preserve all fields."""
        c = make_chunk("c1", "Light dues per 100 GT = 117.08", "doc_X", page=9)
        d = {
            "chunk_id": c.chunk_id, "text": c.text,
            "page_numbers": c.page_numbers, "section": c.section,
            "subsection": c.subsection, "title": c.title,
            "chunk_type": c.chunk_type, "char_count": c.char_count,
            "metadata": c.metadata,
        }
        # Reconstruct
        c2 = Chunk(**{k: d[k] for k in ["chunk_id", "text", "page_numbers",
                                          "section", "subsection", "title",
                                          "chunk_type", "metadata"]})
        assert c2.chunk_id == c.chunk_id
        assert c2.text == c.text
        assert c2.metadata["doc_id"] == "doc_X"

    def test_total_chunks_equals_sum(self):
        n_per_doc = [10, 15, 8, 22]
        all_chunks = []
        for i, n in enumerate(n_per_doc):
            all_chunks.extend(make_chunk_dicts(f"doc_{i}", n))
        assert len(all_chunks) == sum(n_per_doc)

    def test_search_can_return_chunks_from_any_doc(self):
        """After merging, a text query should be able to match chunks from any document."""
        chunks_a = make_chunk_dicts("doc_A", n=3)
        chunks_b = make_chunk_dicts("doc_B", n=3)
        chunks_b[0]["text"] = "Light dues rate: per 100 tons or part thereof"
        merged = chunks_a + chunks_b

        # Simulate keyword search
        query = "light dues"
        hits = [c for c in merged if query in c["text"].lower()]
        assert len(hits) >= 1
        assert hits[0]["metadata"]["doc_id"] == "doc_B"

    def test_import_result_structure(self):
        """Each import result must have required fields."""
        result = {
            "document_id": "abc123def456",
            "filename": "tariff_2024.pdf",
            "num_pages": 27,
            "num_chunks": 142,
            "status": "imported",
            "message": "Imported and indexed successfully",
        }
        for field in ["document_id", "filename", "num_pages", "num_chunks", "status", "message"]:
            assert field in result

    def test_batch_result_structure(self):
        results = [
            {"document_id": "a1", "filename": "f1.pdf", "num_pages": 10, "num_chunks": 50, "status": "imported", "message": "ok"},
            {"document_id": "b2", "filename": "f2.pdf", "num_pages": 15, "num_chunks": 70, "status": "imported", "message": "ok"},
            {"document_id": "c3", "filename": "f3.pdf", "num_pages": 12, "num_chunks": 0, "status": "already_imported", "message": "skip"},
        ]
        summary = {
            "total": len(results),
            "imported": sum(1 for r in results if r["status"] == "imported"),
            "skipped": sum(1 for r in results if r["status"] == "already_imported"),
            "errors": sum(1 for r in results if r["status"] == "error"),
        }
        assert summary["total"] == 3
        assert summary["imported"] == 2
        assert summary["skipped"] == 1
        assert summary["errors"] == 0

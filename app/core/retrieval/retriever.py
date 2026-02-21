"""
Retriever: queries the FAISS index for relevant chunks per due type.
Uses multiple search queries per due to ensure comprehensive evidence coverage.
"""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from loguru import logger

from app.core.ingestion.chunker import Chunk
from app.core.ingestion.index import FaissIndex


# Query templates for each due type — designed to cover both rate tables and conditions
DUE_QUERIES: Dict[str, List[str]] = {
    "Light Dues": [
        "light dues per 100 tons gross tonnage vessels",
        "1.1.1 light dues payable rate per ton",
        "light dues exemptions coasters",
        "light dues self-propelled vessels per metre length",
    ],
    "VTS Dues": [
        "VTS vessel traffic services charges per GT port call",
        "2.1 VTS charges gross tonnage Durban Saldanha",
        "VTS minimum fee exemptions",
        "vessel traffic services tariff rate",
    ],
    "Port Dues": [
        "port dues basic fee per 100 tons 24 hour period",
        "4.1.1 port dues incremental fee",
        "port dues reduction 35 percent coasters passenger vessels",
        "port dues exemptions 60 percent bunkers",
        "berth dues 4.1.2 repair quay",
    ],
    "Towage Dues": [
        "tugs vessel assistance attendance per service gross tonnage",
        "3.6 tug assistance Durban port fees",
        "craft assistance allocation vessel tonnage",
        "tug surcharge outside working hours",
        "tug number of movements operations",
    ],
    "Pilotage Dues": [
        "pilotage services basic fee per 100 tons Richards Bay Durban",
        "3.3 pilotage compulsory ports rates",
        "pilotage surcharge 50 percent outside working hours",
        "pilotage entering leaving port fee",
    ],
    "Running Lines Dues": [
        "running of vessel lines per service",
        "3.9 running lines mooring ropes launch service",
        "running lines fee outside working hours",
        "vessel lines mooring bollard port",
    ],
}


class TariffRetriever:
    """
    Retrieves relevant chunks from the FAISS index for a given due type.
    Returns evidence with scores for citation tracking.
    """

    def __init__(self, faiss_index: FaissIndex):
        self.faiss_index = faiss_index

    def retrieve_for_due(
        self, due_name: str, port: str = "", k_per_query: int = 5
    ) -> List[Tuple[Chunk, float, str]]:
        """
        Retrieve evidence chunks for a specific due type.

        Args:
            due_name: e.g. "Light Dues"
            port: specific port to bias search (e.g. "Durban")
            k_per_query: top-k per search query

        Returns:
            Deduplicated list of (Chunk, score, query_used) sorted by score desc.
        """
        queries = list(DUE_QUERIES.get(due_name, [due_name]))

        # Add port-specific queries if port given
        if port:
            queries.append(f"{due_name} {port} port tariff")

        seen_ids: set = set()
        results: List[Tuple[Chunk, float, str]] = []

        for query in queries:
            hits = self.faiss_index.search(query, k=k_per_query)
            for chunk, score in hits:
                if chunk.chunk_id not in seen_ids:
                    seen_ids.add(chunk.chunk_id)
                    results.append((chunk, score, query))

        # Sort by score descending
        results.sort(key=lambda x: x[1], reverse=True)

        # Take top-15 unique chunks
        results = results[:15]

        logger.debug(
            f"Retrieved {len(results)} chunks for '{due_name}' @ '{port}'"
        )
        return results

    def retrieve_general(self, query: str, k: int = 10) -> List[Tuple[Chunk, float]]:
        """Free-form retrieval for arbitrary queries."""
        return self.faiss_index.search(query, k=k)

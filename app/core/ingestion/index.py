"""
Vector index using FAISS + sentence-transformers for semantic retrieval.
Stores chunk text and metadata; supports save/load for idempotent imports.
"""
from __future__ import annotations

import json
import pickle
from pathlib import Path
from typing import List, Optional, Tuple

import faiss
import numpy as np
from loguru import logger
from sentence_transformers import SentenceTransformer

from app.core.ingestion.chunker import Chunk


class FaissIndex:
    """
    FAISS-backed vector index for tariff chunks.

    Attributes:
        index       : raw FAISS IndexFlatIP (inner-product / cosine similarity)
        chunks      : list of Chunk objects in insertion order
        model       : sentence-transformers encoder
    """

    def __init__(self, embedding_model: str = "all-MiniLM-L6-v2"):
        self.embedding_model_name = embedding_model
        self._model: Optional[SentenceTransformer] = None
        self.index: Optional[faiss.Index] = None
        self.chunks: List[Chunk] = []
        self._dim: Optional[int] = None

    # ------------------------------------------------------------------
    # Lazy-load the embedding model
    # ------------------------------------------------------------------
    @property
    def model(self) -> SentenceTransformer:
        if self._model is None:
            logger.info(f"Loading embedding model: {self.embedding_model_name}")
            self._model = SentenceTransformer(self.embedding_model_name)
        return self._model

    # ------------------------------------------------------------------
    # Building the index
    # ------------------------------------------------------------------
    def build(self, chunks: List[Chunk]) -> None:
        """Encode chunks and build FAISS index."""
        if not chunks:
            raise ValueError("Cannot build index from empty chunk list")

        logger.info(f"Encoding {len(chunks)} chunks …")
        texts = [c.text for c in chunks]
        embeddings = self.model.encode(
            texts, batch_size=64, show_progress_bar=True, normalize_embeddings=True
        )
        embeddings = np.array(embeddings, dtype="float32")

        self._dim = embeddings.shape[1]
        self.index = faiss.IndexFlatIP(self._dim)  # cosine (vectors normalised)
        self.index.add(embeddings)
        self.chunks = list(chunks)
        logger.info(f"Index built with {self.index.ntotal} vectors (dim={self._dim})")

    # ------------------------------------------------------------------
    # Retrieval
    # ------------------------------------------------------------------
    def search(self, query: str, k: int = 8) -> List[Tuple[Chunk, float]]:
        """
        Return top-k (Chunk, score) pairs for the query.
        Score is cosine similarity in [−1, 1].
        """
        if self.index is None or self.index.ntotal == 0:
            return []

        q_emb = self.model.encode(
            [query], normalize_embeddings=True
        ).astype("float32")

        scores, indices = self.index.search(q_emb, k)
        results = []
        for score, idx in zip(scores[0], indices[0]):
            if idx < 0 or idx >= len(self.chunks):
                continue
            results.append((self.chunks[idx], float(score)))
        return results

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------
    def save(self, directory: Path) -> None:
        """Save FAISS index and chunk metadata to directory."""
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)

        faiss.write_index(self.index, str(directory / "faiss.index"))

        # Serialise chunks (without embedding data)
        chunk_data = [
            {
                "chunk_id": c.chunk_id,
                "text": c.text,
                "page_numbers": c.page_numbers,
                "section": c.section,
                "subsection": c.subsection,
                "title": c.title,
                "chunk_type": c.chunk_type,
                "char_count": c.char_count,
                "metadata": c.metadata,
            }
            for c in self.chunks
        ]
        with open(directory / "chunks.json", "w", encoding="utf-8") as fh:
            json.dump(chunk_data, fh, indent=2)

        with open(directory / "meta.pkl", "wb") as fh:
            pickle.dump(
                {"embedding_model": self.embedding_model_name, "dim": self._dim}, fh
            )

        logger.info(f"Index saved to {directory}")

    @classmethod
    def load(cls, directory: Path, embedding_model: str = "all-MiniLM-L6-v2") -> "FaissIndex":
        """Load previously saved index from directory."""
        directory = Path(directory)
        idx = cls(embedding_model=embedding_model)

        with open(directory / "meta.pkl", "rb") as fh:
            meta = pickle.load(fh)
        idx._dim = meta["dim"]
        idx.embedding_model_name = meta.get("embedding_model", embedding_model)

        idx.index = faiss.read_index(str(directory / "faiss.index"))

        with open(directory / "chunks.json", "r", encoding="utf-8") as fh:
            chunk_data = json.load(fh)

        idx.chunks = [
            Chunk(
                chunk_id=d["chunk_id"],
                text=d["text"],
                page_numbers=d["page_numbers"],
                section=d.get("section"),
                subsection=d.get("subsection"),
                title=d.get("title"),
                chunk_type=d.get("chunk_type", "text"),
                char_count=d.get("char_count", len(d["text"])),
                metadata=d.get("metadata", {}),
            )
            for d in chunk_data
        ]
        logger.info(
            f"Index loaded from {directory}: {idx.index.ntotal} vectors, {len(idx.chunks)} chunks"
        )
        return idx

    @staticmethod
    def exists(directory: Path) -> bool:
        directory = Path(directory)
        return (
            (directory / "faiss.index").exists()
            and (directory / "chunks.json").exists()
            and (directory / "meta.pkl").exists()
        )

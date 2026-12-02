"""Frozen retrieval engine protocols (Phase 0).

Package B implements these protocols in `app/retrieval/`.
Packages A and C depend only on these protocols and `app/schemas.py`.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

import numpy as np

from app.schemas import (
    CitationItem,
    RetrievalConfig,
    RetrievalDebugTrace,
    ScoredChunk,
)


@runtime_checkable
class EmbedderProtocol(Protocol):
    """Dense vector embedder contract (local 384d projection or API-backed)."""

    @property
    def model_name(self) -> str:
        """Identifier stored in SQLite `chunks.embed_model`."""
        ...

    @property
    def dimension(self) -> int:
        """Output embedding dimensionality."""
        ...

    def embed_texts(self, texts: Sequence[str]) -> np.ndarray:
        """Return L2-normalized float32 embeddings of shape (len(texts), dimension)."""
        ...

    def embed_query(self, query: str) -> np.ndarray:
        """Return a 1D L2-normalized float32 query vector of shape (dimension,)."""
        ...


@runtime_checkable
class RerankerProtocol(Protocol):
    """Cross-feature or API-backed reranker contract."""

    @property
    def model_name(self) -> str:
        """Identifier recorded in `RetrievalDebugTrace.reranker_model`."""
        ...

    def rerank(
        self,
        query: str,
        candidates: Sequence[ScoredChunk],
        top_k: int,
    ) -> list[ScoredChunk]:
        """Score and re-order candidate chunks, populating rerank_score & score_breakdown."""
        ...


@runtime_checkable
class RetrieverProtocol(Protocol):
    """End-to-end Hybrid RAG retrieval pipeline contract."""

    def retrieve(
        self,
        query: str,
        config: RetrievalConfig | None = None,
    ) -> tuple[list[CitationItem], RetrievalDebugTrace]:
        """Run retrieval according to `config` and return (citations, full debug trace)."""
        ...

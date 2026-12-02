"""Frozen StorageProtocol interface for SQLite WAL persistence (Phase 0).

Package A implements this protocol in `app/storage/db.py`.
Packages B and C depend only on this protocol and `app/schemas.py`, enabling
zero-conflict parallel development and lightweight unit-test stubs.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

import numpy as np

from app.schemas import (
    ChatMessageRecord,
    ChunkRecord,
    DocumentRecord,
    EvalCaseResult,
    EvalRunDetail,
    EvalRunSummary,
)


@runtime_checkable
class StorageProtocol(Protocol):
    """Persistence contract for documents, chunks/vectors, messages, and eval runs."""

    def initialize(self) -> None:
        """Apply schema.sql and configure SQLite pragmas (WAL, foreign_keys)."""
        ...

    # --- Documents & Chunks ---

    def save_document_with_chunks(
        self,
        document: DocumentRecord,
        chunks: Sequence[ChunkRecord],
        embeddings: np.ndarray | None = None,
    ) -> None:
        """Atomically persist a document, its chunks, and optional float32 embedding matrix."""
        ...

    def list_documents(self) -> list[DocumentRecord]:
        """Return all documents ordered by preset flag and creation time."""
        ...

    def get_document(self, doc_id: str) -> DocumentRecord | None:
        """Return a single document metadata record by ID."""
        ...

    def get_document_by_name(self, name: str) -> DocumentRecord | None:
        """Return a single document metadata record by exact name."""
        ...

    def delete_document(self, doc_id: str) -> bool:
        """Delete a document and cascade-delete its chunks. Returns True if deleted."""
        ...

    def delete_custom_documents(self) -> int:
        """Delete all non-preset documents (is_preset = 0). Returns deleted count."""
        ...

    def count_custom_documents(self) -> int:
        """Return the current number of non-preset documents."""
        ...

    def get_chunks_by_doc(self, doc_id: str) -> list[ChunkRecord]:
        """Return ordered chunks belonging to a single document."""
        ...

    def list_chunks(self, doc_ids: Sequence[str] | None = None) -> list[ChunkRecord]:
        """Return all chunks, optionally filtered by a list of document IDs."""
        ...

    def load_chunks_with_vectors(
        self,
        doc_ids: Sequence[str] | None = None,
        embed_model: str | None = None,
    ) -> tuple[list[ChunkRecord], np.ndarray]:
        """Return matching chunks and a 2D float32 numpy array of shape (N, D)."""
        ...

    def update_chunk_vectors(
        self,
        chunk_ids: Sequence[str],
        embeddings: np.ndarray,
        embed_model: str,
    ) -> None:
        """Batch-update vector BLOBs and embed_model for existing chunks."""
        ...

    # --- Chat Messages ---

    def save_message(self, message: ChatMessageRecord) -> None:
        """Persist a single user or assistant chat message."""
        ...

    def list_messages(self, session_id: str, limit: int = 100) -> list[ChatMessageRecord]:
        """Return chronological chat messages for a session."""
        ...

    def clear_messages(self, session_id: str | None = None) -> int:
        """Clear messages for a session (or all sessions if None). Returns deleted count."""
        ...

    # --- Evaluation Runs ---

    def save_eval_run(
        self,
        summary: EvalRunSummary,
        case_results: Sequence[EvalCaseResult],
    ) -> None:
        """Atomically persist an eval run summary and all per-case results."""
        ...

    def list_eval_runs(self, limit: int = 50) -> list[EvalRunSummary]:
        """Return recent eval run summaries ordered newest first."""
        ...

    def get_eval_run(self, run_id: str) -> EvalRunDetail | None:
        """Return full eval run detail (summary + per-case results)."""
        ...

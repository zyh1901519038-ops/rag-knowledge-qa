"""SQLite persistence for the frozen storage contract."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import closing, contextmanager, nullcontext
from pathlib import Path
from threading import RLock
from typing import Any
from uuid import uuid4

import numpy as np

from app.schemas import (
    ChatMessageRecord,
    ChunkRecord,
    DocumentRecord,
    EvalCaseResult,
    EvalRunDetail,
    EvalRunSummary,
)

_MESSAGE_JSON = {
    "citations": "citations_json",
    "trace": "trace_json",
    "token_usage": "token_usage_json",
}
_RUN_JSON = {"modes": "modes_json", "metrics_by_mode": "metrics_json"}
_CASE_JSON = {
    name: f"{name}_json" for name in ("top_chunk_ids", "top_doc_names", "matched_keywords")
}


def _encode(values: dict[str, Any], fields: dict[str, str]) -> dict[str, Any]:
    for field, column in fields.items():
        value = values.pop(field)
        values[column] = json.dumps(value, ensure_ascii=False) if value is not None else None
    return values


def _decode(row: sqlite3.Row, fields: dict[str, str]) -> dict[str, Any]:
    values = dict(row)
    for field, column in fields.items():
        value = values.pop(column)
        values[field] = json.loads(value) if value is not None else None
    return values


def _insert(connection: sqlite3.Connection, table: str, rows: list[dict[str, Any]]) -> None:
    if rows:
        columns = ", ".join(rows[0])
        placeholders = ", ".join(f":{column}" for column in rows[0])
        connection.executemany(f"INSERT INTO {table} ({columns}) VALUES ({placeholders})", rows)


def _vectors(embeddings: np.ndarray, count: int) -> np.ndarray:
    matrix = np.asarray(embeddings, dtype="<f4")
    if matrix.ndim != 2 or matrix.shape[0] != count or (count and matrix.shape[1] == 0):
        raise ValueError("Expected one nonempty embedding vector per chunk")
    return matrix


def _doc_filter(doc_ids: Sequence[str] | None) -> tuple[str, list[str]]:
    if doc_ids is None:
        return "1", []
    return "doc_id IN (SELECT value FROM json_each(?))", [json.dumps(list(doc_ids))]


class SQLiteStorage:
    """Use a fresh connection per operation and let WAL coordinate file access."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = str(db_path)
        self._memory = self.db_path == ":memory:"
        self._target = (
            f"file:{uuid4().hex}?mode=memory&cache=shared"
            if self._memory
            else (str(Path(db_path).resolve()))
        )
        # Keep the shared in-memory database alive between operations.
        self._anchor = self._connect() if self._memory else None
        self._memory_lock = RLock() if self._memory else nullcontext()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self._target, uri=self._memory)
        try:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA busy_timeout = 5000")
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("PRAGMA synchronous = NORMAL")
        except BaseException:
            connection.close()
            raise
        return connection

    @contextmanager
    def _connection(self, *, transaction: bool = False) -> Iterator[sqlite3.Connection]:
        with self._memory_lock, closing(self._connect()) as connection, connection:
            if transaction:
                connection.execute("BEGIN")
            yield connection

    def initialize(self) -> None:
        schema = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
        if not self._memory:
            Path(self._target).parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.executescript(schema)

    def save_document_with_chunks(
        self,
        document: DocumentRecord,
        chunks: Sequence[ChunkRecord],
        embeddings: np.ndarray | None = None,
    ) -> None:
        if any(chunk.doc_id != document.id for chunk in chunks):
            raise ValueError("Every chunk must belong to the supplied document")

        matrix = _vectors(embeddings, len(chunks)) if embeddings is not None else None
        rows = [
            dict(
                chunk.model_dump(),
                vector_dim=matrix.shape[1] if matrix is not None else 0,
                vector_blob=matrix[index].tobytes() if matrix is not None else None,
            )
            for index, chunk in enumerate(chunks)
        ]
        with self._connection() as connection:
            _insert(connection, "documents", [dict(document.model_dump(), chunk_count=len(rows))])
            _insert(connection, "chunks", rows)

    def list_documents(self) -> list[DocumentRecord]:
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT * FROM documents ORDER BY is_preset DESC, created_at DESC, id"
            )
            return [DocumentRecord.model_validate(dict(row)) for row in rows]

    def get_document(self, doc_id: str) -> DocumentRecord | None:
        with self._connection() as connection:
            row = connection.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
            return DocumentRecord.model_validate(dict(row)) if row is not None else None

    def get_document_by_name(self, name: str) -> DocumentRecord | None:
        with self._connection() as connection:
            row = connection.execute(
                """SELECT * FROM documents WHERE name = ?
                   ORDER BY is_preset DESC, created_at DESC, id LIMIT 1""",
                (name,),
            ).fetchone()
            return DocumentRecord.model_validate(dict(row)) if row is not None else None

    def delete_document(self, doc_id: str) -> bool:
        # Public demo callers enforce read-only presets at the API boundary.
        with self._connection() as connection:
            return connection.execute("DELETE FROM documents WHERE id = ?", (doc_id,)).rowcount > 0

    def delete_custom_documents(self) -> int:
        with self._connection() as connection:
            return connection.execute("DELETE FROM documents WHERE is_preset = 0").rowcount

    def count_custom_documents(self) -> int:
        with self._connection() as connection:
            return connection.execute(
                "SELECT COUNT(*) FROM documents WHERE is_preset = 0"
            ).fetchone()[0]

    def get_chunks_by_doc(self, doc_id: str) -> list[ChunkRecord]:
        return self.list_chunks([doc_id])

    def list_chunks(self, doc_ids: Sequence[str] | None = None) -> list[ChunkRecord]:
        predicate, params = _doc_filter(doc_ids)
        columns = ", ".join(ChunkRecord.model_fields)
        with self._connection() as connection:
            rows = connection.execute(
                f"SELECT {columns} FROM chunks WHERE {predicate} ORDER BY doc_id, chunk_index, id",
                params,
            )
            return [ChunkRecord.model_validate(dict(row)) for row in rows]

    def load_chunks_with_vectors(
        self,
        doc_ids: Sequence[str] | None = None,
        embed_model: str | None = None,
    ) -> tuple[list[ChunkRecord], np.ndarray]:
        """Return only chunks with vectors; filter by model for mixed-dimension stores."""
        predicate, params = _doc_filter(doc_ids)
        if embed_model is not None:
            predicate += " AND embed_model = ?"
            params.append(embed_model)
        with self._connection() as connection:
            rows = connection.execute(
                f"""SELECT * FROM chunks WHERE {predicate} AND vector_blob IS NOT NULL
                    ORDER BY doc_id, chunk_index, id""",
                params,
            ).fetchall()

        if not rows:
            return [], np.empty((0, 0), dtype=np.float32)
        if len({row["vector_dim"] for row in rows}) > 1:
            raise ValueError("Matching chunks have mixed vector dimensions; specify embed_model")
        chunks = [ChunkRecord.model_validate(dict(row)) for row in rows]
        vectors = [np.frombuffer(row["vector_blob"], dtype="<f4") for row in rows]
        return chunks, np.asarray(vectors, dtype=np.float32)

    def update_chunk_vectors(
        self,
        chunk_ids: Sequence[str],
        embeddings: np.ndarray,
        embed_model: str,
    ) -> None:
        matrix = _vectors(embeddings, len(chunk_ids))
        with self._connection() as connection:
            connection.executemany(
                "UPDATE chunks SET vector_dim = ?, vector_blob = ?, embed_model = ? WHERE id = ?",
                [
                    (matrix.shape[1], vector.tobytes(), embed_model, chunk_id)
                    for chunk_id, vector in zip(chunk_ids, matrix, strict=True)
                ],
            )

    def save_message(self, message: ChatMessageRecord) -> None:
        with self._connection() as connection:
            _insert(
                connection, "messages", [_encode(message.model_dump(mode="json"), _MESSAGE_JSON)]
            )

    def list_messages(self, session_id: str, limit: int = 100) -> list[ChatMessageRecord]:
        with self._connection() as connection:
            rows = connection.execute(
                """SELECT * FROM messages WHERE session_id = ?
                   ORDER BY created_at DESC, rowid DESC LIMIT ?""",
                (session_id, max(0, limit)),
            ).fetchall()
            return [
                ChatMessageRecord.model_validate(_decode(row, _MESSAGE_JSON))
                for row in reversed(rows)
            ]

    def clear_messages(self, session_id: str | None = None) -> int:
        with self._connection() as connection:
            if session_id is None:
                return connection.execute("DELETE FROM messages").rowcount
            return connection.execute(
                "DELETE FROM messages WHERE session_id = ?", (session_id,)
            ).rowcount

    def save_eval_run(
        self,
        summary: EvalRunSummary,
        case_results: Sequence[EvalCaseResult],
    ) -> None:
        rows = [
            dict(_encode(result.model_dump(mode="json"), _CASE_JSON), run_id=summary.run_id)
            for result in case_results
        ]
        with self._connection() as connection:
            _insert(connection, "eval_runs", [_encode(summary.model_dump(mode="json"), _RUN_JSON)])
            _insert(connection, "eval_case_results", rows)

    def list_eval_runs(self, limit: int = 50) -> list[EvalRunSummary]:
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT * FROM eval_runs ORDER BY created_at DESC, rowid DESC LIMIT ?",
                (max(0, limit),),
            )
            return [EvalRunSummary.model_validate(_decode(row, _RUN_JSON)) for row in rows]

    def get_eval_run(self, run_id: str) -> EvalRunDetail | None:
        with self._connection(transaction=True) as connection:
            summary = connection.execute(
                "SELECT * FROM eval_runs WHERE run_id = ?", (run_id,)
            ).fetchone()
            if summary is None:
                return None
            rows = connection.execute(
                "SELECT * FROM eval_case_results WHERE run_id = ? ORDER BY id", (run_id,)
            )
            return EvalRunDetail(
                summary=EvalRunSummary.model_validate(_decode(summary, _RUN_JSON)),
                case_results=[
                    EvalCaseResult.model_validate(_decode(row, _CASE_JSON)) for row in rows
                ],
            )

    def reset_non_preset(self) -> dict[str, int]:
        with self._connection() as connection:
            deleted = connection.execute("DELETE FROM documents WHERE is_preset = 0").rowcount
            cleared = connection.execute("DELETE FROM messages").rowcount
            presets = connection.execute(
                "SELECT COUNT(*) FROM documents WHERE is_preset = 1"
            ).fetchone()[0]
            return {
                "deleted_custom_docs": deleted,
                "cleared_messages": cleared,
                "preset_docs": presets,
            }

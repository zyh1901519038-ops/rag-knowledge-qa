"""Phase 0 contract verification tests.

Verifies:
1. All Pydantic v2 models in `app.schemas` serialize and deserialize cleanly.
2. `app/storage/schema.sql` executes cleanly in an in-memory SQLite database
   with expected tables, indexes, and foreign key cascade behavior.
3. Frozen protocols (`StorageProtocol`, `EmbedderProtocol`, `RerankerProtocol`,
   `RetrieverProtocol`) are importable and runtime-checkable.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from app.retrieval.base import EmbedderProtocol, RerankerProtocol, RetrieverProtocol
from app.schemas import (
    ChatDonePayload,
    ChatMessageRecord,
    ChatRequest,
    ChatResponse,
    ChunkPreviewRequest,
    ChunkPreviewResponse,
    ChunkRecord,
    CitationItem,
    DemoStatusResponse,
    DocumentDetailResponse,
    DocumentRecord,
    ErrorPayload,
    EvalCase,
    EvalCaseResult,
    EvalRunDetail,
    EvalRunRequest,
    EvalRunSummary,
    HealthResponse,
    RetrievalConfig,
    RetrievalDebugTrace,
    ScoredChunk,
    StageTimingsMs,
    StrategyMetrics,
    TokenUsage,
    UploadDocumentResponse,
)
from app.storage.base import StorageProtocol

SCHEMA_SQL_PATH = Path(__file__).resolve().parents[1] / "app" / "storage" / "schema.sql"


def _roundtrip(model_instance):
    """Verify dict + JSON roundtrip equality for a Pydantic v2 model."""
    cls = type(model_instance)
    as_json = model_instance.model_dump_json()
    restored_from_json = cls.model_validate_json(as_json)
    assert restored_from_json == model_instance

    as_dict = model_instance.model_dump()
    restored_from_dict = cls.model_validate(as_dict)
    assert restored_from_dict == model_instance
    return restored_from_json


def test_document_and_chunk_contracts_roundtrip() -> None:
    doc = DocumentRecord(
        id="doc_001",
        name="rk3568-linux-driver-troubleshooting.md",
        file_type="md",
        size_bytes=12480,
        chunk_count=18,
        is_preset=True,
        chunk_size=450,
        chunk_overlap=80,
        embed_model="local_proj_384",
        created_at="2026-12-02T12:00:00Z",
    )
    chunk = ChunkRecord(
        id="doc_001_c0",
        doc_id="doc_001",
        doc_name=doc.name,
        chunk_index=0,
        heading_path="3. I2C 故障排查 > 3.2 NACK 超时",
        page_no=None,
        line_start=42,
        line_end=58,
        char_start=1200,
        char_end=1620,
        overlap_prefix_len=80,
        text="出现 ERR_RK3568_I2C_NACK_0x12 时请检查 0xFDD60000 寄存器与上拉电阻。",
        embed_model="local_proj_384",
    )

    _roundtrip(doc)
    _roundtrip(chunk)
    _roundtrip(
        ChunkPreviewRequest(
            filename="sample.md",
            content="# Title\nBody text",
            chunk_size=450,
            chunk_overlap=80,
        )
    )
    _roundtrip(
        ChunkPreviewResponse(
            filename="sample.md",
            file_type="md",
            chunk_size=450,
            chunk_overlap=80,
            total_chunks=1,
            chunks=[chunk],
        )
    )
    _roundtrip(DocumentDetailResponse(document=doc, chunks=[chunk]))
    _roundtrip(UploadDocumentResponse(document=doc, chunks_preview=[chunk]))


def test_retrieval_trace_and_chat_contracts_roundtrip() -> None:
    cfg = RetrievalConfig(
        mode="hybrid_rerank",
        top_k=5,
        bm25_weight=0.5,
        vector_weight=0.5,
        rrf_k=60,
        min_rerank_score=0.22,
        doc_ids=["doc_001"],
    )
    scored = ScoredChunk(
        chunk_id="doc_001_c0",
        doc_id="doc_001",
        doc_name="rk3568-linux-driver-troubleshooting.md",
        chunk_index=0,
        heading_path="3. I2C 故障排查 > 3.2 NACK 超时",
        line_start=42,
        line_end=58,
        text="ERR_RK3568_I2C_NACK_0x12",
        rank=1,
        score=0.91,
        bm25_score=14.2,
        vector_score=0.78,
        rrf_score=0.0164,
        rerank_score=0.91,
        bm25_rank=1,
        vector_rank=4,
        rrf_rank=2,
        rank_delta=1,
        matched_terms=["ERR_RK3568_I2C_NACK_0x12"],
        score_breakdown={"exact_match": 0.4, "term_coverage": 0.3, "co_occurrence": 0.21},
    )
    timings = StageTimingsMs(
        tokenize_ms=0.5,
        bm25_ms=1.2,
        vector_ms=2.3,
        rrf_ms=0.4,
        rerank_ms=1.1,
        total_retrieval_ms=5.5,
    )
    trace = RetrievalDebugTrace(
        query="ERR_RK3568_I2C_NACK_0x12 怎么排查？",
        mode="hybrid_rerank",
        config=cfg,
        query_tokens=["ERR_RK3568_I2C_NACK_0x12", "排查"],
        stage_timings_ms=timings,
        bm25_top_k=[scored],
        vector_top_k=[scored],
        rrf_merged=[scored],
        reranked_final=[scored],
        refused=False,
        refusal_reason=None,
    )
    citation = CitationItem(
        citation_index=1,
        chunk_id=scored.chunk_id,
        doc_id=scored.doc_id,
        doc_name=scored.doc_name,
        chunk_index=0,
        heading_path=scored.heading_path,
        line_start=42,
        line_end=58,
        text=scored.text,
        score=0.91,
        matched_terms=["ERR_RK3568_I2C_NACK_0x12"],
    )
    usage = TokenUsage(prompt_tokens=320, completion_tokens=128, total_tokens=448)

    _roundtrip(cfg)
    _roundtrip(scored)
    _roundtrip(timings)
    _roundtrip(trace)
    _roundtrip(citation)
    _roundtrip(ChatRequest(question="ERR_RK3568_I2C_NACK_0x12 怎么排查？", retrieval_config=cfg))
    _roundtrip(
        ChatMessageRecord(
            id="msg_001",
            session_id="default",
            role="assistant",
            content="请检查 I2C 上拉电阻与寄存器 [1]。",
            citations=[citation],
            trace=trace,
            refused=False,
            model_used="offline",
            ttft_ms=12.4,
            total_ms=34.8,
            token_usage=usage,
            created_at="2026-12-02T12:01:00Z",
        )
    )
    _roundtrip(
        ChatDonePayload(
            message_id="msg_001",
            session_id="default",
            refused=False,
            model_used="offline",
            llm_mode="offline",
            ttft_ms=12.4,
            total_ms=34.8,
            token_usage=usage,
        )
    )
    _roundtrip(
        ChatResponse(
            message_id="msg_001",
            session_id="default",
            answer="请检查 I2C 上拉电阻与寄存器 [1]。",
            citations=[citation],
            trace=trace,
            refused=False,
            model_used="offline",
            llm_mode="offline",
            ttft_ms=12.4,
            total_ms=34.8,
            token_usage=usage,
        )
    )


def test_security_and_eval_contracts_roundtrip() -> None:
    _roundtrip(
        HealthResponse(
            status="ok",
            version="2.0.0",
            document_count=3,
            chunk_count=42,
            llm_configured=False,
            public_demo_mode=True,
        )
    )
    _roundtrip(
        DemoStatusResponse(
            public_demo_mode=True,
            llm_mode="offline",
            byok_supported=True,
            daily_token_budget=200000,
            daily_tokens_used=1200,
            budget_exhausted=False,
            max_upload_bytes=2 * 1024 * 1024,
            max_chunks_per_doc=200,
            max_custom_docs=15,
            current_custom_docs=2,
            preset_docs_readonly=True,
            rate_limits_per_hour={"chat": 20, "upload": 5, "eval": 3},
            notice="Public demo mode active.",
        )
    )
    _roundtrip(ErrorPayload(code="RATE_LIMITED", message="Too many requests", detail={"retry": 60}))

    eval_case = EvalCase(
        case_id="ec_01",
        category="exact_code",
        question="ERR_RK3568_I2C_NACK_0x12 的常见排查步骤是什么？",
        expected_doc_names=["rk3568-linux-driver-troubleshooting.md"],
        expected_keywords=["ERR_RK3568_I2C_NACK_0x12", "0xFDD60000"],
        should_refuse=False,
        reference_answer="检查上拉电阻与 0xFDD60000 寄存器。",
    )
    case_res = EvalCaseResult(
        case_id="ec_01",
        category="exact_code",
        mode="hybrid_rerank",
        question=eval_case.question,
        should_refuse=False,
        actual_refused=False,
        refusal_correct=True,
        recall_at_3=1.0,
        recall_at_5=1.0,
        mrr=1.0,
        citation_faithfulness=0.95,
        latency_ms=6.4,
        top_chunk_ids=["doc_001_c0"],
        top_doc_names=["rk3568-linux-driver-troubleshooting.md"],
        matched_keywords=["ERR_RK3568_I2C_NACK_0x12"],
        answer_preview="检查上拉电阻与 0xFDD60000 寄存器 [1]。",
        is_bad_case=False,
    )
    metrics = StrategyMetrics(
        mode="hybrid_rerank",
        total_cases=24,
        recall_at_3=0.92,
        recall_at_5=0.96,
        mrr=0.88,
        refusal_accuracy=0.96,
        citation_faithfulness=0.94,
        p50_latency_ms=7.2,
        p95_latency_ms=14.8,
        bad_case_count=1,
    )
    summary = EvalRunSummary(
        run_id="run_20261202_001",
        run_name="Baseline 4-strategy comparison",
        created_at="2026-12-02T12:05:00Z",
        status="completed",
        dataset_size=24,
        modes=["vector_only", "bm25_only", "hybrid_rrf", "hybrid_rerank"],
        duration_ms=420.5,
        metrics_by_mode=[metrics],
    )
    _roundtrip(eval_case)
    _roundtrip(case_res)
    _roundtrip(metrics)
    _roundtrip(EvalRunRequest())
    _roundtrip(summary)
    _roundtrip(EvalRunDetail(summary=summary, case_results=[case_res]))


def test_sqlite_schema_executes_in_memory() -> None:
    sql = SCHEMA_SQL_PATH.read_text(encoding="utf-8")
    conn = sqlite3.connect(":memory:")
    try:
        conn.executescript(sql)
        conn.execute("PRAGMA foreign_keys = ON;")

        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        }
        assert tables == {
            "documents",
            "chunks",
            "messages",
            "eval_runs",
            "eval_case_results",
        }

        indexes = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        }
        assert {
            "idx_documents_preset_created",
            "idx_documents_name",
            "idx_chunks_doc_order",
            "idx_chunks_embed_model",
            "idx_messages_session_created",
            "idx_eval_runs_created",
            "idx_eval_case_results_run_mode",
            "idx_eval_case_results_run_case",
        }.issubset(indexes)

        # Verify ON DELETE CASCADE for documents -> chunks
        conn.execute(
            """
            INSERT INTO documents (id, name, file_type, size_bytes, chunk_count, created_at)
            VALUES ('d1', 'test.md', 'md', 100, 1, '2026-12-02T00:00:00Z')
            """
        )
        conn.execute(
            """
            INSERT INTO chunks (id, doc_id, doc_name, chunk_index, text)
            VALUES ('c1', 'd1', 'test.md', 0, 'hello world')
            """
        )
        conn.execute("DELETE FROM documents WHERE id = 'd1'")
        remaining_chunks = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
        assert remaining_chunks == 0
    finally:
        conn.close()


def test_protocols_are_runtime_checkable() -> None:
    assert hasattr(StorageProtocol, "__protocol_attrs__") or getattr(
        StorageProtocol, "_is_runtime_protocol", False
    )
    assert getattr(EmbedderProtocol, "_is_runtime_protocol", False)
    assert getattr(RerankerProtocol, "_is_runtime_protocol", False)
    assert getattr(RetrieverProtocol, "_is_runtime_protocol", False)

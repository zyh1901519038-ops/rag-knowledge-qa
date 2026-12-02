"""Frozen Pydantic v2 API, retrieval trace, and evaluation contracts (Phase 0).

All fields in this module are kept 100% synchronized with `web/src/types/api.ts`
and `docs/api-contract.md` so Packages A/B/C/D can develop in parallel without
interface drift.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# Shared Literal Types
# ---------------------------------------------------------------------------

RetrievalMode = Literal["hybrid_rerank", "hybrid_rrf", "bm25_only", "vector_only"]
LlmMode = Literal["offline", "configured", "byok", "budget_fallback"]
EvalCategory = Literal["exact_code", "semantic_paraphrase", "cross_section", "refusal"]


# ---------------------------------------------------------------------------
# Document & Chunking Contracts
# ---------------------------------------------------------------------------


class DocumentRecord(BaseModel):
    id: str
    name: str
    file_type: str
    size_bytes: int = Field(ge=0)
    chunk_count: int = Field(default=0, ge=0)
    is_preset: bool = False
    chunk_size: int = Field(default=450, ge=100, le=2000)
    chunk_overlap: int = Field(default=80, ge=0, le=500)
    embed_model: str = "local_proj_384"
    created_at: str


class ChunkRecord(BaseModel):
    id: str
    doc_id: str
    doc_name: str
    chunk_index: int = Field(ge=0)
    heading_path: str = ""
    page_no: int | None = None
    line_start: int | None = None
    line_end: int | None = None
    char_start: int = Field(default=0, ge=0)
    char_end: int = Field(default=0, ge=0)
    overlap_prefix_len: int = Field(default=0, ge=0)
    text: str
    embed_model: str = "local_proj_384"


class ChunkPreviewRequest(BaseModel):
    filename: str = "preview.md"
    content: str = Field(..., min_length=1)
    chunk_size: int = Field(default=450, ge=100, le=2000)
    chunk_overlap: int = Field(default=80, ge=0, le=500)


class ChunkPreviewResponse(BaseModel):
    filename: str
    file_type: str
    chunk_size: int
    chunk_overlap: int
    total_chunks: int = Field(ge=0)
    chunks: list[ChunkRecord] = Field(default_factory=list)


class DocumentDetailResponse(BaseModel):
    document: DocumentRecord
    chunks: list[ChunkRecord] = Field(default_factory=list)


class UploadDocumentResponse(BaseModel):
    document: DocumentRecord
    chunks_preview: list[ChunkRecord] = Field(default_factory=list)
    message: str = "Document uploaded and indexed successfully."


# ---------------------------------------------------------------------------
# Retrieval & X-Ray Trace Contracts
# ---------------------------------------------------------------------------


class RetrievalConfig(BaseModel):
    mode: RetrievalMode = "hybrid_rerank"
    top_k: int = Field(default=5, ge=1, le=20)
    bm25_weight: float = Field(default=0.5, ge=0.0, le=1.0)
    vector_weight: float = Field(default=0.5, ge=0.0, le=1.0)
    rrf_k: int = Field(default=60, ge=1, le=200)
    min_rerank_score: float = Field(default=0.22, ge=0.0, le=1.0)
    doc_ids: list[str] | None = None


class ScoredChunk(BaseModel):
    chunk_id: str
    doc_id: str
    doc_name: str
    chunk_index: int = Field(ge=0)
    heading_path: str = ""
    page_no: int | None = None
    line_start: int | None = None
    line_end: int | None = None
    text: str
    rank: int = Field(ge=1)
    score: float
    bm25_score: float | None = None
    vector_score: float | None = None
    rrf_score: float | None = None
    rerank_score: float | None = None
    bm25_rank: int | None = None
    vector_rank: int | None = None
    rrf_rank: int | None = None
    rank_delta: int | None = None
    matched_terms: list[str] = Field(default_factory=list)
    score_breakdown: dict[str, float] = Field(default_factory=dict)


class StageTimingsMs(BaseModel):
    tokenize_ms: float = Field(default=0.0, ge=0.0)
    bm25_ms: float = Field(default=0.0, ge=0.0)
    vector_ms: float = Field(default=0.0, ge=0.0)
    rrf_ms: float = Field(default=0.0, ge=0.0)
    rerank_ms: float = Field(default=0.0, ge=0.0)
    total_retrieval_ms: float = Field(default=0.0, ge=0.0)


class RetrievalDebugTrace(BaseModel):
    query: str
    mode: RetrievalMode
    config: RetrievalConfig
    query_tokens: list[str] = Field(default_factory=list)
    embed_model: str = "local_proj_384"
    reranker_model: str = "heuristic_cross"
    stage_timings_ms: StageTimingsMs = Field(default_factory=StageTimingsMs)
    bm25_top_k: list[ScoredChunk] = Field(default_factory=list)
    vector_top_k: list[ScoredChunk] = Field(default_factory=list)
    rrf_merged: list[ScoredChunk] = Field(default_factory=list)
    reranked_final: list[ScoredChunk] = Field(default_factory=list)
    refused: bool = False
    refusal_reason: str | None = None


class CitationItem(BaseModel):
    citation_index: int = Field(ge=1)
    chunk_id: str
    doc_id: str
    doc_name: str
    chunk_index: int = Field(ge=0)
    heading_path: str = ""
    page_no: int | None = None
    line_start: int | None = None
    line_end: int | None = None
    text: str
    score: float
    matched_terms: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Chat & SSE Streaming Contracts
# ---------------------------------------------------------------------------


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=4000)
    session_id: str = Field(default="default", min_length=1, max_length=128)
    retrieval_config: RetrievalConfig = Field(default_factory=RetrievalConfig)


class TokenUsage(BaseModel):
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)


class ChatMessageRecord(BaseModel):
    id: str
    session_id: str
    role: Literal["user", "assistant"]
    content: str
    citations: list[CitationItem] = Field(default_factory=list)
    trace: RetrievalDebugTrace | None = None
    refused: bool = False
    model_used: str = "offline"
    ttft_ms: float | None = None
    total_ms: float | None = None
    token_usage: TokenUsage | None = None
    created_at: str


class ChatDonePayload(BaseModel):
    message_id: str
    session_id: str
    refused: bool = False
    refusal_reason: str | None = None
    model_used: str = "offline"
    llm_mode: LlmMode = "offline"
    ttft_ms: float = Field(default=0.0, ge=0.0)
    total_ms: float = Field(default=0.0, ge=0.0)
    token_usage: TokenUsage = Field(default_factory=TokenUsage)


class ChatResponse(BaseModel):
    message_id: str
    session_id: str
    answer: str
    citations: list[CitationItem] = Field(default_factory=list)
    trace: RetrievalDebugTrace
    refused: bool = False
    refusal_reason: str | None = None
    model_used: str = "offline"
    llm_mode: LlmMode = "offline"
    ttft_ms: float = Field(default=0.0, ge=0.0)
    total_ms: float = Field(default=0.0, ge=0.0)
    token_usage: TokenUsage = Field(default_factory=TokenUsage)


# ---------------------------------------------------------------------------
# Security & Status Contracts
# ---------------------------------------------------------------------------


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"] = "ok"
    version: str = "2.0.0"
    document_count: int = Field(default=0, ge=0)
    chunk_count: int = Field(default=0, ge=0)
    embed_model: str = "local_proj_384"
    reranker_model: str = "heuristic_cross"
    llm_configured: bool = False
    public_demo_mode: bool = False


class DemoStatusResponse(BaseModel):
    public_demo_mode: bool
    llm_mode: Literal["offline", "configured", "budget_fallback"]
    byok_supported: bool = True
    daily_token_budget: int = Field(ge=0)
    daily_tokens_used: int = Field(ge=0)
    budget_exhausted: bool = False
    max_upload_bytes: int = Field(ge=0)
    max_chunks_per_doc: int = Field(ge=1)
    max_custom_docs: int = Field(ge=0)
    current_custom_docs: int = Field(ge=0)
    preset_docs_readonly: bool = True
    rate_limits_per_hour: dict[str, int] = Field(default_factory=dict)
    notice: str = ""


class ErrorPayload(BaseModel):
    code: str
    message: str
    detail: dict[str, Any] | None = None


# ---------------------------------------------------------------------------
# Evaluation Contracts
# ---------------------------------------------------------------------------


class EvalCase(BaseModel):
    case_id: str
    category: EvalCategory
    question: str
    expected_doc_names: list[str] = Field(default_factory=list)
    expected_keywords: list[str] = Field(default_factory=list)
    should_refuse: bool = False
    reference_answer: str = ""
    doc_ids: list[str] | None = None


class EvalCaseResult(BaseModel):
    case_id: str
    category: EvalCategory
    mode: RetrievalMode
    question: str
    should_refuse: bool
    actual_refused: bool
    refusal_correct: bool
    recall_at_3: float = Field(ge=0.0, le=1.0)
    recall_at_5: float = Field(ge=0.0, le=1.0)
    mrr: float = Field(ge=0.0, le=1.0)
    citation_faithfulness: float = Field(ge=0.0, le=1.0)
    latency_ms: float = Field(ge=0.0)
    top_chunk_ids: list[str] = Field(default_factory=list)
    top_doc_names: list[str] = Field(default_factory=list)
    matched_keywords: list[str] = Field(default_factory=list)
    answer_preview: str = ""
    is_bad_case: bool = False
    failure_reason: str | None = None


class StrategyMetrics(BaseModel):
    mode: RetrievalMode
    total_cases: int = Field(ge=0)
    recall_at_3: float = Field(ge=0.0, le=1.0)
    recall_at_5: float = Field(ge=0.0, le=1.0)
    mrr: float = Field(ge=0.0, le=1.0)
    refusal_accuracy: float = Field(ge=0.0, le=1.0)
    citation_faithfulness: float = Field(ge=0.0, le=1.0)
    p50_latency_ms: float = Field(ge=0.0)
    p95_latency_ms: float = Field(ge=0.0)
    bad_case_count: int = Field(default=0, ge=0)


class EvalRunRequest(BaseModel):
    modes: list[RetrievalMode] = Field(
        default_factory=lambda: ["vector_only", "bm25_only", "hybrid_rrf", "hybrid_rerank"]
    )
    top_k: int = Field(default=5, ge=1, le=20)
    min_rerank_score: float = Field(default=0.22, ge=0.0, le=1.0)
    case_ids: list[str] | None = None
    run_name: str | None = None


class EvalRunSummary(BaseModel):
    run_id: str
    run_name: str
    created_at: str
    status: Literal["completed", "failed"] = "completed"
    dataset_size: int = Field(ge=0)
    modes: list[RetrievalMode] = Field(default_factory=list)
    embed_model: str = "local_proj_384"
    reranker_model: str = "heuristic_cross"
    duration_ms: float = Field(default=0.0, ge=0.0)
    metrics_by_mode: list[StrategyMetrics] = Field(default_factory=list)


class EvalRunDetail(BaseModel):
    summary: EvalRunSummary
    case_results: list[EvalCaseResult] = Field(default_factory=list)


__all__ = [
    "ChatDonePayload",
    "ChatMessageRecord",
    "ChatRequest",
    "ChatResponse",
    "ChunkPreviewRequest",
    "ChunkPreviewResponse",
    "ChunkRecord",
    "CitationItem",
    "DemoStatusResponse",
    "DocumentDetailResponse",
    "DocumentRecord",
    "ErrorPayload",
    "EvalCase",
    "EvalCaseResult",
    "EvalCategory",
    "EvalRunDetail",
    "EvalRunRequest",
    "EvalRunSummary",
    "HealthResponse",
    "LlmMode",
    "RetrievalConfig",
    "RetrievalDebugTrace",
    "RetrievalMode",
    "ScoredChunk",
    "StageTimingsMs",
    "StrategyMetrics",
    "TokenUsage",
    "UploadDocumentResponse",
]

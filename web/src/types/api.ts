/**
 * Frozen TypeScript API, SSE, Retrieval Trace, and Eval contracts (Phase 0).
 *
 * Kept 100% field-by-field aligned with `backend/app/schemas.py` and
 * `docs/api-contract.md`.
 */

// ---------------------------------------------------------------------------
// Shared Literal Unions
// ---------------------------------------------------------------------------

export type RetrievalMode =
  | "hybrid_rerank"
  | "hybrid_rrf"
  | "bm25_only"
  | "vector_only";

export type LlmMode = "offline" | "configured" | "byok" | "budget_fallback";

export type EvalCategory =
  | "exact_code"
  | "semantic_paraphrase"
  | "cross_section"
  | "refusal";

// ---------------------------------------------------------------------------
// Document & Chunking Contracts
// ---------------------------------------------------------------------------

export interface DocumentRecord {
  id: string;
  name: string;
  file_type: string;
  size_bytes: number;
  chunk_count: number;
  is_preset: boolean;
  chunk_size: number;
  chunk_overlap: number;
  embed_model: string;
  created_at: string;
}

export interface ChunkRecord {
  id: string;
  doc_id: string;
  doc_name: string;
  chunk_index: number;
  heading_path: string;
  page_no: number | null;
  line_start: number | null;
  line_end: number | null;
  char_start: number;
  char_end: number;
  overlap_prefix_len: number;
  text: string;
  embed_model: string;
}

export interface ChunkPreviewRequest {
  filename?: string;
  content: string;
  chunk_size?: number;
  chunk_overlap?: number;
}

export interface ChunkPreviewResponse {
  filename: string;
  file_type: string;
  chunk_size: number;
  chunk_overlap: number;
  total_chunks: number;
  chunks: ChunkRecord[];
}

export interface DocumentDetailResponse {
  document: DocumentRecord;
  chunks: ChunkRecord[];
}

export interface UploadDocumentResponse {
  document: DocumentRecord;
  chunks_preview: ChunkRecord[];
  message: string;
}

// ---------------------------------------------------------------------------
// Retrieval & X-Ray Trace Contracts
// ---------------------------------------------------------------------------

export interface RetrievalConfig {
  mode: RetrievalMode;
  top_k: number;
  bm25_weight: number;
  vector_weight: number;
  rrf_k: number;
  min_rerank_score: number;
  doc_ids: string[] | null;
}

export interface ScoredChunk {
  chunk_id: string;
  doc_id: string;
  doc_name: string;
  chunk_index: number;
  heading_path: string;
  page_no: number | null;
  line_start: number | null;
  line_end: number | null;
  text: string;
  rank: number;
  score: number;
  bm25_score: number | null;
  vector_score: number | null;
  rrf_score: number | null;
  rerank_score: number | null;
  bm25_rank: number | null;
  vector_rank: number | null;
  rrf_rank: number | null;
  rank_delta: number | null;
  matched_terms: string[];
  score_breakdown: Record<string, number>;
}

export interface StageTimingsMs {
  tokenize_ms: number;
  bm25_ms: number;
  vector_ms: number;
  rrf_ms: number;
  rerank_ms: number;
  total_retrieval_ms: number;
}

export interface RetrievalDebugTrace {
  query: string;
  mode: RetrievalMode;
  config: RetrievalConfig;
  query_tokens: string[];
  embed_model: string;
  reranker_model: string;
  stage_timings_ms: StageTimingsMs;
  bm25_top_k: ScoredChunk[];
  vector_top_k: ScoredChunk[];
  rrf_merged: ScoredChunk[];
  reranked_final: ScoredChunk[];
  refused: boolean;
  refusal_reason: string | null;
}

export interface CitationItem {
  citation_index: number;
  chunk_id: string;
  doc_id: string;
  doc_name: string;
  chunk_index: number;
  heading_path: string;
  page_no: number | null;
  line_start: number | null;
  line_end: number | null;
  text: string;
  score: number;
  matched_terms: string[];
}

// ---------------------------------------------------------------------------
// Chat & POST SSE Streaming Contracts
// ---------------------------------------------------------------------------

export interface ByokHeaders {
  "X-LLM-API-Key"?: string;
  "X-LLM-BASE-URL"?: string;
  "X-LLM-MODEL"?: string;
}

export interface ChatRequest {
  question: string;
  session_id?: string;
  retrieval_config?: Partial<RetrievalConfig>;
}

export interface TokenUsage {
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
}

export interface ChatMessageRecord {
  id: string;
  session_id: string;
  role: "user" | "assistant";
  content: string;
  citations: CitationItem[];
  trace: RetrievalDebugTrace | null;
  refused: boolean;
  model_used: string;
  ttft_ms: number | null;
  total_ms: number | null;
  token_usage: TokenUsage | null;
  created_at: string;
}

export interface ChatDonePayload {
  message_id: string;
  session_id: string;
  refused: boolean;
  refusal_reason: string | null;
  model_used: string;
  llm_mode: LlmMode;
  ttft_ms: number;
  total_ms: number;
  token_usage: TokenUsage;
}

export interface ChatResponse {
  message_id: string;
  session_id: string;
  answer: string;
  citations: CitationItem[];
  trace: RetrievalDebugTrace;
  refused: boolean;
  refusal_reason: string | null;
  model_used: string;
  llm_mode: LlmMode;
  ttft_ms: number;
  total_ms: number;
  token_usage: TokenUsage;
}

export interface ChatDeltaPayload {
  delta: string;
}

export interface ErrorPayload {
  code: string;
  message: string;
  detail: Record<string, unknown> | null;
}

/** Discriminated union of SSE events emitted by `POST /api/chat/stream`. */
export type ChatSseEvent =
  | { event: "trace"; data: RetrievalDebugTrace }
  | { event: "citations"; data: CitationItem[] }
  | { event: "delta"; data: ChatDeltaPayload }
  | { event: "done"; data: ChatDonePayload }
  | { event: "error"; data: ErrorPayload };

// ---------------------------------------------------------------------------
// Security & Status Contracts
// ---------------------------------------------------------------------------

export interface HealthResponse {
  status: "ok" | "degraded";
  version: string;
  document_count: number;
  chunk_count: number;
  embed_model: string;
  reranker_model: string;
  llm_configured: boolean;
  public_demo_mode: boolean;
}

export interface DemoStatusResponse {
  public_demo_mode: boolean;
  llm_mode: "offline" | "configured" | "budget_fallback";
  byok_supported: boolean;
  daily_token_budget: number;
  daily_tokens_used: number;
  budget_exhausted: boolean;
  max_upload_bytes: number;
  max_chunks_per_doc: number;
  max_custom_docs: number;
  current_custom_docs: number;
  preset_docs_readonly: boolean;
  rate_limits_per_hour: Record<string, number>;
  notice: string;
}

// ---------------------------------------------------------------------------
// Evaluation Contracts
// ---------------------------------------------------------------------------

export interface EvalCase {
  case_id: string;
  category: EvalCategory;
  question: string;
  expected_doc_names: string[];
  expected_keywords: string[];
  should_refuse: boolean;
  reference_answer: string;
  doc_ids: string[] | null;
}

export interface EvalCaseResult {
  case_id: string;
  category: EvalCategory;
  mode: RetrievalMode;
  question: string;
  should_refuse: boolean;
  actual_refused: boolean;
  refusal_correct: boolean;
  recall_at_3: number;
  recall_at_5: number;
  mrr: number;
  citation_faithfulness: number;
  latency_ms: number;
  top_chunk_ids: string[];
  top_doc_names: string[];
  matched_keywords: string[];
  answer_preview: string;
  is_bad_case: boolean;
  failure_reason: string | null;
}

export interface StrategyMetrics {
  mode: RetrievalMode;
  total_cases: number;
  recall_at_3: number;
  recall_at_5: number;
  mrr: number;
  refusal_accuracy: number;
  citation_faithfulness: number;
  p50_latency_ms: number;
  p95_latency_ms: number;
  bad_case_count: number;
}

export interface EvalRunRequest {
  modes?: RetrievalMode[];
  top_k?: number;
  min_rerank_score?: number;
  case_ids?: string[] | null;
  run_name?: string | null;
}

export interface EvalRunSummary {
  run_id: string;
  run_name: string;
  created_at: string;
  status: "completed" | "failed";
  dataset_size: number;
  modes: RetrievalMode[];
  embed_model: string;
  reranker_model: string;
  duration_ms: number;
  metrics_by_mode: StrategyMetrics[];
}

export interface EvalRunDetail {
  summary: EvalRunSummary;
  case_results: EvalCaseResult[];
}

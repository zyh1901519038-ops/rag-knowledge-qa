# B2 Hybrid RAG API & SSE Contract (Phase 0 Frozen)

> **Source of Truth**:
> - Backend Pydantic v2 schemas: `backend/app/schemas.py`
> - Frontend TypeScript types: `web/src/types/api.ts`
> - SQLite WAL schema: `backend/app/storage/schema.sql`

All JSON payloads use `snake_case`. Timestamps are ISO-8601 UTC strings (e.g. `2026-12-02T12:00:00Z`).

---

## 1. Health & Public Demo Status

| Method | Path | Request | Response | Notes |
|---|---|---|---|---|
| `GET` | `/api/health` | — | `HealthResponse` | Service liveness, document/chunk counts, active embed/rerank models |
| `GET` | `/api/demo/status` | — | `DemoStatusResponse` | Public demo guardrails, remaining token budget, upload quotas, hourly rate limits |
| `POST` | `/api/demo/reset` | — | `{ "deleted_custom_docs": number, "cleared_messages": number, "preset_docs": number }` | Removes custom uploaded docs & chat messages while preserving `is_preset=true` docs |

---

## 2. Knowledge Base & Chunking Preview

| Method | Path | Request | Response | Notes |
|---|---|---|---|---|
| `GET` | `/api/docs` | — | `DocumentRecord[]` | Lists preset & custom documents |
| `GET` | `/api/docs/{doc_id}` | — | `DocumentDetailResponse` | Document metadata + ordered `ChunkRecord[]` |
| `POST` | `/api/docs/upload` | `multipart/form-data`: `file`, optional `chunk_size` (450), `chunk_overlap` (80) | `UploadDocumentResponse` | Supports `.pdf`, `.md`, `.txt`, `.log`, `.csv`, `.json`, `.py`, `.ts`, `.tsx`, `.js`, `.c`, `.h`, `.go`, `.rs` |
| `POST` | `/api/docs/preview-chunks` | `ChunkPreviewRequest` (JSON) or `multipart/form-data` (`file`, `chunk_size`, `chunk_overlap`) | `ChunkPreviewResponse` | Dry-run structure-aware chunking preview without persisting to SQLite |
| `DELETE` | `/api/docs/{doc_id}` | — | `{ "deleted": true, "doc_id": string }` | Returns `403 PRESET_READONLY` if `is_preset=true` under `PUBLIC_DEMO_MODE=true` |

---

## 3. Chat & POST SSE Streaming

### Optional BYOK Request Headers (In-Memory Only, Never Logged/Persisted)
- `X-LLM-API-Key`: Caller-supplied OpenAI-compatible API key
- `X-LLM-BASE-URL`: Optional custom OpenAI-compatible base URL
- `X-LLM-MODEL`: Optional model name override

### Endpoints

| Method | Path | Request | Response | Notes |
|---|---|---|---|---|
| `POST` | `/api/chat` | `ChatRequest` | `ChatResponse` | Synchronous non-streaming Q&A |
| `POST` | `/api/chat/stream` | `ChatRequest` | `text/event-stream` (`ChatSseEvent`) | Primary streaming endpoint with `X-Accel-Buffering: no` |
| `GET` | `/api/messages` | Query: `session_id=default&limit=100` | `ChatMessageRecord[]` | Chronological session history |
| `DELETE` | `/api/messages` | Query: `session_id=default` (optional) | `{ "deleted": number }` | Clears session messages |

### `POST /api/chat/stream` SSE Event Sequence

Events are emitted in strict order using standard SSE framing (`event: <name>\ndata: <json>\n\n`):

1. **`event: trace`** — `RetrievalDebugTrace`
   - Emitted immediately after retrieval completes (before LLM generation).
   - Contains `stage_timings_ms`, `bm25_top_k`, `vector_top_k`, `rrf_merged`, `reranked_final` (with `rank_delta` and `score_breakdown`), `refused`, and `refusal_reason`.
2. **`event: citations`** — `CitationItem[]`
   - Final Top-K grounded citations (`citation_index` 1..K matching inline `[1][2]` markers).
3. **`event: delta`** — `{ "delta": string }` (0..N events)
   - Incremental answer tokens. In offline mode, emits citation-grounded synthesized chunks; when `refused=true`, emits the refusal message without invoking the external LLM.
4. **`event: done`** — `ChatDonePayload`
   - Terminal event with `message_id`, `session_id`, `refused`, `refusal_reason`, `model_used`, `llm_mode`, `ttft_ms`, `total_ms`, and `token_usage`.
5. **`event: error`** — `ErrorPayload`
   - Emitted on stream failure instead of `done`.

---

## 4. Automated Evaluation & Report Export

| Method | Path | Request | Response | Notes |
|---|---|---|---|---|
| `POST` | `/api/eval/run` | `EvalRunRequest` | `EvalRunDetail` | Runs multi-strategy evaluation (`vector_only`, `bm25_only`, `hybrid_rrf`, `hybrid_rerank`) and persists to SQLite |
| `GET` | `/api/eval/runs` | Query: `limit=50` | `EvalRunSummary[]` | Lists historical evaluation runs (newest first) |
| `GET` | `/api/eval/runs/{run_id}` | — | `EvalRunDetail` | Full run summary + per-case results (including bad cases) |
| `GET` | `/api/eval/runs/{run_id}/report` | Query: `format=md\|html` | `text/markdown` or `text/html` | Downloadable Markdown table or zero-CDN single-file offline HTML report with inline SVG charts |

---

## 5. Standard Error Codes (`ErrorPayload`)

All non-2xx responses and SSE `error` events use:
```json
{
  "code": "RATE_LIMITED",
  "message": "Hourly chat quota exceeded. Please retry later.",
  "detail": { "retry_after_seconds": 120 }
}
```

| HTTP Status | `code` | Trigger Condition |
|---:|---|---|
| `400` | `INVALID_REQUEST` | Invalid parameters, unsupported file type, or empty content |
| `403` | `PRESET_READONLY` | Attempt to delete a preset document when `PUBLIC_DEMO_MODE=true` |
| `404` | `NOT_FOUND` | Document, session, or eval run ID not found |
| `413` | `UPLOAD_TOO_LARGE` | File exceeds `max_upload_bytes` (default 2 MB) or `max_chunks_per_doc` (default 200) |
| `429` | `RATE_LIMITED` | Client IP exceeded sliding-window hourly limit (`chat`: 20/h, `upload`: 5/h, `eval`: 3/h) |
| `429` | `QUOTA_EXCEEDED` | Custom document count reached `max_custom_docs` (default 15) |
| `502` | `UPSTREAM_LLM_ERROR` | External LLM/Embedding/Rerank provider failed (including invalid BYOK credentials) |
| `500` | `INTERNAL_ERROR` | Unhandled server error |

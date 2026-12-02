import type {
  ByokHeaders,
  ChatDeltaPayload,
  ChatDonePayload,
  ChatMessageRecord,
  ChatRequest,
  ChatResponse,
  ChatSseEvent,
  ChunkPreviewRequest,
  ChunkPreviewResponse,
  CitationItem,
  DemoStatusResponse,
  DocumentDetailResponse,
  DocumentRecord,
  ErrorPayload,
  EvalRunDetail,
  EvalRunRequest,
  EvalRunSummary,
  HealthResponse,
  RetrievalDebugTrace,
  UploadDocumentResponse,
} from "../types/api";

// ---------------------------------------------------------------------------
// Configuration & BYOK Session Storage (Never persisted to localStorage/server)
// ---------------------------------------------------------------------------

const BYOK_STORAGE_KEY = "b2_hybrid_rag_byok_v1";

export interface ByokConfig {
  apiKey: string;
  baseUrl: string;
  model: string;
}

export function getApiBaseUrl(): string {
  const raw = import.meta.env.VITE_API_BASE_URL;
  if (typeof raw === "string" && raw.trim().length > 0) {
    return raw.trim().replace(/\/+$/, "");
  }
  return "";
}

export function apiUrl(path: string): string {
  const base = getApiBaseUrl();
  return `${base}${path.startsWith("/") ? path : `/${path}`}`;
}

export function loadByokConfig(): ByokConfig {
  try {
    const raw = window.sessionStorage.getItem(BYOK_STORAGE_KEY);
    if (!raw) return { apiKey: "", baseUrl: "", model: "" };
    const parsed = JSON.parse(raw) as Partial<ByokConfig>;
    return {
      apiKey: typeof parsed.apiKey === "string" ? parsed.apiKey : "",
      baseUrl: typeof parsed.baseUrl === "string" ? parsed.baseUrl : "",
      model: typeof parsed.model === "string" ? parsed.model : "",
    };
  } catch {
    return { apiKey: "", baseUrl: "", model: "" };
  }
}

export function saveByokConfig(cfg: ByokConfig): void {
  try {
    const cleaned: ByokConfig = {
      apiKey: cfg.apiKey.trim(),
      baseUrl: cfg.baseUrl.trim(),
      model: cfg.model.trim(),
    };
    if (!cleaned.apiKey && !cleaned.baseUrl && !cleaned.model) {
      window.sessionStorage.removeItem(BYOK_STORAGE_KEY);
    } else {
      window.sessionStorage.setItem(BYOK_STORAGE_KEY, JSON.stringify(cleaned));
    }
  } catch {
    // Ignore storage quota or SSR errors
  }
}

export function clearByokConfig(): void {
  try {
    window.sessionStorage.removeItem(BYOK_STORAGE_KEY);
  } catch {
    // Ignore
  }
}

export function buildByokHeaders(cfg?: ByokConfig | ByokHeaders): Record<string, string> {
  const headers: Record<string, string> = {};
  if (!cfg) return headers;

  if ("X-LLM-API-Key" in cfg || "X-LLM-BASE-URL" in cfg || "X-LLM-MODEL" in cfg) {
    const h = cfg as ByokHeaders;
    if (h["X-LLM-API-Key"]?.trim()) headers["X-LLM-API-Key"] = h["X-LLM-API-Key"].trim();
    if (h["X-LLM-BASE-URL"]?.trim()) headers["X-LLM-BASE-URL"] = h["X-LLM-BASE-URL"].trim();
    if (h["X-LLM-MODEL"]?.trim()) headers["X-LLM-MODEL"] = h["X-LLM-MODEL"].trim();
    return headers;
  }

  const c = cfg as ByokConfig;
  if (c.apiKey?.trim()) headers["X-LLM-API-Key"] = c.apiKey.trim();
  if (c.baseUrl?.trim()) headers["X-LLM-BASE-URL"] = c.baseUrl.trim();
  if (c.model?.trim()) headers["X-LLM-MODEL"] = c.model.trim();
  return headers;
}

// ---------------------------------------------------------------------------
// Error Handling
// ---------------------------------------------------------------------------

export class ApiClientError extends Error {
  readonly status: number;
  readonly code: string;
  readonly detail: Record<string, unknown> | null;

  constructor(status: number, payload: ErrorPayload) {
    super(payload.message || `Request failed (${status})`);
    this.name = "ApiClientError";
    this.status = status;
    this.code = payload.code || "INTERNAL_ERROR";
    this.detail = payload.detail ?? null;
  }
}

async function parseErrorResponse(res: Response): Promise<ApiClientError> {
  try {
    const body = (await res.json()) as Partial<ErrorPayload> & { detail?: unknown };
    if (typeof body.code === "string" && typeof body.message === "string") {
      return new ApiClientError(res.status, {
        code: body.code,
        message: body.message,
        detail:
          body.detail && typeof body.detail === "object"
            ? (body.detail as Record<string, unknown>)
            : null,
      });
    }
    if (typeof body.detail === "string") {
      return new ApiClientError(res.status, {
        code: "HTTP_ERROR",
        message: body.detail,
        detail: null,
      });
    }
    if (body.detail && typeof body.detail === "object") {
      const d = body.detail as Partial<ErrorPayload>;
      if (typeof d.code === "string" && typeof d.message === "string") {
        return new ApiClientError(res.status, {
          code: d.code,
          message: d.message,
          detail: d.detail ?? null,
        });
      }
    }
  } catch {
    // Non-JSON error response
  }
  return new ApiClientError(res.status, {
    code: res.status === 429 ? "RATE_LIMITED" : "HTTP_ERROR",
    message: res.statusText || `HTTP ${res.status}`,
    detail: null,
  });
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(apiUrl(path), init);
  if (!res.ok) {
    throw await parseErrorResponse(res);
  }
  return (await res.json()) as T;
}

// ---------------------------------------------------------------------------
// POST SSE Parser (Pure & Testable)
// ---------------------------------------------------------------------------

export function parseSseFrame(rawFrame: string): ChatSseEvent | null {
  const lines = rawFrame.replace(/\r\n/g, "\n").split("\n");
  let eventName = "";
  const dataLines: string[] = [];

  for (const line of lines) {
    if (!line || line.startsWith(":")) continue;
    const colonIdx = line.indexOf(":");
    const field = colonIdx === -1 ? line : line.slice(0, colonIdx);
    let value = colonIdx === -1 ? "" : line.slice(colonIdx + 1);
    if (value.startsWith(" ")) value = value.slice(1);

    if (field === "event") {
      eventName = value.trim();
    } else if (field === "data") {
      dataLines.push(value);
    }
  }

  if (!eventName || dataLines.length === 0) return null;

  const rawJson = dataLines.join("\n");
  let parsed: unknown;
  try {
    parsed = JSON.parse(rawJson);
  } catch {
    return {
      event: "error",
      data: {
        code: "SSE_PARSE_ERROR",
        message: `Failed to parse SSE payload for event "${eventName}"`,
        detail: { raw: rawJson },
      },
    };
  }

  switch (eventName) {
    case "trace":
      return { event: "trace", data: parsed as RetrievalDebugTrace };
    case "citations":
      return { event: "citations", data: parsed as CitationItem[] };
    case "delta":
      return { event: "delta", data: parsed as ChatDeltaPayload };
    case "done":
      return { event: "done", data: parsed as ChatDonePayload };
    case "error":
      return { event: "error", data: parsed as ErrorPayload };
    default:
      return null;
  }
}

export async function consumeSseStream(
  reader: ReadableStreamDefaultReader<Uint8Array>,
  onEvent: (evt: ChatSseEvent) => void,
): Promise<void> {
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  const flushFrames = () => {
    // Normalize CRLF to LF for uniform delimiter splitting
    buffer = buffer.replace(/\r\n/g, "\n");
    let delimiterIndex = buffer.indexOf("\n\n");
    while (delimiterIndex !== -1) {
      const frame = buffer.slice(0, delimiterIndex);
      buffer = buffer.slice(delimiterIndex + 2);
      if (frame.trim().length > 0) {
        const parsed = parseSseFrame(frame);
        if (parsed) onEvent(parsed);
      }
      delimiterIndex = buffer.indexOf("\n\n");
    }
  };

  while (true) {
    const { done, value } = await reader.read();
    if (done) {
      buffer += decoder.decode();
      flushFrames();
      // Handle trailing frame if stream closed without trailing blank line
      if (buffer.trim().length > 0) {
        const trailing = parseSseFrame(buffer);
        if (trailing) onEvent(trailing);
      }
      break;
    }
    buffer += decoder.decode(value, { stream: true });
    flushFrames();
  }
}

export interface StreamChatCallbacks {
  onTrace?: (trace: RetrievalDebugTrace) => void;
  onCitations?: (citations: CitationItem[]) => void;
  onDelta?: (delta: string) => void;
  onDone?: (payload: ChatDonePayload) => void;
  onError?: (error: ErrorPayload) => void;
  onEvent?: (event: ChatSseEvent) => void;
}

export interface StreamChatOptions {
  signal?: AbortSignal;
  byok?: ByokConfig | ByokHeaders;
}

export async function streamChat(
  req: ChatRequest,
  callbacks: StreamChatCallbacks,
  options?: StreamChatOptions,
): Promise<void> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    Accept: "text/event-stream",
    ...buildByokHeaders(options?.byok),
  };

  const res = await fetch(apiUrl("/api/chat/stream"), {
    method: "POST",
    headers,
    body: JSON.stringify(req),
    signal: options?.signal,
  });

  if (!res.ok) {
    const err = await parseErrorResponse(res);
    const payload: ErrorPayload = {
      code: err.code,
      message: err.message,
      detail: err.detail,
    };
    callbacks.onError?.(payload);
    throw err;
  }

  if (!res.body) {
    const payload: ErrorPayload = {
      code: "EMPTY_STREAM",
      message: "Response body stream is unavailable.",
      detail: null,
    };
    callbacks.onError?.(payload);
    throw new ApiClientError(500, payload);
  }

  const reader = res.body.getReader();
  try {
    await consumeSseStream(reader, (evt) => {
      callbacks.onEvent?.(evt);
      switch (evt.event) {
        case "trace":
          callbacks.onTrace?.(evt.data);
          break;
        case "citations":
          callbacks.onCitations?.(evt.data);
          break;
        case "delta":
          callbacks.onDelta?.(evt.data.delta);
          break;
        case "done":
          callbacks.onDone?.(evt.data);
          break;
        case "error":
          callbacks.onError?.(evt.data);
          break;
      }
    });
  } finally {
    reader.releaseLock();
  }
}

// ---------------------------------------------------------------------------
// REST API Wrappers
// ---------------------------------------------------------------------------

export function getHealth(): Promise<HealthResponse> {
  return requestJson<HealthResponse>("/api/health");
}

export function getDemoStatus(): Promise<DemoStatusResponse> {
  return requestJson<DemoStatusResponse>("/api/demo/status");
}

export function resetDemo(): Promise<{
  deleted_custom_docs: number;
  cleared_messages: number;
  preset_docs: number;
}> {
  return requestJson("/api/demo/reset", { method: "POST" });
}

export function listDocuments(): Promise<DocumentRecord[]> {
  return requestJson<DocumentRecord[]>("/api/docs");
}

export function getDocumentDetail(docId: string): Promise<DocumentDetailResponse> {
  return requestJson<DocumentDetailResponse>(`/api/docs/${encodeURIComponent(docId)}`);
}

export function uploadDocument(
  file: File,
  opts?: { chunk_size?: number; chunk_overlap?: number },
): Promise<UploadDocumentResponse> {
  const form = new FormData();
  form.append("file", file);
  if (opts?.chunk_size !== undefined) form.append("chunk_size", String(opts.chunk_size));
  if (opts?.chunk_overlap !== undefined) form.append("chunk_overlap", String(opts.chunk_overlap));

  return requestJson<UploadDocumentResponse>("/api/docs/upload", {
    method: "POST",
    body: form,
  });
}

export function previewChunksJson(req: ChunkPreviewRequest): Promise<ChunkPreviewResponse> {
  return requestJson<ChunkPreviewResponse>("/api/docs/preview-chunks", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(req),
  });
}

export function previewChunksFile(
  file: File,
  opts?: { chunk_size?: number; chunk_overlap?: number },
): Promise<ChunkPreviewResponse> {
  const form = new FormData();
  form.append("file", file);
  if (opts?.chunk_size !== undefined) form.append("chunk_size", String(opts.chunk_size));
  if (opts?.chunk_overlap !== undefined) form.append("chunk_overlap", String(opts.chunk_overlap));

  return requestJson<ChunkPreviewResponse>("/api/docs/preview-chunks", {
    method: "POST",
    body: form,
  });
}

export function deleteDocument(docId: string): Promise<{ deleted: boolean; doc_id: string }> {
  return requestJson(`/api/docs/${encodeURIComponent(docId)}`, {
    method: "DELETE",
  });
}

export function postChat(
  req: ChatRequest,
  byok?: ByokConfig | ByokHeaders,
): Promise<ChatResponse> {
  return requestJson<ChatResponse>("/api/chat", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...buildByokHeaders(byok),
    },
    body: JSON.stringify(req),
  });
}

export function getMessages(sessionId = "default", limit = 100): Promise<ChatMessageRecord[]> {
  const params = new URLSearchParams({
    session_id: sessionId,
    limit: String(limit),
  });
  return requestJson<ChatMessageRecord[]>(`/api/messages?${params.toString()}`);
}

export function clearMessages(sessionId = "default"): Promise<{ deleted: number }> {
  const params = new URLSearchParams({ session_id: sessionId });
  return requestJson(`/api/messages?${params.toString()}`, {
    method: "DELETE",
  });
}

export function runEval(req: EvalRunRequest = {}): Promise<EvalRunDetail> {
  return requestJson<EvalRunDetail>("/api/eval/run", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(req),
  });
}

export function listEvalRuns(limit = 50): Promise<EvalRunSummary[]> {
  const params = new URLSearchParams({ limit: String(limit) });
  return requestJson<EvalRunSummary[]>(`/api/eval/runs?${params.toString()}`);
}

export function getEvalRunDetail(runId: string): Promise<EvalRunDetail> {
  return requestJson<EvalRunDetail>(`/api/eval/runs/${encodeURIComponent(runId)}`);
}

export function getEvalReportUrl(runId: string, format: "md" | "html"): string {
  return apiUrl(`/api/eval/runs/${encodeURIComponent(runId)}/report?format=${format}`);
}

export async function downloadEvalReport(runId: string, format: "md" | "html"): Promise<void> {
  const res = await fetch(getEvalReportUrl(runId, format));
  if (!res.ok) {
    throw await parseErrorResponse(res);
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `eval-report-${runId.slice(0, 8)}.${format}`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

import { describe, expect, it, vi } from "vitest";
import {
  buildByokHeaders,
  clearByokConfig,
  consumeSseStream,
  loadByokConfig,
  parseSseFrame,
  saveByokConfig,
  streamChat,
} from "./client";
import type { ChatSseEvent, RetrievalDebugTrace } from "../types/api";

it("keeps BYOK credentials in memory and clears them on request", () => {
  const setItem = vi.spyOn(Storage.prototype, "setItem");
  try {
    saveByokConfig({ apiKey: " fixture-key ", baseUrl: "", model: "" });
    expect(loadByokConfig().apiKey).toBe("fixture-key");
    expect(setItem).not.toHaveBeenCalled();
    clearByokConfig();
    expect(loadByokConfig().apiKey).toBe("");
  } finally {
    clearByokConfig();
    setItem.mockRestore();
  }
});

function makeStreamFromChunks(chunks: string[]): ReadableStream<Uint8Array> {
  const encoder = new TextEncoder();
  return new ReadableStream<Uint8Array>({
    start(controller) {
      for (const c of chunks) {
        controller.enqueue(encoder.encode(c));
      }
      controller.close();
    },
  });
}

const SAMPLE_TRACE: RetrievalDebugTrace = {
  query: "ERR_RK3568_I2C_NACK_0x12",
  mode: "hybrid_rerank",
  config: {
    mode: "hybrid_rerank",
    top_k: 5,
    bm25_weight: 0.5,
    vector_weight: 0.5,
    rrf_k: 60,
    min_rerank_score: 0.22,
    doc_ids: null,
  },
  query_tokens: ["ERR_RK3568_I2C_NACK_0x12"],
  embed_model: "local_proj_384",
  reranker_model: "heuristic_cross",
  stage_timings_ms: {
    tokenize_ms: 0.4,
    bm25_ms: 1.2,
    vector_ms: 2.3,
    rrf_ms: 0.3,
    rerank_ms: 1.1,
    total_retrieval_ms: 5.3,
  },
  bm25_top_k: [],
  vector_top_k: [],
  rrf_merged: [],
  reranked_final: [],
  refused: false,
  refusal_reason: null,
};

describe("SSE parser & POST stream client", () => {
  it("parses valid SSE frames including CRLF and comments", () => {
    const frame = `: keepalive\r\nevent: delta\r\ndata: {"delta":"hello [1]"}\r\n`;
    const parsed = parseSseFrame(frame);
    expect(parsed).toEqual({ event: "delta", data: { delta: "hello [1]" } });
  });

  it("returns SSE_PARSE_ERROR for malformed JSON payload", () => {
    const parsed = parseSseFrame("event: delta\ndata: {not-json}");
    expect(parsed?.event).toBe("error");
    if (parsed?.event === "error") {
      expect(parsed.data.code).toBe("SSE_PARSE_ERROR");
    }
  });

  it("consumes chunked SSE stream split mid-frame in strict order", async () => {
    const payload = [
      `event: trace\ndata: ${JSON.stringify(SAMPLE_TRACE).slice(0, 40)}`,
      `${JSON.stringify(SAMPLE_TRACE).slice(40)}\n\nevent: cita`,
      `tions\ndata: [{"citation_index":1,"chunk_id":"c1","doc_id":"d1","doc_name":"rk3568.md","chunk_index":0,"heading_path":"I2C","page_no":null,"line_start":1,"line_end":10,"text":"ERR_RK3568_I2C_NACK_0x12","score":0.9,"matched_terms":["ERR_RK3568_I2C_NACK_0x12"]}]\n\n`,
      `event: delta\ndata: {"delta":"排查步骤"}\n\nevent: delta\ndata: {"delta":"如下 [1]"}\n\n`,
      `event: done\ndata: {"message_id":"m1","session_id":"default","refused":false,"refusal_reason":null,"model_used":"offline","llm_mode":"offline","ttft_ms":12,"total_ms":35,"token_usage":{"prompt_tokens":10,"completion_tokens":5,"total_tokens":15}}\n\n`,
    ];

    const stream = makeStreamFromChunks(payload);
    const events: ChatSseEvent[] = [];
    await consumeSseStream(stream.getReader(), (evt) => events.push(evt));

    expect(events.map((e) => e.event)).toEqual([
      "trace",
      "citations",
      "delta",
      "delta",
      "done",
    ]);
  });

  it("builds BYOK headers only for non-empty values", () => {
    expect(
      buildByokHeaders({
        apiKey: " sk-test-123 ",
        baseUrl: "https://api.deepseek.com/v1",
        model: "",
      }),
    ).toEqual({
      "X-LLM-API-Key": "sk-test-123",
      "X-LLM-BASE-URL": "https://api.deepseek.com/v1",
    });
  });

  it("sends POST /api/chat/stream with BYOK headers and invokes all callbacks", async () => {
    const sseBody = [
      `event: trace\ndata: ${JSON.stringify(SAMPLE_TRACE)}\n\n`,
      `event: citations\ndata: []\n\n`,
      `event: delta\ndata: {"delta":"OK"}\n\n`,
      `event: done\ndata: {"message_id":"m2","session_id":"default","refused":false,"refusal_reason":null,"model_used":"deepseek-chat","llm_mode":"byok","ttft_ms":20,"total_ms":50,"token_usage":{"prompt_tokens":12,"completion_tokens":3,"total_tokens":15}}\n\n`,
    ].join("");

    const fetchMock = vi.fn().mockResolvedValue(
      new Response(makeStreamFromChunks([sseBody]), {
        status: 200,
        headers: { "Content-Type": "text/event-stream" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    const onTrace = vi.fn();
    const onCitations = vi.fn();
    const onDelta = vi.fn();
    const onDone = vi.fn();
    const controller = new AbortController();

    try {
      await streamChat(
        { question: "test", session_id: "default" },
        { onTrace, onCitations, onDelta, onDone },
        {
          signal: controller.signal,
          byok: {
            apiKey: "sk-live",
            baseUrl: "https://api.deepseek.com/v1",
            model: "deepseek-chat",
          },
        },
      );

      expect(fetchMock).toHaveBeenCalledTimes(1);
      const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
      expect(url).toContain("/api/chat/stream");
      expect(init.method).toBe("POST");
      expect(init.signal).toBe(controller.signal);
      expect((init.headers as Record<string, string>)["X-LLM-API-Key"]).toBe("sk-live");
      expect((init.headers as Record<string, string>)["X-LLM-MODEL"]).toBe("deepseek-chat");

      expect(onTrace).toHaveBeenCalledTimes(1);
      expect(onCitations).toHaveBeenCalledWith([]);
      expect(onDelta).toHaveBeenCalledWith("OK");
      expect(onDone).toHaveBeenCalledTimes(1);
    } finally {
      vi.unstubAllGlobals();
    }
  });
});

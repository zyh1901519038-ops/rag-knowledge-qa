import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import App from "./App";
import type {
  DemoStatusResponse,
  DocumentRecord,
  EvalRunDetail,
  EvalRunSummary,
  HealthResponse,
} from "./types/api";

const MOCK_HEALTH: HealthResponse = {
  status: "ok",
  version: "2.0.0",
  document_count: 3,
  chunk_count: 42,
  embed_model: "local_proj_384",
  reranker_model: "heuristic_cross",
  llm_configured: false,
  public_demo_mode: true,
};

const MOCK_DEMO: DemoStatusResponse = {
  public_demo_mode: true,
  llm_mode: "offline",
  byok_supported: true,
  daily_token_budget: 200000,
  daily_tokens_used: 12000,
  budget_exhausted: false,
  max_upload_bytes: 2 * 1024 * 1024,
  max_chunks_per_doc: 200,
  max_custom_docs: 15,
  current_custom_docs: 1,
  preset_docs_readonly: true,
  rate_limits_per_hour: { chat: 20, upload: 5, eval: 3 },
  notice: "公网免费体验环境 · 已预置 3 套技术文档",
};

const MOCK_DOCS: DocumentRecord[] = [
  {
    id: "doc-preset-1",
    name: "rk3568-linux-driver-troubleshooting.md",
    file_type: ".md",
    size_bytes: 8420,
    chunk_count: 14,
    is_preset: true,
    chunk_size: 450,
    chunk_overlap: 80,
    embed_model: "local_proj_384",
    created_at: "2026-12-02T10:00:00Z",
  },
];

const MOCK_EVAL_SUMMARY: EvalRunSummary = {
  run_id: "run-001",
  run_name: "baseline-4-modes",
  created_at: "2026-12-02T10:05:00Z",
  status: "completed",
  dataset_size: 24,
  modes: ["vector_only", "bm25_only", "hybrid_rrf", "hybrid_rerank"],
  embed_model: "local_proj_384",
  reranker_model: "heuristic_cross",
  duration_ms: 420,
  metrics_by_mode: [
    {
      mode: "vector_only",
      total_cases: 24,
      recall_at_3: 0.62,
      recall_at_5: 0.71,
      mrr: 0.54,
      refusal_accuracy: 0.83,
      citation_faithfulness: 0.78,
      p50_latency_ms: 4.1,
      p95_latency_ms: 7.2,
      bad_case_count: 6,
    },
    {
      mode: "hybrid_rerank",
      total_cases: 24,
      recall_at_3: 0.96,
      recall_at_5: 1.0,
      mrr: 0.91,
      refusal_accuracy: 1.0,
      citation_faithfulness: 0.95,
      p50_latency_ms: 6.8,
      p95_latency_ms: 11.4,
      bad_case_count: 1,
    },
  ],
};

const MOCK_EVAL_DETAIL: EvalRunDetail = {
  summary: MOCK_EVAL_SUMMARY,
  case_results: [
    {
      case_id: "CASE-01",
      category: "exact_code",
      mode: "hybrid_rerank",
      question: "ERR_RK3568_I2C_NACK_0x12 报错怎么排查？",
      should_refuse: false,
      actual_refused: false,
      refusal_correct: true,
      recall_at_3: 1.0,
      recall_at_5: 1.0,
      mrr: 1.0,
      citation_faithfulness: 0.95,
      latency_ms: 6.5,
      top_chunk_ids: ["c1"],
      top_doc_names: ["rk3568-linux-driver-troubleshooting.md"],
      matched_keywords: ["ERR_RK3568_I2C_NACK_0x12"],
      answer_preview: "请检查 I2C 上拉电阻 [1]。",
      is_bad_case: false,
      failure_reason: null,
    },
  ],
};

describe("App smoke tests across 3 workbenches", () => {
  beforeEach(() => {
    window.HTMLElement.prototype.scrollIntoView = vi.fn();
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        const json = (data: unknown) =>
          new Response(JSON.stringify(data), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });

        if (url.endsWith("/api/health")) return json(MOCK_HEALTH);
        if (url.endsWith("/api/demo/status")) return json(MOCK_DEMO);
        if (url.endsWith("/api/docs")) return json(MOCK_DOCS);
        if (url.includes("/api/messages")) return json([]);
        if (url.includes("/api/eval/runs/run-001")) return json(MOCK_EVAL_DETAIL);
        if (url.includes("/api/eval/runs")) return json([MOCK_EVAL_SUMMARY]);
        return json({});
      }),
    );
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("renders DemoBanner, switches across all 3 workbenches, and opens BYOK modal", async () => {
    render(<App />);

    // Demo banner & Chat workbench default
    await waitFor(() => {
      expect(screen.getByTestId("public-demo-banner")).toBeTruthy();
    });
    expect(screen.getByTestId("trace-xray-panel")).toBeTruthy();

    // Switch to Knowledge Base page
    fireEvent.click(screen.getByRole("tab", { name: /知识库与切分预览/ }));
    await waitFor(() => {
      expect(screen.getByTestId("preset-badge-doc-preset-1")).toBeTruthy();
    });
    expect(screen.getByTestId("chunk-boundary-visualizer")).toBeTruthy();

    // Switch to Eval Dashboard page
    fireEvent.click(screen.getByRole("tab", { name: /Eval 评测看板/ }));
    await waitFor(() => {
      expect(screen.getByTestId("eval-quality-svg")).toBeTruthy();
    });
    expect(screen.getByTestId("strategy-card-hybrid_rerank")).toBeTruthy();

    // Open BYOK modal
    fireEvent.click(screen.getByTitle("配置 BYOK 自定义 LLM API Key"));
    expect(screen.getByText("BYOK 自定义大模型配置")).toBeTruthy();
  });
});

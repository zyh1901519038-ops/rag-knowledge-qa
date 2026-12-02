import { afterEach, describe, expect, it } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { TraceXRayPanel } from "./TraceXRayPanel";
import type { RetrievalDebugTrace, ScoredChunk } from "../types/api";

afterEach(() => {
  cleanup();
});

function makeChunk(overrides: Partial<ScoredChunk>): ScoredChunk {
  return {
    chunk_id: "c1",
    doc_id: "d1",
    doc_name: "rk3568.md",
    chunk_index: 0,
    heading_path: "3. I2C > 3.2 NACK",
    page_no: null,
    line_start: 10,
    line_end: 25,
    text: "ERR_RK3568_I2C_NACK_0x12 排查指南",
    rank: 1,
    score: 0.92,
    bm25_score: 12.4,
    vector_score: 0.71,
    rrf_score: 0.032,
    rerank_score: 0.92,
    bm25_rank: 1,
    vector_rank: 4,
    rrf_rank: 4,
    rank_delta: 3,
    matched_terms: ["ERR_RK3568_I2C_NACK_0x12"],
    score_breakdown: {
      exact_match: 0.95,
      term_coverage: 0.88,
      dual_hit_bonus: 0.5,
    },
    ...overrides,
  };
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
  query_tokens: ["ERR_RK3568_I2C_NACK_0x12", "排查"],
  embed_model: "local_proj_384",
  reranker_model: "heuristic_cross",
  stage_timings_ms: {
    tokenize_ms: 0.5,
    bm25_ms: 1.8,
    vector_ms: 2.9,
    rrf_ms: 0.4,
    rerank_ms: 1.5,
    total_retrieval_ms: 7.1,
  },
  bm25_top_k: [makeChunk({ chunk_id: "bm25-1", rank: 1, rank_delta: null })],
  vector_top_k: [makeChunk({ chunk_id: "vec-1", rank: 1, rank_delta: null })],
  rrf_merged: [makeChunk({ chunk_id: "rrf-1", rank: 1, rank_delta: 0 })],
  reranked_final: [
    makeChunk({ chunk_id: "rerank-up", rank: 1, rank_delta: 3 }),
    makeChunk({ chunk_id: "rerank-down", rank: 2, rank_delta: -1 }),
  ],
  refused: false,
  refusal_reason: null,
};

describe("TraceXRayPanel", () => {
  it("renders empty placeholder when trace is null", () => {
    render(<TraceXRayPanel trace={null} />);
    expect(screen.getByTestId("trace-xray-panel").textContent).toContain(
      "检索链路 X 光透视面板",
    );
  });

  it("displays stage timings, rank delta badges (↑+3 / ↓-1), score breakdown and tab switching", () => {
    render(<TraceXRayPanel trace={SAMPLE_TRACE} />);

    expect(screen.getByTestId("stage-timings").textContent).toContain("1.8ms");
    expect(screen.getByTestId("rank-delta-rerank-up").textContent).toContain("↑+3");
    expect(screen.getByTestId("rank-delta-rerank-down").textContent).toContain("↓-1");
    expect(screen.getByTestId("score-breakdown-rerank-up").textContent).toContain(
      "exact_match",
    );

    // Switch to BM25 tab
    fireEvent.click(screen.getByTestId("trace-tab-bm25"));
    expect(screen.getByTestId("trace-chunk-bm25-1")).toBeTruthy();

    // Switch to Vector tab
    fireEvent.click(screen.getByTestId("trace-tab-vector"));
    expect(screen.getByTestId("trace-chunk-vec-1")).toBeTruthy();
  });

  it("displays refusal banner when trace.refused is true", () => {
    render(
      <TraceXRayPanel
        trace={{
          ...SAMPLE_TRACE,
          refused: true,
          refusal_reason: "top1_score_below_threshold",
        }}
      />,
    );
    const banner = screen.getByTestId("trace-refusal-banner");
    expect(banner.textContent).toContain("低置信度拒答门控已触发");
    expect(banner.textContent).toContain("top1_score_below_threshold");
  });
});

import React, { useMemo, useState } from "react";
import {
  Activity,
  AlertOctagon,
  ArrowDown,
  ArrowUp,
  Clock,
  Cpu,
  FileText,
  Layers,
  Minus,
  Sparkles,
} from "lucide-react";
import type { RetrievalDebugTrace, ScoredChunk } from "../types/api";
import { highlightMatchedTerms } from "./CitationHighlighter";

type TraceStageTab = "rerank" | "rrf" | "bm25" | "vector";

interface TraceXRayPanelProps {
  trace: RetrievalDebugTrace | null;
  streaming?: boolean;
  highlightedChunkId?: string | null;
}

const STAGE_META: {
  id: TraceStageTab;
  label: string;
  short: string;
}[] = [
  { id: "rerank", label: "Rerank 终排", short: "Rerank" },
  { id: "rrf", label: "RRF 融合", short: "RRF" },
  { id: "bm25", label: "BM25 Top-K", short: "BM25" },
  { id: "vector", label: "Vector Top-K", short: "Vector" },
];

export function formatRankDelta(delta: number | null): {
  label: string;
  tone: "up" | "down" | "flat";
} | null {
  if (delta === null || delta === undefined) return null;
  if (delta > 0) return { label: `↑+${delta}`, tone: "up" };
  if (delta < 0) return { label: `↓${delta}`, tone: "down" };
  return { label: "=0", tone: "flat" };
}

export const TraceXRayPanel: React.FC<TraceXRayPanelProps> = ({
  trace,
  streaming = false,
  highlightedChunkId = null,
}) => {
  const [stageTab, setStageTab] = useState<TraceStageTab>("rerank");

  const activeItems: ScoredChunk[] = useMemo(() => {
    if (!trace) return [];
    switch (stageTab) {
      case "rerank":
        return trace.reranked_final;
      case "rrf":
        return trace.rrf_merged;
      case "bm25":
        return trace.bm25_top_k;
      case "vector":
        return trace.vector_top_k;
    }
  }, [trace, stageTab]);

  if (!trace) {
    return (
      <aside
        data-testid="trace-xray-panel"
        className="flex h-full flex-col items-center justify-center rounded-lg border border-dashed border-zinc-200 bg-white p-6 text-center dark:border-zinc-800 dark:bg-[#111113]"
      >
        <div className="flex h-10 w-10 items-center justify-center rounded-lg border border-zinc-200 bg-zinc-50 text-zinc-500 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400">
          <Activity className="h-4 w-4" />
        </div>
        <h3 className="mt-3 text-xs font-semibold text-zinc-900 dark:text-zinc-100">
          检索链路 X 光透视面板
        </h3>
        <p className="mt-1.5 max-w-[260px] text-[11.5px] leading-relaxed text-zinc-500 dark:text-zinc-400">
          发送任意问题后，这里将实时呈现 BM25、Vector、RRF 融合与 Rerank 终排的各阶段耗时、排名跃升与重排特征分拆。
        </p>
      </aside>
    );
  }

  const timings = trace.stage_timings_ms;
  const timingRows = [
    { key: "tokenize", label: "分词", ms: timings.tokenize_ms, color: "bg-zinc-400 dark:bg-zinc-500" },
    { key: "bm25", label: "BM25", ms: timings.bm25_ms, color: "bg-amber-500/85" },
    { key: "vector", label: "Vector", ms: timings.vector_ms, color: "bg-indigo-400/85" },
    { key: "rrf", label: "RRF", ms: timings.rrf_ms, color: "bg-indigo-600/90" },
    { key: "rerank", label: "Rerank", ms: timings.rerank_ms, color: "bg-emerald-500/85" },
  ];
  const maxStageMs = Math.max(0.1, ...timingRows.map((r) => r.ms));

  const stageCounts: Record<TraceStageTab, number> = {
    rerank: trace.reranked_final.length,
    rrf: trace.rrf_merged.length,
    bm25: trace.bm25_top_k.length,
    vector: trace.vector_top_k.length,
  };

  return (
    <aside
      data-testid="trace-xray-panel"
      className="flex h-full flex-col overflow-hidden rounded-lg border border-zinc-200/90 bg-white dark:border-zinc-800/90 dark:bg-[#111113]"
    >
      {/* Header */}
      <div className="border-b border-zinc-200/80 px-4 py-3 dark:border-zinc-800/80">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Activity className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400" />
            <h3 className="text-[11px] font-semibold uppercase tracking-wider text-zinc-900 dark:text-zinc-100">
              检索链路 X 光透视
            </h3>
            {streaming && (
              <span className="inline-flex items-center gap-1 rounded border border-indigo-500/30 bg-indigo-500/10 px-1.5 py-0.5 font-mono text-[10px] font-medium text-indigo-600 dark:text-indigo-300">
                <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-indigo-500" />
                LIVE
              </span>
            )}
          </div>
          <span className="inline-flex items-center gap-1 rounded border border-zinc-200 bg-zinc-50 px-2 py-0.5 font-mono text-[11px] font-medium text-zinc-700 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-300">
            <Clock className="h-3 w-3 text-zinc-400" />
            {timings.total_retrieval_ms.toFixed(1)} ms
          </span>
        </div>

        {/* Mode & Models */}
        <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[10.5px]">
          <span className="rounded border border-indigo-500/25 bg-indigo-500/10 px-1.5 py-0.5 font-mono font-medium text-indigo-700 dark:text-indigo-300">
            {trace.mode}
          </span>
          <span className="inline-flex items-center gap-1 rounded border border-zinc-200/80 bg-zinc-50 px-1.5 py-0.5 font-mono text-zinc-600 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400">
            <Cpu className="h-2.5 w-2.5 text-zinc-400" />
            {trace.embed_model}
          </span>
          <span className="inline-flex items-center gap-1 rounded border border-zinc-200/80 bg-zinc-50 px-1.5 py-0.5 font-mono text-zinc-600 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400">
            <Sparkles className="h-2.5 w-2.5 text-zinc-400" />
            {trace.reranker_model}
          </span>
        </div>

        {/* Refusal Banner */}
        {trace.refused && (
          <div
            data-testid="trace-refusal-banner"
            className="mt-2.5 flex items-start gap-2 rounded-md border border-rose-500/30 bg-rose-500/10 px-2.5 py-2 text-[11px] text-rose-700 dark:text-rose-300"
          >
            <AlertOctagon className="mt-0.5 h-3.5 w-3.5 shrink-0 text-rose-500" />
            <div>
              <span className="font-semibold">低置信度拒答门控已触发</span>
              {trace.refusal_reason && (
                <span className="ml-1 font-mono opacity-80">({trace.refusal_reason})</span>
              )}
            </div>
          </div>
        )}

        {/* Stage Timings Waterfall */}
        <div className="mt-3 space-y-1.5" data-testid="stage-timings">
          {timingRows.map((row) => {
            const pct = Math.max(4, Math.min(100, (row.ms / maxStageMs) * 100));
            return (
              <div
                key={row.key}
                className="grid grid-cols-[44px_1fr_48px] items-center gap-2 text-[11px]"
              >
                <span className="font-mono text-[10.5px] text-zinc-500 dark:text-zinc-400">
                  {row.label}
                </span>
                <div className="h-1.5 overflow-hidden rounded-full bg-zinc-100 dark:bg-zinc-800/90">
                  <div
                    className={`h-full rounded-full transition-all ${row.color}`}
                    style={{ width: `${pct}%` }}
                  />
                </div>
                <span className="text-right font-mono text-[10.5px] text-zinc-700 dark:text-zinc-300">
                  {row.ms.toFixed(1)}ms
                </span>
              </div>
            );
          })}
        </div>

        {/* Query Tokens */}
        {trace.query_tokens.length > 0 && (
          <div className="mt-2.5 flex flex-wrap items-center gap-1 border-t border-zinc-100 pt-2 dark:border-zinc-800/70">
            <span className="font-mono text-[10px] uppercase tracking-wider text-zinc-400">
              Tokens:
            </span>
            {trace.query_tokens.slice(0, 12).map((tok, i) => (
              <span
                key={`${tok}-${i}`}
                className="rounded border border-zinc-200/80 bg-zinc-50 px-1.5 py-0.5 font-mono text-[10px] text-zinc-700 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-300"
              >
                {tok}
              </span>
            ))}
            {trace.query_tokens.length > 12 && (
              <span className="font-mono text-[10px] text-zinc-400">
                +{trace.query_tokens.length - 12}
              </span>
            )}
          </div>
        )}
      </div>

      {/* Stage Tabs */}
      <div className="grid grid-cols-4 gap-1 border-b border-zinc-200/80 bg-zinc-50/70 p-1.5 dark:border-zinc-800/80 dark:bg-[#09090B]/60">
        {STAGE_META.map((tab) => {
          const active = stageTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              data-testid={`trace-tab-${tab.id}`}
              onClick={() => setStageTab(tab.id)}
              className={`rounded-md px-1.5 py-1 text-[11px] font-medium transition-all ${
                active
                  ? "bg-white text-zinc-900 shadow-[0_1px_2px_rgba(0,0,0,0.05)] ring-1 ring-zinc-200/80 dark:bg-zinc-800 dark:text-zinc-100 dark:ring-zinc-700/80"
                  : "text-zinc-500 hover:text-zinc-800 dark:text-zinc-400 dark:hover:text-zinc-200"
              }`}
            >
              <div>{tab.short}</div>
              <div className="font-mono text-[10px] text-zinc-400 dark:text-zinc-500">
                {stageCounts[tab.id]}
              </div>
            </button>
          );
        })}
      </div>

      {/* Scored Chunks List */}
      <div className="flex-1 overflow-y-auto p-3 space-y-2.5">
        {activeItems.length === 0 ? (
          <div className="py-10 text-center text-xs text-zinc-400">
            当前阶段无候选分块
          </div>
        ) : (
          activeItems.map((chunk) => {
            const delta = formatRankDelta(chunk.rank_delta);
            const breakdownEntries = Object.entries(chunk.score_breakdown ?? {});
            const isHighlighted = highlightedChunkId === chunk.chunk_id;

            return (
              <div
                key={`${stageTab}-${chunk.chunk_id}-${chunk.rank}`}
                data-testid={`trace-chunk-${chunk.chunk_id}`}
                className={`rounded-md border p-2.5 text-xs transition-colors ${
                  isHighlighted
                    ? "border-indigo-500 bg-indigo-500/5 ring-1 ring-indigo-500/30 dark:border-indigo-400/70 dark:bg-indigo-500/10"
                    : "border-zinc-200/80 bg-zinc-50/50 dark:border-zinc-800/90 dark:bg-[#09090B]/60"
                }`}
              >
                {/* Top row: Rank + Delta + Score */}
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5 min-w-0">
                    <span className="inline-flex h-5 min-w-[22px] items-center justify-center rounded bg-zinc-900 px-1 font-mono text-[10.5px] font-semibold text-white dark:bg-zinc-100 dark:text-zinc-950">
                      #{chunk.rank}
                    </span>

                    {delta && (
                      <span
                        data-testid={`rank-delta-${chunk.chunk_id}`}
                        className={`inline-flex items-center gap-0.5 rounded px-1.5 py-0.5 font-mono text-[10px] font-semibold ${
                          delta.tone === "up"
                            ? "border border-emerald-500/25 bg-emerald-500/10 text-emerald-700 dark:text-emerald-400"
                            : delta.tone === "down"
                              ? "border border-rose-500/25 bg-rose-500/10 text-rose-700 dark:text-rose-400"
                              : "border border-zinc-200 bg-zinc-100 text-zinc-500 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400"
                        }`}
                      >
                        {delta.tone === "up" && <ArrowUp className="h-2.5 w-2.5" />}
                        {delta.tone === "down" && <ArrowDown className="h-2.5 w-2.5" />}
                        {delta.tone === "flat" && <Minus className="h-2.5 w-2.5" />}
                        {delta.label}
                      </span>
                    )}

                    <span className="inline-flex items-center gap-1 truncate font-mono text-[11px] font-medium text-zinc-800 dark:text-zinc-200">
                      <FileText className="h-3 w-3 shrink-0 text-zinc-400" />
                      <span className="truncate">{chunk.doc_name}</span>
                    </span>
                  </div>

                  <span className="shrink-0 rounded border border-indigo-500/25 bg-indigo-500/10 px-1.5 py-0.5 font-mono text-[11px] font-semibold text-indigo-700 dark:text-indigo-300">
                    {chunk.score.toFixed(3)}
                  </span>
                </div>

                {/* Heading & Source ranks */}
                <div className="mt-1.5 flex flex-wrap items-center justify-between gap-1.5 text-[10.5px] text-zinc-500 dark:text-zinc-400">
                  {chunk.heading_path && (
                    <span className="inline-flex items-center gap-1 truncate max-w-full">
                      <Layers className="h-2.5 w-2.5 shrink-0 text-zinc-400" />
                      <span className="truncate">{chunk.heading_path}</span>
                    </span>
                  )}
                  <span className="font-mono text-[10px] text-zinc-400 dark:text-zinc-500">
                    {chunk.bm25_rank !== null ? `BM25:#${chunk.bm25_rank} ` : ""}
                    {chunk.vector_rank !== null ? `Vec:#${chunk.vector_rank} ` : ""}
                    {chunk.rrf_rank !== null ? `RRF:#${chunk.rrf_rank}` : ""}
                  </span>
                </div>

                {/* Score Breakdown Bars */}
                {breakdownEntries.length > 0 && (
                  <div
                    data-testid={`score-breakdown-${chunk.chunk_id}`}
                    className="mt-2 space-y-1 rounded border border-zinc-200/70 bg-white p-2 dark:border-zinc-800/80 dark:bg-zinc-900/60"
                  >
                    <div className="text-[10px] font-medium uppercase tracking-wider text-zinc-400">
                      重排特征分拆
                    </div>
                    {breakdownEntries.map(([feature, val]) => {
                      const clamped = Math.max(0, Math.min(1, Number(val) || 0));
                      return (
                        <div
                          key={feature}
                          className="grid grid-cols-[92px_1fr_36px] items-center gap-1.5 text-[10px]"
                        >
                          <span className="truncate font-mono text-zinc-600 dark:text-zinc-400">
                            {feature}
                          </span>
                          <div className="h-1.5 overflow-hidden rounded-full bg-zinc-100 dark:bg-zinc-800">
                            <div
                              className="h-full rounded-full bg-indigo-500/85 dark:bg-indigo-400/85"
                              style={{ width: `${Math.round(clamped * 100)}%` }}
                            />
                          </div>
                          <span className="text-right font-mono text-zinc-700 dark:text-zinc-300">
                            {Number(val).toFixed(2)}
                          </span>
                        </div>
                      );
                    })}
                  </div>
                )}

                {/* Snippet with matched_terms highlighted */}
                <p className="mt-2 line-clamp-3 font-mono text-[11px] leading-relaxed text-zinc-600 dark:text-zinc-300">
                  {highlightMatchedTerms(chunk.text, chunk.matched_terms)}
                </p>
              </div>
            );
          })
        )}
      </div>
    </aside>
  );
};

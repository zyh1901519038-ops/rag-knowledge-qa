import React, { useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  AlertTriangle,
  BarChart3,
  CheckCircle2,
  Clock,
  Download,
  FileCode,
  FileText,
  Filter,
  Play,
  RefreshCw,
  Trophy,
  X,
} from "lucide-react";
import {
  ApiClientError,
  downloadEvalReport,
  getEvalRunDetail,
  listEvalRuns,
  runEval,
} from "../api/client";
import type {
  EvalCaseResult,
  EvalCategory,
  EvalRunDetail,
  EvalRunSummary,
  RetrievalMode,
  StrategyMetrics,
} from "../types/api";

const MODE_LABELS: Record<RetrievalMode, string> = {
  vector_only: "Vector Only",
  bm25_only: "BM25 Only",
  hybrid_rrf: "Hybrid RRF",
  hybrid_rerank: "Hybrid + Rerank",
};

const MODE_COLORS: Record<RetrievalMode, string> = {
  vector_only: "#71717a",
  bm25_only: "#d97706",
  hybrid_rrf: "#6366f1",
  hybrid_rerank: "#10b981",
};

const CATEGORY_LABELS: Record<EvalCategory, string> = {
  exact_code: "错误码/符号",
  semantic_paraphrase: "语义改写",
  cross_section: "跨段落综合",
  refusal: "拒答防幻觉",
};

function pct(v: number): string {
  return `${(v * 100).toFixed(1)}%`;
}

/**
 * Native zero-CDN grouped SVG bar chart for 4-strategy quality metrics (0..100%).
 */
const QualityComparisonSvgChart: React.FC<{ metrics: StrategyMetrics[] }> = ({ metrics }) => {
  const groups: { key: keyof StrategyMetrics; label: string }[] = [
    { key: "recall_at_3", label: "Recall@3" },
    { key: "mrr", label: "MRR" },
    { key: "refusal_accuracy", label: "拒答准确率" },
    { key: "citation_faithfulness", label: "引用忠实度" },
  ];

  const width = 680;
  const height = 248;
  const pad = { top: 24, right: 20, bottom: 40, left: 44 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;
  const groupW = plotW / groups.length;
  const barGap = 6;
  const nBars = Math.max(1, metrics.length);
  const barW = Math.min(26, (groupW - 28 - barGap * (nBars - 1)) / nBars);

  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      className="w-full h-auto"
      role="img"
      aria-label="4策略核心指标对比柱状图"
      data-testid="eval-quality-svg"
    >
      {/* Y-axis gridlines */}
      {[0, 0.25, 0.5, 0.75, 1].map((tick) => {
        const y = pad.top + plotH * (1 - tick);
        return (
          <g key={tick}>
            <line
              x1={pad.left}
              y1={y}
              x2={width - pad.right}
              y2={y}
              stroke="currentColor"
              strokeOpacity={tick === 0 ? 0.16 : 0.08}
              strokeDasharray={tick === 0 ? undefined : "3 3"}
            />
            <text
              x={pad.left - 8}
              y={y + 3.5}
              textAnchor="end"
              className="fill-zinc-400 text-[10px] font-mono"
            >
              {Math.round(tick * 100)}%
            </text>
          </g>
        );
      })}

      {/* Grouped bars */}
      {groups.map((g, gi) => {
        const groupStart =
          pad.left + gi * groupW + (groupW - (nBars * barW + (nBars - 1) * barGap)) / 2;

        return (
          <g key={g.key}>
            {metrics.map((m, mi) => {
              const raw = Number(m[g.key]) || 0;
              const val = Math.max(0, Math.min(1, raw));
              const h = Math.max(2, val * plotH);
              const x = groupStart + mi * (barW + barGap);
              const y = pad.top + plotH - h;
              const color = MODE_COLORS[m.mode] ?? "#6366f1";

              return (
                <g key={`${g.key}-${m.mode}`}>
                  <rect x={x} y={y} width={barW} height={h} rx={2.5} fill={color} opacity={0.9}>
                    <title>
                      {MODE_LABELS[m.mode]} · {g.label}: {pct(val)}
                    </title>
                  </rect>
                  <text
                    x={x + barW / 2}
                    y={y - 5}
                    textAnchor="middle"
                    className="fill-zinc-600 dark:fill-zinc-400 text-[9px] font-mono font-medium"
                  >
                    {Math.round(val * 100)}
                  </text>
                </g>
              );
            })}
            <text
              x={pad.left + gi * groupW + groupW / 2}
              y={height - 14}
              textAnchor="middle"
              className="fill-zinc-600 dark:fill-zinc-300 text-[11px] font-medium"
            >
              {g.label}
            </text>
          </g>
        );
      })}
    </svg>
  );
};

/**
 * Native SVG horizontal latency bar chart (P50 & P95 ms).
 */
const LatencySvgChart: React.FC<{ metrics: StrategyMetrics[] }> = ({ metrics }) => {
  const maxMs = Math.max(10, ...metrics.map((m) => Math.max(m.p95_latency_ms, m.p50_latency_ms)));
  const width = 420;
  const rowH = 48;
  const height = Math.max(120, metrics.length * rowH + 28);
  const labelW = 112;
  const rightPad = 64;
  const barAreaW = width - labelW - rightPad;

  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      className="w-full h-auto"
      role="img"
      aria-label="各策略 P50 与 P95 延迟对比图"
      data-testid="eval-latency-svg"
    >
      {metrics.map((m, idx) => {
        const yBase = 14 + idx * rowH;
        const p50W = Math.max(3, (m.p50_latency_ms / maxMs) * barAreaW);
        const p95W = Math.max(3, (m.p95_latency_ms / maxMs) * barAreaW);
        const color = MODE_COLORS[m.mode] ?? "#6366f1";

        return (
          <g key={m.mode}>
            <text
              x={labelW - 10}
              y={yBase + 18}
              textAnchor="end"
              className="fill-zinc-700 dark:fill-zinc-300 text-[11px] font-mono font-medium"
            >
              {MODE_LABELS[m.mode]}
            </text>
            {/* P95 bar */}
            <rect x={labelW} y={yBase + 4} width={p95W} height={10} rx={2} fill={color} opacity={0.9} />
            <text
              x={labelW + p95W + 6}
              y={yBase + 12.5}
              className="fill-zinc-700 dark:fill-zinc-300 text-[10px] font-mono"
            >
              P95 {m.p95_latency_ms.toFixed(1)}ms
            </text>
            {/* P50 bar */}
            <rect
              x={labelW}
              y={yBase + 18}
              width={p50W}
              height={8}
              rx={2}
              fill={color}
              opacity={0.4}
            />
            <text
              x={labelW + p50W + 6}
              y={yBase + 25.5}
              className="fill-zinc-400 text-[9.5px] font-mono"
            >
              P50 {m.p50_latency_ms.toFixed(1)}ms
            </text>
          </g>
        );
      })}
    </svg>
  );
};

export const EvalDashboard: React.FC = () => {
  const [runs, setRuns] = useState<EvalRunSummary[]>([]);
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);
  const [detail, setDetail] = useState<EvalRunDetail | null>(null);

  const [loadingRuns, setLoadingRuns] = useState(false);
  const [runningEval, setRunningEval] = useState(false);
  const [downloading, setDownloading] = useState<"md" | "html" | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Table filters
  const [categoryFilter, setCategoryFilter] = useState<EvalCategory | "all">("all");
  const [modeFilter, setModeFilter] = useState<RetrievalMode | "all">("all");
  const [badCasesOnly, setBadCasesOnly] = useState(false);

  // Bad-case / Case Inspector Drawer
  const [inspectedCaseId, setInspectedCaseId] = useState<string | null>(null);

  const fetchRunsAndSelect = async (preferredRunId?: string) => {
    setLoadingRuns(true);
    setError(null);
    try {
      const list = await listEvalRuns(50);
      setRuns(list);
      const targetId = preferredRunId ?? selectedRunId ?? list[0]?.run_id ?? null;
      if (targetId) {
        setSelectedRunId(targetId);
        const runDetail = await getEvalRunDetail(targetId);
        setDetail(runDetail);
      } else {
        setDetail(null);
      }
    } catch (err) {
      setError(
        err instanceof ApiClientError ? `[${err.code}] ${err.message}` : "加载评测历史失败",
      );
    } finally {
      setLoadingRuns(false);
    }
  };

  useEffect(() => {
    fetchRunsAndSelect();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleSelectRun = async (runId: string) => {
    setSelectedRunId(runId);
    setError(null);
    setInspectedCaseId(null);
    try {
      const runDetail = await getEvalRunDetail(runId);
      setDetail(runDetail);
    } catch (err) {
      setError(
        err instanceof ApiClientError ? `[${err.code}] ${err.message}` : "加载评测详情失败",
      );
    }
  };

  const handleRunEval = async () => {
    setRunningEval(true);
    setError(null);
    try {
      const res = await runEval({
        modes: ["vector_only", "bm25_only", "hybrid_rrf", "hybrid_rerank"],
        top_k: 5,
      });
      setDetail(res);
      setSelectedRunId(res.summary.run_id);
      const updated = await listEvalRuns(50);
      setRuns(updated);
    } catch (err) {
      setError(
        err instanceof ApiClientError ? `[${err.code}] ${err.message}` : "运行评测失败",
      );
    } finally {
      setRunningEval(false);
    }
  };

  const handleExport = async (format: "md" | "html") => {
    if (!detail) return;
    setDownloading(format);
    setError(null);
    try {
      await downloadEvalReport(detail.summary.run_id, format);
    } catch (err) {
      setError(
        err instanceof ApiClientError ? `[${err.code}] ${err.message}` : "导出报告失败",
      );
    } finally {
      setDownloading(null);
    }
  };

  const metrics = detail?.summary.metrics_by_mode ?? [];
  const bestMode = useMemo(() => {
    if (metrics.length === 0) return null;
    return [...metrics].sort(
      (a, b) =>
        b.recall_at_3 +
        b.mrr +
        b.refusal_accuracy -
        (a.recall_at_3 + a.mrr + a.refusal_accuracy),
    )[0]?.mode;
  }, [metrics]);

  const filteredCases = useMemo(() => {
    const list = detail?.case_results ?? [];
    return list.filter((c) => {
      if (categoryFilter !== "all" && c.category !== categoryFilter) return false;
      if (modeFilter !== "all" && c.mode !== modeFilter) return false;
      if (badCasesOnly && !c.is_bad_case) return false;
      return true;
    });
  }, [detail, categoryFilter, modeFilter, badCasesOnly]);

  const inspectedComparison: EvalCaseResult[] = useMemo(() => {
    if (!inspectedCaseId || !detail) return [];
    return detail.case_results.filter((c) => c.case_id === inspectedCaseId);
  }, [inspectedCaseId, detail]);

  return (
    <div className="mx-auto max-w-[1600px] px-5 py-4 space-y-4">
      {/* Control Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-zinc-200/90 bg-white px-4 py-3 dark:border-zinc-800/90 dark:bg-[#111113]">
        <div className="flex items-center gap-3">
          <div className="flex h-8 w-8 items-center justify-center rounded-md border border-zinc-200 bg-zinc-50 text-indigo-600 dark:border-zinc-800 dark:bg-zinc-900 dark:text-indigo-400">
            <BarChart3 className="h-4 w-4" />
          </div>
          <div>
            <h1 className="text-sm font-semibold tracking-tight text-zinc-900 dark:text-zinc-100">
              自动化 Eval 4 策略评测对比看板
            </h1>
            <p className="mt-0.5 text-[11.5px] text-zinc-500 dark:text-zinc-400">
              Vector-only vs BM25-only vs Hybrid RRF vs Hybrid + Rerank · Recall@3 / MRR / 拒答率 / 引用忠实度
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {/* Historical Run Selector */}
          <select
            aria-label="选择历史评测记录"
            value={selectedRunId ?? ""}
            onChange={(e) => e.target.value && handleSelectRun(e.target.value)}
            disabled={runs.length === 0}
            className="rounded-md border border-zinc-200 bg-white px-2.5 py-1.5 font-mono text-xs text-zinc-800 focus:border-indigo-500 focus:outline-none dark:border-zinc-800 dark:bg-[#09090B] dark:text-zinc-200"
          >
            {runs.length === 0 ? (
              <option value="">暂无历史 Run</option>
            ) : (
              runs.map((r) => (
                <option key={r.run_id} value={r.run_id}>
                  {r.run_name || r.run_id.slice(0, 8)} · {r.dataset_size}题 ·{" "}
                  {new Date(r.created_at).toLocaleString()}
                </option>
              ))
            )}
          </select>

          <button
            type="button"
            onClick={handleRunEval}
            disabled={runningEval}
            data-testid="run-eval-btn"
            className="inline-flex items-center gap-1.5 rounded-md bg-indigo-600 px-3.5 py-1.5 text-xs font-medium text-white transition-colors hover:bg-indigo-500 disabled:opacity-50"
          >
            {runningEval ? (
              <RefreshCw className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Play className="h-3.5 w-3.5 fill-current" />
            )}
            {runningEval ? "正在执行 4 策略评测…" : "一键运行 4 策略评测"}
          </button>

          {detail && (
            <>
              <button
                type="button"
                onClick={() => handleExport("md")}
                disabled={downloading !== null}
                className="inline-flex items-center gap-1.5 rounded-md border border-zinc-200 bg-white px-3 py-1.5 text-xs font-medium text-zinc-700 transition-colors hover:bg-zinc-50 disabled:opacity-50 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-300 dark:hover:bg-zinc-800"
              >
                <FileText className="h-3.5 w-3.5" />
                {downloading === "md" ? "导出中…" : "导出 MD"}
              </button>
              <button
                type="button"
                onClick={() => handleExport("html")}
                disabled={downloading !== null}
                className="inline-flex items-center gap-1.5 rounded-md border border-zinc-200 bg-white px-3 py-1.5 text-xs font-medium text-zinc-700 transition-colors hover:bg-zinc-50 disabled:opacity-50 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-300 dark:hover:bg-zinc-800"
              >
                <FileCode className="h-3.5 w-3.5" />
                {downloading === "html" ? "导出中…" : "导出离线 HTML"}
              </button>
            </>
          )}
        </div>
      </div>

      {error && (
        <div className="flex items-center gap-2 rounded-md border border-rose-500/30 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-700 dark:text-rose-300">
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span className="flex-1 font-mono text-[11.5px]">{error}</span>
          <button type="button" onClick={() => setError(null)} className="underline">
            关闭
          </button>
        </div>
      )}

      {!detail ? (
        <div className="flex flex-col items-center justify-center rounded-lg border border-dashed border-zinc-200 bg-white py-16 text-center dark:border-zinc-800 dark:bg-[#111113]">
          <BarChart3 className="h-9 w-9 text-zinc-400" />
          <h2 className="mt-3 text-sm font-semibold text-zinc-900 dark:text-zinc-100">
            {loadingRuns ? "正在加载评测记录…" : "尚未运行评测实验"}
          </h2>
          <p className="mt-1 max-w-md text-xs text-zinc-500 dark:text-zinc-400">
            点击右上角「一键运行 4 策略评测」，在 24 道黄金评测集上量化对比 Vector / BM25 / RRF / Rerank 的召回、MRR 与拒答防幻觉表现。
          </p>
        </div>
      ) : (
        <>
          {/* 4 Strategy Metric Cards */}
          <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2 xl:grid-cols-4">
            {metrics.map((m) => {
              const isBest = m.mode === bestMode;
              return (
                <div
                  key={m.mode}
                  data-testid={`strategy-card-${m.mode}`}
                  className={`rounded-lg border p-4 transition-colors ${
                    isBest
                      ? "border-emerald-500/50 bg-white ring-1 ring-emerald-500/15 dark:border-emerald-500/40 dark:bg-[#111113]"
                      : "border-zinc-200/90 bg-white dark:border-zinc-800/90 dark:bg-[#111113]"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span
                        className="h-2 w-2 rounded-full"
                        style={{ backgroundColor: MODE_COLORS[m.mode] }}
                      />
                      <span className="font-mono text-xs font-semibold text-zinc-900 dark:text-zinc-100">
                        {MODE_LABELS[m.mode]}
                      </span>
                    </div>
                    {isBest && (
                      <span className="inline-flex items-center gap-1 rounded border border-emerald-500/30 bg-emerald-500/10 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-700 dark:text-emerald-400">
                        <Trophy className="h-2.5 w-2.5" />
                        最优
                      </span>
                    )}
                  </div>

                  <div className="mt-3.5 grid grid-cols-2 gap-3 text-xs">
                    <div>
                      <div className="text-[10.5px] text-zinc-500 dark:text-zinc-400">Recall@3</div>
                      <div className="mt-0.5 font-mono text-lg font-semibold tracking-tight text-zinc-900 dark:text-zinc-100">
                        {pct(m.recall_at_3)}
                      </div>
                    </div>
                    <div>
                      <div className="text-[10.5px] text-zinc-500 dark:text-zinc-400">MRR</div>
                      <div className="mt-0.5 font-mono text-lg font-semibold tracking-tight text-zinc-900 dark:text-zinc-100">
                        {pct(m.mrr)}
                      </div>
                    </div>
                    <div>
                      <div className="text-[10.5px] text-zinc-500 dark:text-zinc-400">拒答准确率</div>
                      <div className="mt-0.5 font-mono text-[13px] font-medium text-indigo-600 dark:text-indigo-400">
                        {pct(m.refusal_accuracy)}
                      </div>
                    </div>
                    <div>
                      <div className="text-[10.5px] text-zinc-500 dark:text-zinc-400">引用忠实度</div>
                      <div className="mt-0.5 font-mono text-[13px] font-medium text-emerald-600 dark:text-emerald-400">
                        {pct(m.citation_faithfulness)}
                      </div>
                    </div>
                  </div>

                  <div className="mt-3.5 flex items-center justify-between border-t border-zinc-100 pt-2.5 font-mono text-[11px] text-zinc-500 dark:border-zinc-800/80 dark:text-zinc-400">
                    <span className="inline-flex items-center gap-1">
                      <Clock className="h-3 w-3 text-zinc-400" />
                      P95 {m.p95_latency_ms.toFixed(1)}ms
                    </span>
                    <span
                      className={
                        m.bad_case_count > 0
                          ? "font-medium text-rose-600 dark:text-rose-400"
                          : "font-medium text-emerald-600 dark:text-emerald-400"
                      }
                    >
                      Bad-case: {m.bad_case_count}
                    </span>
                  </div>
                </div>
              );
            })}
          </div>

          {/* Native SVG Charts Row */}
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
            <section className="rounded-lg border border-zinc-200/90 bg-white p-4 dark:border-zinc-800/90 dark:bg-[#111113]">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-[11px] font-semibold uppercase tracking-wider text-zinc-900 dark:text-zinc-100">
                  核心质量指标对比（SVG 柱状图）
                </h2>
                <div className="flex flex-wrap items-center gap-3 text-[11px]">
                  {metrics.map((m) => (
                    <span key={m.mode} className="inline-flex items-center gap-1.5">
                      <span
                        className="h-2 w-2 rounded-sm"
                        style={{ backgroundColor: MODE_COLORS[m.mode] }}
                      />
                      <span className="font-mono text-[10.5px] text-zinc-600 dark:text-zinc-400">
                        {MODE_LABELS[m.mode]}
                      </span>
                    </span>
                  ))}
                </div>
              </div>
              <QualityComparisonSvgChart metrics={metrics} />
            </section>

            <section className="rounded-lg border border-zinc-200/90 bg-white p-4 dark:border-zinc-800/90 dark:bg-[#111113]">
              <div className="mb-3 flex items-center justify-between">
                <h2 className="text-[11px] font-semibold uppercase tracking-wider text-zinc-900 dark:text-zinc-100">
                  检索延迟分布（P50 / P95 ms）
                </h2>
                <span className="rounded border border-zinc-200 bg-zinc-50 px-1.5 py-0.5 font-mono text-[10px] text-zinc-500 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400">
                  总耗时 {detail.summary.duration_ms.toFixed(0)}ms
                </span>
              </div>
              <LatencySvgChart metrics={metrics} />
            </section>
          </div>

          {/* Per-Case Results Table */}
          <section className="overflow-hidden rounded-lg border border-zinc-200/90 bg-white dark:border-zinc-800/90 dark:bg-[#111113]">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-zinc-200/80 px-4 py-3 dark:border-zinc-800/80">
              <div className="flex items-center gap-2">
                <Filter className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400" />
                <h2 className="text-[11px] font-semibold uppercase tracking-wider text-zinc-900 dark:text-zinc-100">
                  逐题评测明细 ({filteredCases.length} / {detail.case_results.length})
                </h2>
                <span className="hidden sm:inline text-[11px] text-zinc-400">
                  点击任意行打开 4 策略 Bad-case 透视抽屉
                </span>
              </div>

              <div className="flex flex-wrap items-center gap-2 text-xs">
                <select
                  aria-label="按题目类别筛选"
                  value={categoryFilter}
                  onChange={(e) => setCategoryFilter(e.target.value as EvalCategory | "all")}
                  className="rounded-md border border-zinc-200 bg-white px-2 py-1 text-xs text-zinc-700 focus:border-indigo-500 focus:outline-none dark:border-zinc-800 dark:bg-[#09090B] dark:text-zinc-200"
                >
                  <option value="all">全部类别</option>
                  {Object.entries(CATEGORY_LABELS).map(([k, label]) => (
                    <option key={k} value={k}>
                      {label}
                    </option>
                  ))}
                </select>

                <select
                  aria-label="按检索策略筛选"
                  value={modeFilter}
                  onChange={(e) => setModeFilter(e.target.value as RetrievalMode | "all")}
                  className="rounded-md border border-zinc-200 bg-white px-2 py-1 text-xs text-zinc-700 focus:border-indigo-500 focus:outline-none dark:border-zinc-800 dark:bg-[#09090B] dark:text-zinc-200"
                >
                  <option value="all">全部策略</option>
                  {Object.entries(MODE_LABELS).map(([k, label]) => (
                    <option key={k} value={k}>
                      {label}
                    </option>
                  ))}
                </select>

                <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-md border border-zinc-200 bg-white px-2.5 py-1 text-xs dark:border-zinc-800 dark:bg-[#09090B]">
                  <input
                    type="checkbox"
                    checked={badCasesOnly}
                    onChange={(e) => setBadCasesOnly(e.target.checked)}
                    className="rounded accent-rose-500"
                  />
                  <span className="text-zinc-700 dark:text-zinc-300">仅看 Bad-case</span>
                </label>
              </div>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-zinc-200/80 bg-zinc-50/70 text-[10.5px] font-semibold uppercase tracking-wider text-zinc-500 dark:border-zinc-800/80 dark:bg-[#09090B]/60 dark:text-zinc-400">
                    <th className="px-4 py-2.5">Case ID</th>
                    <th className="px-3 py-2.5">类别</th>
                    <th className="px-3 py-2.5">策略</th>
                    <th className="px-3 py-2.5">问题</th>
                    <th className="px-3 py-2.5 text-right">Recall@3</th>
                    <th className="px-3 py-2.5 text-right">MRR</th>
                    <th className="px-3 py-2.5 text-center">拒答判定</th>
                    <th className="px-3 py-2.5 text-right">忠实度</th>
                    <th className="px-3 py-2.5 text-right">延迟</th>
                    <th className="px-4 py-2.5 text-center">状态</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-zinc-100 dark:divide-zinc-800/70">
                  {filteredCases.map((c) => (
                    <tr
                      key={`${c.case_id}-${c.mode}`}
                      onClick={() => setInspectedCaseId(c.case_id)}
                      className="cursor-pointer transition-colors hover:bg-zinc-50 dark:hover:bg-zinc-900/60"
                    >
                      <td className="px-4 py-2.5 font-mono text-[11.5px] font-medium text-zinc-900 dark:text-zinc-100">
                        {c.case_id}
                      </td>
                      <td className="px-3 py-2.5">
                        <span className="rounded border border-zinc-200/80 bg-zinc-50 px-1.5 py-0.5 text-[10.5px] text-zinc-600 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400">
                          {CATEGORY_LABELS[c.category]}
                        </span>
                      </td>
                      <td className="px-3 py-2.5 font-mono text-[11px] text-zinc-700 dark:text-zinc-300">
                        {MODE_LABELS[c.mode]}
                      </td>
                      <td className="max-w-xs truncate px-3 py-2.5 text-zinc-700 dark:text-zinc-300">
                        {c.question}
                      </td>
                      <td className="px-3 py-2.5 text-right font-mono text-zinc-800 dark:text-zinc-200">
                        {pct(c.recall_at_3)}
                      </td>
                      <td className="px-3 py-2.5 text-right font-mono text-zinc-800 dark:text-zinc-200">
                        {pct(c.mrr)}
                      </td>
                      <td className="px-3 py-2.5 text-center font-mono">
                        {c.refusal_correct ? (
                          <span className="text-emerald-600 dark:text-emerald-400">✓</span>
                        ) : (
                          <span className="text-rose-600 dark:text-rose-400">✗</span>
                        )}
                      </td>
                      <td className="px-3 py-2.5 text-right font-mono text-zinc-800 dark:text-zinc-200">
                        {pct(c.citation_faithfulness)}
                      </td>
                      <td className="px-3 py-2.5 text-right font-mono text-zinc-500">
                        {c.latency_ms.toFixed(1)}ms
                      </td>
                      <td className="px-4 py-2.5 text-center">
                        {c.is_bad_case ? (
                          <span className="inline-flex items-center gap-1 rounded border border-rose-500/25 bg-rose-500/10 px-2 py-0.5 text-[10.5px] font-medium text-rose-700 dark:text-rose-400">
                            <AlertTriangle className="h-3 w-3" />
                            Bad-case
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1 rounded border border-emerald-500/25 bg-emerald-500/10 px-2 py-0.5 text-[10.5px] font-medium text-emerald-700 dark:text-emerald-400">
                            <CheckCircle2 className="h-3 w-3" />
                            Pass
                          </span>
                        )}
                      </td>
                    </tr>
                  ))}
                  {filteredCases.length === 0 && (
                    <tr>
                      <td colSpan={10} className="py-10 text-center text-zinc-400">
                        当前筛选条件下无匹配题目
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}

      {/* Bad-case / 4-Strategy Comparison Drawer */}
      {inspectedCaseId && inspectedComparison.length > 0 && (
        <div
          className="fixed inset-0 z-50 flex justify-end bg-black/50 backdrop-blur-[2px]"
          role="dialog"
          aria-modal="true"
          data-testid="bad-case-drawer"
        >
          <div className="flex h-full w-full max-w-2xl flex-col border-l border-zinc-200 bg-white shadow-xl dark:border-zinc-800 dark:bg-[#111113]">
            <div className="flex items-start justify-between gap-3 border-b border-zinc-200 px-5 py-4 dark:border-zinc-800">
              <div>
                <div className="flex items-center gap-2">
                  <span className="rounded bg-zinc-900 px-2 py-0.5 font-mono text-xs font-semibold text-white dark:bg-zinc-100 dark:text-zinc-950">
                    {inspectedCaseId}
                  </span>
                  <span className="rounded border border-zinc-200 bg-zinc-50 px-2 py-0.5 text-[11px] text-zinc-600 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-300">
                    {CATEGORY_LABELS[inspectedComparison[0].category]}
                  </span>
                  {inspectedComparison[0].should_refuse && (
                    <span className="rounded border border-rose-500/25 bg-rose-500/10 px-2 py-0.5 text-[11px] font-medium text-rose-700 dark:text-rose-300">
                      预期拒答题
                    </span>
                  )}
                </div>
                <h3 className="mt-2 text-sm font-semibold text-zinc-900 dark:text-zinc-100">
                  {inspectedComparison[0].question}
                </h3>
              </div>
              <button
                type="button"
                onClick={() => setInspectedCaseId(null)}
                aria-label="关闭透视抽屉"
                className="rounded-md p-1.5 text-zinc-400 transition-colors hover:bg-zinc-100 dark:hover:bg-zinc-800"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="flex-1 overflow-y-auto p-5 space-y-3">
              <p className="text-xs text-zinc-500 dark:text-zinc-400">
                横向对比同一问题在各检索策略下的召回命中、拒答行为与失败原因：
              </p>

              {inspectedComparison.map((item) => (
                <div
                  key={item.mode}
                  className={`rounded-md border p-3.5 text-xs ${
                    item.is_bad_case
                      ? "border-rose-500/30 bg-rose-500/5"
                      : "border-zinc-200/90 bg-zinc-50/50 dark:border-zinc-800/90 dark:bg-[#09090B]/60"
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span
                        className="h-2 w-2 rounded-full"
                        style={{ backgroundColor: MODE_COLORS[item.mode] }}
                      />
                      <span className="font-mono font-semibold text-zinc-900 dark:text-zinc-100">
                        {MODE_LABELS[item.mode]}
                      </span>
                      {item.is_bad_case ? (
                        <span className="rounded border border-rose-500/25 bg-rose-500/10 px-1.5 py-0.5 text-[10px] font-medium text-rose-700 dark:text-rose-400">
                          Bad-case
                        </span>
                      ) : (
                        <span className="rounded border border-emerald-500/25 bg-emerald-500/10 px-1.5 py-0.5 text-[10px] font-medium text-emerald-700 dark:text-emerald-400">
                          Pass
                        </span>
                      )}
                    </div>
                    <div className="flex items-center gap-2.5 font-mono text-[11px] text-zinc-600 dark:text-zinc-400">
                      <span>R@3: {pct(item.recall_at_3)}</span>
                      <span>MRR: {pct(item.mrr)}</span>
                      <span>{item.latency_ms.toFixed(1)}ms</span>
                    </div>
                  </div>

                  {item.failure_reason && (
                    <div className="mt-2 rounded border border-rose-500/25 bg-rose-500/10 px-2.5 py-1.5 text-[11px] font-medium text-rose-700 dark:text-rose-300">
                      失败原因：{item.failure_reason}
                    </div>
                  )}

                  <div className="mt-2 space-y-1.5 text-[11px]">
                    <div>
                      <span className="text-zinc-500">Top 召回文档：</span>
                      <span className="font-mono text-zinc-800 dark:text-zinc-200">
                        {item.top_doc_names.length > 0 ? item.top_doc_names.join(" · ") : "（无）"}
                      </span>
                    </div>
                    {item.matched_keywords.length > 0 && (
                      <div className="flex flex-wrap items-center gap-1">
                        <span className="text-zinc-500">命中关键词：</span>
                        {item.matched_keywords.map((kw) => (
                          <span
                            key={kw}
                            className="rounded border border-amber-500/25 bg-amber-500/10 px-1.5 py-0.5 font-mono text-[10px] text-amber-800 dark:text-amber-300"
                          >
                            {kw}
                          </span>
                        ))}
                      </div>
                    )}
                    {item.answer_preview && (
                      <div className="mt-1.5 rounded border border-zinc-200/80 bg-white p-2 font-mono text-[11px] text-zinc-600 dark:border-zinc-800 dark:bg-zinc-900/70 dark:text-zinc-300">
                        {item.answer_preview}
                      </div>
                    )}
                  </div>
                </div>
              ))}
            </div>

            <div className="flex items-center justify-between border-t border-zinc-200 px-5 py-3 dark:border-zinc-800">
              <button
                type="button"
                onClick={() => handleExport("html")}
                className="inline-flex items-center gap-1.5 rounded-md border border-zinc-200 bg-white px-3 py-1.5 text-xs font-medium text-zinc-700 transition-colors hover:bg-zinc-50 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-300 dark:hover:bg-zinc-800"
              >
                <Download className="h-3.5 w-3.5" />
                导出完整 HTML 报告
              </button>
              <button
                type="button"
                onClick={() => setInspectedCaseId(null)}
                className="rounded-md bg-zinc-900 px-4 py-1.5 text-xs font-medium text-white transition-colors hover:bg-zinc-800 dark:bg-zinc-100 dark:text-zinc-950 dark:hover:bg-zinc-200"
              >
                关闭
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

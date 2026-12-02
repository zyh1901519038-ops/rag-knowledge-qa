import React from "react";
import { AlertTriangle, Gauge, KeyRound, ShieldCheck } from "lucide-react";
import type { DemoStatusResponse } from "../types/api";

interface DemoBannerProps {
  status: DemoStatusResponse | null;
  hasByok: boolean;
  onOpenByok: () => void;
}

export const DemoBanner: React.FC<DemoBannerProps> = ({
  status,
  hasByok,
  onOpenByok,
}) => {
  if (!status || !status.public_demo_mode) return null;

  const remainingTokens = Math.max(0, status.daily_token_budget - status.daily_tokens_used);
  const usedPct =
    status.daily_token_budget > 0
      ? Math.min(100, Math.round((status.daily_tokens_used / status.daily_token_budget) * 100))
      : 0;

  const chatLimit = status.rate_limits_per_hour?.chat ?? 20;
  const uploadLimit = status.rate_limits_per_hour?.upload ?? 5;
  const evalLimit = status.rate_limits_per_hour?.eval ?? 3;
  const exhausted = status.budget_exhausted && !hasByok;

  return (
    <div
      data-testid="public-demo-banner"
      className={`border-b px-5 py-1.5 text-[11px] ${
        exhausted
          ? "border-amber-500/30 bg-amber-50/70 text-amber-900 dark:bg-amber-950/20 dark:text-amber-200"
          : "border-zinc-200/80 bg-zinc-50/90 text-zinc-600 dark:border-zinc-800/80 dark:bg-[#111113] dark:text-zinc-400"
      }`}
    >
      <div className="mx-auto flex max-w-[1600px] flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2.5">
          <span className="inline-flex items-center gap-1.5 font-medium text-zinc-900 dark:text-zinc-200">
            {exhausted ? (
              <AlertTriangle className="h-3.5 w-3.5 text-amber-500" />
            ) : (
              <ShieldCheck className="h-3.5 w-3.5 text-indigo-500" />
            )}
            公网演示模式
          </span>
          <span className="text-zinc-300 dark:text-zinc-700">|</span>
          <span className="text-zinc-500 dark:text-zinc-400">
            {status.notice || "免登录体验 · 预置知识库只读保护"}
          </span>
          <span className="inline-flex items-center gap-1 rounded border border-zinc-200/80 bg-white px-2 py-0.5 font-mono text-[10.5px] text-zinc-700 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-300">
            <Gauge className="h-3 w-3 text-indigo-500" />
            今日剩余 Token: {remainingTokens.toLocaleString()} /{" "}
            {status.daily_token_budget.toLocaleString()} ({100 - usedPct}%)
          </span>
          <span className="hidden sm:inline-flex items-center gap-1 rounded border border-zinc-200/80 bg-white px-2 py-0.5 font-mono text-[10.5px] text-zinc-600 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400">
            自定义文档: {status.current_custom_docs}/{status.max_custom_docs}
          </span>
          <span className="hidden lg:inline-flex items-center gap-1 rounded border border-zinc-200/80 bg-white px-2 py-0.5 font-mono text-[10.5px] text-zinc-600 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400">
            每小时限流: 问答 {chatLimit} · 上传 {uploadLimit} · 评测 {evalLimit}
          </span>
        </div>

        {status.byok_supported && !hasByok && (
          <button
            type="button"
            onClick={onOpenByok}
            className="inline-flex items-center gap-1 rounded-md border border-indigo-500/30 bg-indigo-500/10 px-2.5 py-0.5 text-[11px] font-medium text-indigo-700 transition-colors hover:bg-indigo-500/15 dark:text-indigo-300 dark:hover:bg-indigo-500/20"
          >
            <KeyRound className="h-3 w-3" />
            配置 BYOK 解除预算限制
          </button>
        )}
      </div>
    </div>
  );
};

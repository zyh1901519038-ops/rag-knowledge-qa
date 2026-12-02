import React from "react";
import { AlertTriangle, Gauge, KeyRound, ShieldAlert } from "lucide-react";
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

  return (
    <div
      data-testid="public-demo-banner"
      className={`border-b px-4 py-2 text-xs ${
        status.budget_exhausted && !hasByok
          ? "border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-500/40 dark:bg-amber-950/40 dark:text-amber-200"
          : "border-indigo-200/80 bg-indigo-50/70 text-indigo-950 dark:border-indigo-500/25 dark:bg-indigo-950/30 dark:text-indigo-200"
      }`}
    >
      <div className="mx-auto flex max-w-[1600px] flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2.5">
          <span className="inline-flex items-center gap-1 font-semibold">
            {status.budget_exhausted && !hasByok ? (
              <AlertTriangle className="h-3.5 w-3.5 text-amber-500" />
            ) : (
              <ShieldAlert className="h-3.5 w-3.5 text-indigo-500" />
            )}
            公网演示模式
          </span>
          <span className="text-slate-600 dark:text-slate-300">
            {status.notice || "免登录体验 · 预置知识库只读保护"}
          </span>
          <span className="inline-flex items-center gap-1 rounded bg-white/70 px-2 py-0.5 font-mono text-[11px] dark:bg-slate-900/70">
            <Gauge className="h-3 w-3 text-indigo-500" />
            今日剩余 Token: {remainingTokens.toLocaleString()} /{" "}
            {status.daily_token_budget.toLocaleString()} ({100 - usedPct}%)
          </span>
          <span className="hidden sm:inline-flex items-center gap-1 rounded bg-white/70 px-2 py-0.5 font-mono text-[11px] dark:bg-slate-900/70">
            自定义文档: {status.current_custom_docs}/{status.max_custom_docs}
          </span>
          <span className="hidden lg:inline-flex items-center gap-1 rounded bg-white/70 px-2 py-0.5 font-mono text-[11px] dark:bg-slate-900/70">
            每小时限流: 问答 {chatLimit} · 上传 {uploadLimit} · 评测 {evalLimit}
          </span>
        </div>

        {status.byok_supported && !hasByok && (
          <button
            type="button"
            onClick={onOpenByok}
            className="inline-flex items-center gap-1 rounded-md bg-indigo-600 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-indigo-500"
          >
            <KeyRound className="h-3 w-3" />
            配置 BYOK 解除预算限制
          </button>
        )}
      </div>
    </div>
  );
};

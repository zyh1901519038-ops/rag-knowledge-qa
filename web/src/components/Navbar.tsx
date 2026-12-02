import React from "react";
import {
  BarChart3,
  Database,
  KeyRound,
  Layers,
  MessageSquareText,
  Moon,
  Sun,
} from "lucide-react";
import type { DemoStatusResponse, HealthResponse } from "../types/api";

export type ActiveTab = "chat" | "kb" | "eval";

interface NavbarProps {
  activeTab: ActiveTab;
  onSelectTab: (tab: ActiveTab) => void;
  health: HealthResponse | null;
  demoStatus: DemoStatusResponse | null;
  hasByok: boolean;
  onOpenByok: () => void;
  theme: "dark" | "light";
  onToggleTheme: () => void;
}

const TABS: { id: ActiveTab; label: string; icon: React.ComponentType<{ className?: string }> }[] = [
  { id: "chat", label: "智能问答工作台", icon: MessageSquareText },
  { id: "kb", label: "知识库与切分预览", icon: Database },
  { id: "eval", label: "Eval 评测看板", icon: BarChart3 },
];

export const Navbar: React.FC<NavbarProps> = ({
  activeTab,
  onSelectTab,
  health,
  demoStatus,
  hasByok,
  onOpenByok,
  theme,
  onToggleTheme,
}) => {
  const modeInfo = (() => {
    if (hasByok) {
      return {
        label: "BYOK",
        cls: "border-emerald-500/40 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300",
        dot: "bg-emerald-500",
      };
    }
    if (demoStatus?.llm_mode === "budget_fallback") {
      return {
        label: "Offline (预算降级)",
        cls: "border-amber-500/40 bg-amber-500/15 text-amber-700 dark:text-amber-300",
        dot: "bg-amber-500",
      };
    }
    if (demoStatus?.llm_mode === "configured" || health?.llm_configured) {
      return {
        label: "DeepSeek / API",
        cls: "border-indigo-500/40 bg-indigo-500/15 text-indigo-700 dark:text-indigo-300",
        dot: "bg-indigo-500",
      };
    }
    return {
      label: "Offline 离线合成",
      cls: "border-slate-300 bg-slate-100 text-slate-700 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-300",
      dot: "bg-slate-400",
    };
  })();

  return (
    <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/90 backdrop-blur-md dark:border-slate-800 dark:bg-slate-950/90">
      <div className="mx-auto flex h-14 max-w-[1600px] items-center justify-between gap-3 px-4">
        {/* Brand */}
        <div className="flex items-center gap-2.5 shrink-0">
          <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-600 to-violet-600 text-white shadow-sm">
            <Layers className="h-4 w-4" />
          </div>
          <div className="leading-tight">
            <div className="flex items-center gap-1.5 text-sm font-bold tracking-tight text-slate-900 dark:text-white">
              <span>Hybrid RAG Workbench</span>
              <span className="hidden sm:inline rounded bg-indigo-500/10 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-indigo-600 dark:text-indigo-400">
                v{health?.version ?? "2.0"}
              </span>
            </div>
            <div className="hidden md:block text-[11px] text-slate-500 dark:text-slate-400">
              BM25 + Vector · RRF · Rerank X-Ray
            </div>
          </div>
        </div>

        {/* 3 Main Tabs */}
        <nav aria-label="主工作台导航" className="flex items-center gap-1 rounded-xl bg-slate-100 p-1 dark:bg-slate-900">
          {TABS.map((tab) => {
            const Icon = tab.icon;
            const active = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => onSelectTab(tab.id)}
                className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition-all ${
                  active
                    ? "bg-white text-indigo-700 shadow-sm dark:bg-slate-800 dark:text-indigo-300"
                    : "text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-100"
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                <span>{tab.label}</span>
              </button>
            );
          })}
        </nav>

        {/* Right Controls */}
        <div className="flex items-center gap-2 shrink-0">
          {health && (
            <span
              className="hidden xl:inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 font-mono text-[11px] text-slate-600 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-400"
              title={`Embed: ${health.embed_model} | Rerank: ${health.reranker_model}`}
            >
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  health.status === "ok" ? "bg-emerald-500" : "bg-amber-500"
                }`}
              />
              {health.document_count} 文档 · {health.chunk_count} 分块
            </span>
          )}

          <span
            data-testid="llm-mode-badge"
            className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-semibold ${modeInfo.cls}`}
          >
            <span className={`h-1.5 w-1.5 rounded-full ${modeInfo.dot}`} />
            {modeInfo.label}
          </span>

          <button
            type="button"
            onClick={onOpenByok}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition-colors ${
              hasByok
                ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-700 hover:bg-emerald-500/20 dark:text-emerald-300"
                : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300 dark:hover:bg-slate-800"
            }`}
            title="配置 BYOK 自定义 LLM API Key"
          >
            <KeyRound className="h-3.5 w-3.5" />
            <span className="hidden sm:inline">BYOK</span>
          </button>

          <button
            type="button"
            onClick={onToggleTheme}
            aria-label={theme === "dark" ? "切换到浅色主题" : "切换到深色主题"}
            className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-600 hover:bg-slate-50 hover:text-slate-900 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300 dark:hover:bg-slate-800"
          >
            {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
          </button>
        </div>
      </div>
    </header>
  );
};

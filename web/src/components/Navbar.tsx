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
        cls: "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-400",
        dot: "bg-emerald-500",
      };
    }
    if (demoStatus?.llm_mode === "budget_fallback") {
      return {
        label: "Offline (预算降级)",
        cls: "border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-400",
        dot: "bg-amber-500",
      };
    }
    if (demoStatus?.llm_mode === "configured" || health?.llm_configured) {
      return {
        label: "DeepSeek / API",
        cls: "border-indigo-500/30 bg-indigo-500/10 text-indigo-700 dark:text-indigo-300",
        dot: "bg-indigo-500",
      };
    }
    return {
      label: "Offline 离线合成",
      cls: "border-zinc-200 bg-zinc-100/80 text-zinc-600 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400",
      dot: "bg-zinc-400 dark:bg-zinc-500",
    };
  })();

  return (
    <header className="sticky top-0 z-30 border-b border-zinc-200/90 bg-white/85 backdrop-blur-md dark:border-zinc-800/90 dark:bg-[#09090B]/85">
      <div className="mx-auto flex h-[52px] max-w-[1600px] items-center justify-between gap-4 px-5">
        {/* Brand */}
        <div className="flex items-center gap-2.5 shrink-0">
          <div className="flex h-7 w-7 items-center justify-center rounded-md bg-zinc-900 text-white dark:bg-zinc-100 dark:text-zinc-950">
            <Layers className="h-3.5 w-3.5" />
          </div>
          <div className="flex items-center gap-2">
            <span className="text-[13px] font-semibold tracking-tight text-zinc-900 dark:text-zinc-100">
              Hybrid RAG Workbench
            </span>
            <span className="hidden sm:inline-flex items-center rounded border border-zinc-200 bg-zinc-50 px-1.5 py-0.5 font-mono text-[10px] font-medium text-zinc-500 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400">
              v{health?.version ?? "2.0"}
            </span>
          </div>
        </div>

        {/* 3 Main Tabs */}
        <nav
          aria-label="主工作台导航"
          className="flex items-center gap-0.5 rounded-lg border border-zinc-200/80 bg-zinc-100/70 p-0.5 dark:border-zinc-800/80 dark:bg-zinc-900/80"
        >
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
                className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1 text-xs font-medium transition-all ${
                  active
                    ? "bg-white text-zinc-900 shadow-[0_1px_2px_rgba(0,0,0,0.06)] ring-1 ring-zinc-200/80 dark:bg-zinc-800 dark:text-zinc-100 dark:ring-zinc-700/80"
                    : "text-zinc-500 hover:text-zinc-900 dark:text-zinc-400 dark:hover:text-zinc-200"
                }`}
              >
                <Icon
                  className={`h-3.5 w-3.5 ${
                    active ? "text-indigo-600 dark:text-indigo-400" : "opacity-75"
                  }`}
                />
                <span>{tab.label}</span>
              </button>
            );
          })}
        </nav>

        {/* Right Controls */}
        <div className="flex items-center gap-2 shrink-0">
          {health && (
            <span
              className="hidden xl:inline-flex items-center gap-1.5 rounded-md border border-zinc-200/90 bg-zinc-50/80 px-2 py-1 font-mono text-[11px] text-zinc-500 dark:border-zinc-800 dark:bg-zinc-900/60 dark:text-zinc-400"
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

          {demoStatus?.public_demo_mode && (
            <span className="hidden md:inline-flex items-center gap-1 rounded-full border border-indigo-500/25 bg-indigo-500/10 px-2 py-0.5 font-mono text-[10px] font-medium text-indigo-700 dark:text-indigo-300">
              Public Demo
            </span>
          )}

          <span
            data-testid="llm-mode-badge"
            className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${modeInfo.cls}`}
          >
            <span className={`h-1.5 w-1.5 rounded-full ${modeInfo.dot}`} />
            {modeInfo.label}
          </span>

          <button
            type="button"
            onClick={onOpenByok}
            className={`inline-flex h-7 items-center gap-1.5 rounded-md border px-2.5 text-xs font-medium transition-colors ${
              hasByok
                ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 hover:bg-emerald-500/15 dark:text-emerald-400"
                : "border-zinc-200 bg-white text-zinc-700 hover:border-zinc-300 hover:bg-zinc-50 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-300 dark:hover:border-zinc-700 dark:hover:bg-zinc-800"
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
            className="inline-flex h-7 w-7 items-center justify-center rounded-md border border-zinc-200 bg-white text-zinc-500 transition-colors hover:border-zinc-300 hover:bg-zinc-50 hover:text-zinc-900 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400 dark:hover:border-zinc-700 dark:hover:bg-zinc-800 dark:hover:text-zinc-100"
          >
            {theme === "dark" ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
          </button>
        </div>
      </div>
    </header>
  );
};

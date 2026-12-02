import React, { useEffect, useState } from "react";
import { KeyRound, ShieldCheck, Trash2, X } from "lucide-react";
import type { ByokConfig } from "../api/client";

interface ByokModalProps {
  open: boolean;
  config: ByokConfig;
  onSave: (cfg: ByokConfig) => void;
  onClear: () => void;
  onClose: () => void;
}

const PRESETS = [
  {
    label: "DeepSeek",
    baseUrl: "https://api.deepseek.com/v1",
    model: "deepseek-chat",
  },
  {
    label: "OpenAI",
    baseUrl: "https://api.openai.com/v1",
    model: "gpt-4o-mini",
  },
  {
    label: "SiliconFlow",
    baseUrl: "https://api.siliconflow.cn/v1",
    model: "deepseek-ai/DeepSeek-V3",
  },
];

export const ByokModal: React.FC<ByokModalProps> = ({
  open,
  config,
  onSave,
  onClear,
  onClose,
}) => {
  const [apiKey, setApiKey] = useState(config.apiKey);
  const [baseUrl, setBaseUrl] = useState(config.baseUrl);
  const [model, setModel] = useState(config.model);

  useEffect(() => {
    if (open) {
      setApiKey(config.apiKey);
      setBaseUrl(config.baseUrl);
      setModel(config.model);
    }
  }, [open, config]);

  if (!open) return null;

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    onSave({ apiKey: apiKey.trim(), baseUrl: baseUrl.trim(), model: model.trim() });
    onClose();
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-[2px]"
      role="dialog"
      aria-modal="true"
      aria-labelledby="byok-modal-title"
    >
      <div className="w-full max-w-lg rounded-lg border border-zinc-200 bg-white shadow-lg dark:border-zinc-800 dark:bg-[#111113]">
        <div className="flex items-center justify-between border-b border-zinc-200 px-5 py-3.5 dark:border-zinc-800">
          <div className="flex items-center gap-2.5">
            <div className="flex h-7 w-7 items-center justify-center rounded-md border border-zinc-200 bg-zinc-50 text-indigo-600 dark:border-zinc-800 dark:bg-zinc-900 dark:text-indigo-400">
              <KeyRound className="h-3.5 w-3.5" />
            </div>
            <div>
              <h2
                id="byok-modal-title"
                className="text-sm font-semibold tracking-tight text-zinc-900 dark:text-zinc-100"
              >
                BYOK 自定义大模型配置
              </h2>
              <p className="text-[11px] text-zinc-500 dark:text-zinc-400">
                Bring Your Own Key · 透传 OpenAI 兼容 API
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="关闭弹窗"
            className="rounded-md p-1.5 text-zinc-400 transition-colors hover:bg-zinc-100 hover:text-zinc-700 dark:hover:bg-zinc-800 dark:hover:text-zinc-200"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4 p-5">
          <div className="flex items-start gap-2 rounded-md border border-emerald-500/25 bg-emerald-500/5 p-3 text-xs text-emerald-800 dark:text-emerald-300">
            <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600 dark:text-emerald-400" />
            <div className="leading-relaxed">
              密钥仅保存在当前页面内存中，刷新页面即清除。聊天请求通过{" "}
              <code className="rounded bg-emerald-500/10 px-1 py-0.5 font-mono text-[11px]">
                X-LLM-API-Key
              </code>{" "}
              请求头交给后端转发到所选模型服务。
            </div>
          </div>

          <div>
            <div className="mb-1.5 flex items-center justify-between">
              <span className="text-[11px] font-medium text-zinc-600 dark:text-zinc-400">
                快速填充预设
              </span>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {PRESETS.map((p) => (
                <button
                  key={p.label}
                  type="button"
                  onClick={() => {
                    setBaseUrl(p.baseUrl);
                    setModel(p.model);
                  }}
                  className="rounded-md border border-zinc-200 bg-zinc-50 px-2.5 py-1 text-xs font-medium text-zinc-700 transition-colors hover:border-indigo-500/50 hover:text-indigo-600 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-300 dark:hover:border-indigo-400/50 dark:hover:text-indigo-300"
                >
                  {p.label}
                </button>
              ))}
            </div>
          </div>

          <div className="space-y-3">
            <div>
              <label
                htmlFor="byok-api-key"
                className="mb-1 block text-xs font-medium text-zinc-700 dark:text-zinc-300"
              >
                API Key (<code className="font-mono text-[11px]">X-LLM-API-Key</code>)
              </label>
              <input
                id="byok-api-key"
                type="password"
                value={apiKey}
                onChange={(e) => setApiKey(e.target.value)}
                placeholder="sk-..."
                autoComplete="off"
                className="w-full rounded-md border border-zinc-200 bg-white px-3 py-2 font-mono text-xs text-zinc-900 placeholder:text-zinc-400 focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500/30 dark:border-zinc-800 dark:bg-[#09090B] dark:text-zinc-100"
              />
            </div>

            <div>
              <label
                htmlFor="byok-base-url"
                className="mb-1 block text-xs font-medium text-zinc-700 dark:text-zinc-300"
              >
                Base URL (<code className="font-mono text-[11px]">X-LLM-BASE-URL</code>，可选)
              </label>
              <input
                id="byok-base-url"
                type="url"
                value={baseUrl}
                onChange={(e) => setBaseUrl(e.target.value)}
                placeholder="https://api.deepseek.com/v1"
                className="w-full rounded-md border border-zinc-200 bg-white px-3 py-2 font-mono text-xs text-zinc-900 placeholder:text-zinc-400 focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500/30 dark:border-zinc-800 dark:bg-[#09090B] dark:text-zinc-100"
              />
            </div>

            <div>
              <label
                htmlFor="byok-model"
                className="mb-1 block text-xs font-medium text-zinc-700 dark:text-zinc-300"
              >
                Model Name (<code className="font-mono text-[11px]">X-LLM-MODEL</code>，可选)
              </label>
              <input
                id="byok-model"
                type="text"
                value={model}
                onChange={(e) => setModel(e.target.value)}
                placeholder="deepseek-chat"
                className="w-full rounded-md border border-zinc-200 bg-white px-3 py-2 font-mono text-xs text-zinc-900 placeholder:text-zinc-400 focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500/30 dark:border-zinc-800 dark:bg-[#09090B] dark:text-zinc-100"
              />
            </div>
          </div>

          <div className="flex items-center justify-between border-t border-zinc-200 pt-4 dark:border-zinc-800">
            <button
              type="button"
              onClick={() => {
                onClear();
                setApiKey("");
                setBaseUrl("");
                setModel("");
              }}
              className="inline-flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-xs font-medium text-rose-600 transition-colors hover:bg-rose-500/10 dark:text-rose-400"
            >
              <Trash2 className="h-3.5 w-3.5" />
              清除密钥
            </button>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={onClose}
                className="rounded-md border border-zinc-200 bg-white px-3.5 py-1.5 text-xs font-medium text-zinc-700 transition-colors hover:bg-zinc-50 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-300 dark:hover:bg-zinc-800"
              >
                取消
              </button>
              <button
                type="submit"
                className="rounded-md bg-indigo-600 px-4 py-1.5 text-xs font-medium text-white transition-colors hover:bg-indigo-500"
              >
                保存配置
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
};

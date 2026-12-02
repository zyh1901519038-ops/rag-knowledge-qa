import React, { useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  AlertOctagon,
  Bot,
  Clock,
  Eye,
  FileText,
  Filter,
  Send,
  SlidersHorizontal,
  Sparkles,
  Square,
  Trash2,
  User,
  Zap,
} from "lucide-react";
import {
  ApiClientError,
  clearMessages,
  getMessages,
  streamChat,
  type ByokConfig,
} from "../api/client";
import type {
  ChatMessageRecord,
  CitationItem,
  DocumentRecord,
  RetrievalConfig,
  RetrievalDebugTrace,
  RetrievalMode,
  TokenUsage,
} from "../types/api";
import { CitationDetailCard, CitationText } from "../components/CitationHighlighter";
import { TraceXRayPanel } from "../components/TraceXRayPanel";

interface ChatWorkbenchProps {
  docs: DocumentRecord[];
  byok: ByokConfig;
  onAfterChat?: () => void;
}

interface UiMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations: CitationItem[];
  trace: RetrievalDebugTrace | null;
  refused: boolean;
  refusalReason?: string | null;
  modelUsed?: string;
  ttftMs?: number | null;
  totalMs?: number | null;
  tokenUsage?: TokenUsage | null;
  streaming?: boolean;
}

const EXAMPLE_GROUPS: {
  title: string;
  badge: string;
  color: string;
  questions: string[];
}[] = [
  {
    title: "错误码精准检索",
    badge: "BM25 优势",
    color: "text-amber-600 dark:text-amber-400",
    questions: [
      "ERR_RK3568_I2C_NACK_0x12 报错的排查步骤是什么？",
      "寄存器 0xFDD60000 对应哪个模块，调试时需要注意什么？",
      "微服务网关出现 GW-5032 熔断码应该怎么应急处理？",
    ],
  },
  {
    title: "语义改写与综合",
    badge: "Vector + RRF",
    color: "text-indigo-600 dark:text-indigo-400",
    questions: [
      "Linux 内核驱动怎样把数据安全传给用户态并支持阻塞唤醒？",
      "Coding Agent 上下文太长时怎么压缩，工具调用失败怎么退避重试？",
    ],
  },
  {
    title: "拒答防幻觉测试",
    badge: "低置信度门控",
    color: "text-rose-600 dark:text-rose-400",
    questions: [
      "ERR_RK3568_PCIe_0x99 错误码怎么修复？",
      "量子计算机如何用于烘焙法式可颂面包？",
    ],
  },
];

const RETRIEVAL_MODES: { value: RetrievalMode; label: string; desc: string }[] = [
  { value: "hybrid_rerank", label: "Hybrid + Rerank", desc: "BM25 + Vector + RRF + 交叉重排（推荐）" },
  { value: "hybrid_rrf", label: "Hybrid RRF", desc: "BM25 + Vector 倒数排名融合" },
  { value: "bm25_only", label: "BM25 Only", desc: "纯词法稀疏检索（精准错误码）" },
  { value: "vector_only", label: "Vector Only", desc: "纯向量语义检索" },
];

function mapRecordToUi(r: ChatMessageRecord): UiMessage {
  return {
    id: r.id,
    role: r.role,
    content: r.content,
    citations: r.citations ?? [],
    trace: r.trace ?? null,
    refused: r.refused,
    refusalReason: r.trace?.refusal_reason ?? null,
    modelUsed: r.model_used,
    ttftMs: r.ttft_ms,
    totalMs: r.total_ms,
    tokenUsage: r.token_usage,
  };
}

export const ChatWorkbench: React.FC<ChatWorkbenchProps> = ({
  docs,
  byok,
  onAfterChat,
}) => {
  const [messages, setMessages] = useState<UiMessage[]>([]);
  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Retrieval config
  const [config, setConfig] = useState<RetrievalConfig>({
    mode: "hybrid_rerank",
    top_k: 5,
    bm25_weight: 0.5,
    vector_weight: 0.5,
    rrf_k: 60,
    min_rerank_score: 0.22,
    doc_ids: null,
  });

  // Active trace & citation inspection
  const [selectedMessageId, setSelectedMessageId] = useState<string | null>(null);
  const [expandedCitation, setExpandedCitation] = useState<{
    messageId: string;
    citationIndex: number;
  } | null>(null);

  const abortRef = useRef<AbortController | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    let active = true;
    getMessages("default", 100)
      .then((records) => {
        if (!active) return;
        const mapped = records.map(mapRecordToUi);
        setMessages(mapped);
        const lastWithTrace = [...mapped].reverse().find((m) => m.trace);
        if (lastWithTrace) setSelectedMessageId(lastWithTrace.id);
      })
      .catch(() => {
        // Ignore initial history load failure when backend is offline
      });
    return () => {
      active = false;
      abortRef.current?.abort();
    };
  }, []);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages.length, streaming]);

  const activeMessage =
    messages.find((m) => m.id === selectedMessageId && m.trace) ??
    [...messages].reverse().find((m) => m.trace) ??
    null;

  const activeTrace = activeMessage?.trace ?? null;
  const highlightedChunkId = (() => {
    if (!expandedCitation) return null;
    const msg = messages.find((m) => m.id === expandedCitation.messageId);
    const cite = msg?.citations.find(
      (c) => c.citation_index === expandedCitation.citationIndex,
    );
    return cite?.chunk_id ?? null;
  })();

  const toggleDocFilter = (docId: string) => {
    setConfig((prev) => {
      const current = prev.doc_ids ?? [];
      if (current.includes(docId)) {
        const next = current.filter((id) => id !== docId);
        return { ...prev, doc_ids: next.length > 0 ? next : null };
      }
      return { ...prev, doc_ids: [...current, docId] };
    });
  };

  const handleSend = async (overrideQuestion?: string) => {
    const q = (overrideQuestion ?? input).trim();
    if (!q || streaming) return;

    setError(null);
    if (!overrideQuestion) setInput("");
    setStreaming(true);

    const userMsgId = `u-${Date.now()}`;
    const assistantMsgId = `a-${Date.now() + 1}`;

    setMessages((prev) => [
      ...prev,
      {
        id: userMsgId,
        role: "user",
        content: q,
        citations: [],
        trace: null,
        refused: false,
      },
      {
        id: assistantMsgId,
        role: "assistant",
        content: "",
        citations: [],
        trace: null,
        refused: false,
        streaming: true,
      },
    ]);
    setSelectedMessageId(assistantMsgId);
    setExpandedCitation(null);

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      await streamChat(
        {
          question: q,
          session_id: "default",
          retrieval_config: config,
        },
        {
          onTrace: (trace) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantMsgId
                  ? {
                      ...m,
                      trace,
                      refused: trace.refused,
                      refusalReason: trace.refusal_reason,
                    }
                  : m,
              ),
            );
          },
          onCitations: (citations) => {
            setMessages((prev) =>
              prev.map((m) => (m.id === assistantMsgId ? { ...m, citations } : m)),
            );
          },
          onDelta: (delta) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantMsgId ? { ...m, content: m.content + delta } : m,
              ),
            );
          },
          onDone: (done) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantMsgId
                  ? {
                      ...m,
                      id: done.message_id || assistantMsgId,
                      refused: done.refused,
                      refusalReason: done.refusal_reason,
                      modelUsed: done.model_used,
                      ttftMs: done.ttft_ms,
                      totalMs: done.total_ms,
                      tokenUsage: done.token_usage,
                      streaming: false,
                    }
                  : m,
              ),
            );
            if (done.message_id) setSelectedMessageId(done.message_id);
          },
          onError: (errPayload) => {
            setError(`[${errPayload.code}] ${errPayload.message}`);
          },
        },
        {
          signal: controller.signal,
          byok,
        },
      );
      onAfterChat?.();
    } catch (err) {
      if ((err as Error).name === "AbortError") {
        setMessages((prev) =>
          prev.map((m) =>
            m.id === assistantMsgId
              ? {
                  ...m,
                  content: m.content ? `${m.content}\n\n[已手动中止生成]` : "[已手动中止生成]",
                  streaming: false,
                }
              : m,
          ),
        );
      } else if (err instanceof ApiClientError) {
        setError(`[${err.code}] ${err.message}`);
      } else {
        setError(err instanceof Error ? err.message : "流式问答请求失败");
      }
    } finally {
      setStreaming(false);
      abortRef.current = null;
      setMessages((prev) =>
        prev.map((m) => (m.streaming ? { ...m, streaming: false } : m)),
      );
    }
  };

  const handleStop = () => {
    abortRef.current?.abort();
  };

  const handleClear = async () => {
    try {
      await clearMessages("default");
      setMessages([]);
      setSelectedMessageId(null);
      setExpandedCitation(null);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "清空对话失败");
    }
  };

  return (
    <div className="mx-auto grid h-[calc(100vh-88px)] max-w-[1600px] grid-cols-1 gap-4 px-5 py-4 lg:grid-cols-[288px_minmax(0,1fr)_390px]">
      {/* Left Sidebar: Examples, Retrieval Tuning, Doc Filter */}
      <aside className="flex flex-col gap-3.5 overflow-y-auto pr-0.5">
        {/* Example Questions */}
        <section className="rounded-lg border border-zinc-200/90 bg-white p-3.5 dark:border-zinc-800/90 dark:bg-[#111113]">
          <div className="mb-3 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-zinc-900 dark:text-zinc-100">
            <Sparkles className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400" />
            一键示例问题
          </div>
          <div className="space-y-3">
            {EXAMPLE_GROUPS.map((group) => (
              <div key={group.title}>
                <div className="mb-1.5 flex items-center justify-between text-[11px]">
                  <span className="font-medium text-zinc-700 dark:text-zinc-300">
                    {group.title}
                  </span>
                  <span className={`font-mono text-[10px] ${group.color}`}>{group.badge}</span>
                </div>
                <div className="space-y-1">
                  {group.questions.map((q) => (
                    <button
                      key={q}
                      type="button"
                      disabled={streaming}
                      onClick={() => handleSend(q)}
                      className="w-full rounded-md border border-zinc-200/80 bg-zinc-50/70 px-2.5 py-1.5 text-left text-[11.5px] leading-snug text-zinc-700 transition-colors hover:border-indigo-500/40 hover:bg-indigo-500/5 hover:text-zinc-950 disabled:opacity-50 dark:border-zinc-800/90 dark:bg-[#09090B]/60 dark:text-zinc-300 dark:hover:border-indigo-400/40 dark:hover:text-zinc-100"
                    >
                      {q}
                    </button>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </section>

        {/* Retrieval Parameters */}
        <section className="rounded-lg border border-zinc-200/90 bg-white p-3.5 dark:border-zinc-800/90 dark:bg-[#111113]">
          <div className="mb-3 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-zinc-900 dark:text-zinc-100">
            <SlidersHorizontal className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400" />
            检索策略与实时调参
          </div>

          <div className="space-y-3.5 text-xs">
            <div>
              <label
                htmlFor="retrieval-mode-select"
                className="mb-1 block text-[11px] font-medium text-zinc-500 dark:text-zinc-400"
              >
                检索模式
              </label>
              <select
                id="retrieval-mode-select"
                value={config.mode}
                onChange={(e) =>
                  setConfig((prev) => ({
                    ...prev,
                    mode: e.target.value as RetrievalMode,
                  }))
                }
                className="w-full rounded-md border border-zinc-200 bg-white px-2.5 py-1.5 font-mono text-xs font-medium text-zinc-800 focus:border-indigo-500 focus:outline-none dark:border-zinc-800 dark:bg-[#09090B] dark:text-zinc-100"
              >
                {RETRIEVAL_MODES.map((m) => (
                  <option key={m.value} value={m.value}>
                    {m.label}
                  </option>
                ))}
              </select>
              <p className="mt-1 text-[10.5px] text-zinc-500 dark:text-zinc-400">
                {RETRIEVAL_MODES.find((m) => m.value === config.mode)?.desc}
              </p>
            </div>

            {/* Top-K */}
            <div>
              <div className="flex justify-between text-[11px]">
                <span className="text-zinc-600 dark:text-zinc-400">Top-K 召回数</span>
                <span className="font-mono font-semibold text-zinc-900 dark:text-zinc-100">
                  {config.top_k}
                </span>
              </div>
              <input
                type="range"
                min={1}
                max={10}
                step={1}
                value={config.top_k}
                onChange={(e) =>
                  setConfig((prev) => ({ ...prev, top_k: Number(e.target.value) }))
                }
                className="mt-1.5 w-full"
              />
            </div>

            {/* RRF Weights */}
            <div>
              <div className="flex justify-between text-[11px]">
                <span className="text-zinc-600 dark:text-zinc-400">BM25 / Vector 权重</span>
                <span className="font-mono font-semibold text-zinc-900 dark:text-zinc-100">
                  {config.bm25_weight.toFixed(2)} / {config.vector_weight.toFixed(2)}
                </span>
              </div>
              <input
                type="range"
                min={0}
                max={1}
                step={0.05}
                value={config.bm25_weight}
                onChange={(e) => {
                  const w = Number(e.target.value);
                  setConfig((prev) => ({
                    ...prev,
                    bm25_weight: w,
                    vector_weight: Number((1 - w).toFixed(2)),
                  }));
                }}
                className="mt-1.5 w-full"
              />
            </div>

            {/* RRF k */}
            <div>
              <div className="flex justify-between text-[11px]">
                <span className="text-zinc-600 dark:text-zinc-400">RRF 平滑常数 k</span>
                <span className="font-mono font-semibold text-zinc-900 dark:text-zinc-100">
                  {config.rrf_k}
                </span>
              </div>
              <input
                type="range"
                min={10}
                max={120}
                step={5}
                value={config.rrf_k}
                onChange={(e) =>
                  setConfig((prev) => ({ ...prev, rrf_k: Number(e.target.value) }))
                }
                className="mt-1.5 w-full"
              />
            </div>

            {/* Min Rerank Score (Refusal Threshold) */}
            <div>
              <div className="flex justify-between text-[11px]">
                <span className="text-zinc-600 dark:text-zinc-400">拒答阈值 min_rerank</span>
                <span className="font-mono font-semibold text-rose-600 dark:text-rose-400">
                  {config.min_rerank_score.toFixed(2)}
                </span>
              </div>
              <input
                type="range"
                min={0}
                max={0.8}
                step={0.02}
                value={config.min_rerank_score}
                onChange={(e) =>
                  setConfig((prev) => ({
                    ...prev,
                    min_rerank_score: Number(e.target.value),
                  }))
                }
                className="mt-1.5 w-full"
              />
            </div>
          </div>
        </section>

        {/* Document Scope Filter */}
        <section className="rounded-lg border border-zinc-200/90 bg-white p-3.5 dark:border-zinc-800/90 dark:bg-[#111113]">
          <div className="mb-2.5 flex items-center justify-between">
            <span className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-zinc-900 dark:text-zinc-100">
              <Filter className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400" />
              文档范围过滤
            </span>
            {config.doc_ids && config.doc_ids.length > 0 && (
              <button
                type="button"
                onClick={() => setConfig((prev) => ({ ...prev, doc_ids: null }))}
                className="font-mono text-[11px] text-indigo-600 hover:underline dark:text-indigo-400"
              >
                全部 ({docs.length})
              </button>
            )}
          </div>
          {docs.length === 0 ? (
            <p className="text-[11px] text-zinc-400">暂无文档，请先在知识库页上传</p>
          ) : (
            <div className="max-h-40 space-y-1 overflow-y-auto">
              {docs.map((doc) => {
                const checked = config.doc_ids?.includes(doc.id) ?? false;
                return (
                  <label
                    key={doc.id}
                    className={`flex cursor-pointer items-center gap-2 rounded-md border px-2 py-1.5 text-[11px] transition-colors ${
                      checked
                        ? "border-indigo-500/40 bg-indigo-500/5 dark:bg-indigo-500/10"
                        : "border-transparent hover:bg-zinc-50 dark:hover:bg-zinc-900"
                    }`}
                  >
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => toggleDocFilter(doc.id)}
                      className="rounded border-zinc-300 accent-indigo-600"
                    />
                    <FileText className="h-3 w-3 shrink-0 text-zinc-400" />
                    <span className="truncate flex-1 font-mono text-[11px] text-zinc-700 dark:text-zinc-300">
                      {doc.name}
                    </span>
                    <span className="font-mono text-[10px] text-zinc-400">
                      {doc.chunk_count}
                    </span>
                  </label>
                );
              })}
            </div>
          )}
        </section>
      </aside>

      {/* Center Column: Streaming Chat */}
      <main className="flex min-h-0 flex-col overflow-hidden rounded-lg border border-zinc-200/90 bg-white dark:border-zinc-800/90 dark:bg-[#111113]">
        {/* Chat Sub-header */}
        <div className="flex items-center justify-between border-b border-zinc-200/80 px-4 py-2.5 dark:border-zinc-800/80">
          <div className="flex items-center gap-2 text-xs">
            <span className="font-semibold tracking-tight text-zinc-900 dark:text-zinc-100">
              Hybrid RAG 流式问答
            </span>
            <span className="rounded border border-zinc-200 bg-zinc-50 px-1.5 py-0.5 font-mono text-[10.5px] text-zinc-600 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400">
              {config.mode}
            </span>
            {config.doc_ids && config.doc_ids.length > 0 && (
              <span className="rounded border border-amber-500/30 bg-amber-500/10 px-1.5 py-0.5 font-mono text-[10.5px] text-amber-700 dark:text-amber-300">
                已限定 {config.doc_ids.length} 份文档
              </span>
            )}
          </div>
          <button
            type="button"
            onClick={handleClear}
            disabled={streaming || messages.length === 0}
            className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11.5px] text-zinc-500 transition-colors hover:bg-zinc-100 hover:text-rose-600 disabled:opacity-35 dark:text-zinc-400 dark:hover:bg-zinc-800 dark:hover:text-rose-400"
          >
            <Trash2 className="h-3.5 w-3.5" />
            清空会话
          </button>
        </div>

        {/* Messages */}
        <div className="flex-1 overflow-y-auto p-5 space-y-5">
          {messages.length === 0 ? (
            <div className="flex h-full flex-col items-center justify-center text-center py-12">
              <div className="flex h-11 w-11 items-center justify-center rounded-lg border border-zinc-200 bg-zinc-50 text-zinc-700 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-300">
                <Bot className="h-5 w-5" />
              </div>
              <h2 className="mt-3.5 text-sm font-semibold tracking-tight text-zinc-900 dark:text-zinc-100">
                开始体验企业级 Hybrid RAG 问答
              </h2>
              <p className="mt-1.5 max-w-md text-xs leading-relaxed text-zinc-500 dark:text-zinc-400">
                点击左侧任意示例问题，或输入技术故障码 / 架构问题。回答中的{" "}
                <code className="rounded border border-indigo-500/25 bg-indigo-500/10 px-1 py-0.5 font-mono text-[11px] text-indigo-700 dark:text-indigo-300">
                  [1][2]
                </code>{" "}
                引用胶囊可点击高亮原文，右侧 X 光面板将同步透视检索全链路。
              </p>
            </div>
          ) : (
            messages.map((msg) => {
              const isUser = msg.role === "user";
              const activeCiteIdx =
                expandedCitation?.messageId === msg.id
                  ? expandedCitation.citationIndex
                  : null;
              const expandedCitationItem =
                activeCiteIdx !== null
                  ? msg.citations.find((c) => c.citation_index === activeCiteIdx) ?? null
                  : null;

              return (
                <div
                  key={msg.id}
                  className={`flex gap-3 ${isUser ? "justify-end" : "justify-start"}`}
                >
                  {!isUser && (
                    <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-md border border-zinc-200 bg-zinc-50 text-indigo-600 dark:border-zinc-800 dark:bg-zinc-900 dark:text-indigo-400">
                      <Bot className="h-3.5 w-3.5" />
                    </div>
                  )}

                  <div
                    className={`max-w-[88%] rounded-lg px-4 py-3 ${
                      isUser
                        ? "border border-zinc-800 bg-zinc-900 text-zinc-50 dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-100"
                        : msg.refused
                          ? "border border-rose-500/30 bg-rose-500/5 dark:bg-rose-950/15"
                          : "border border-zinc-200/90 bg-zinc-50/50 dark:border-zinc-800/90 dark:bg-[#09090B]/60"
                    }`}
                  >
                    {isUser ? (
                      <p className="text-[13.5px] leading-relaxed whitespace-pre-wrap">{msg.content}</p>
                    ) : (
                      <>
                        {msg.refused && (
                          <div
                            data-testid="message-refusal-badge"
                            className="mb-2.5 inline-flex items-center gap-1.5 rounded border border-rose-500/30 bg-rose-500/10 px-2 py-0.5 text-[11px] font-medium text-rose-700 dark:text-rose-300"
                          >
                            <AlertOctagon className="h-3.5 w-3.5" />
                            低置信度拒答 · 已拦截潜在幻觉
                            {msg.refusalReason && (
                              <span className="font-mono opacity-80">({msg.refusalReason})</span>
                            )}
                          </div>
                        )}

                        {msg.content ? (
                          <CitationText
                            content={msg.content}
                            citations={msg.citations}
                            activeCitationIndex={activeCiteIdx}
                            onSelectCitation={(idx) => {
                              setSelectedMessageId(msg.id);
                              setExpandedCitation((prev) =>
                                prev?.messageId === msg.id && prev.citationIndex === idx
                                  ? null
                                  : { messageId: msg.id, citationIndex: idx },
                              );
                            }}
                          />
                        ) : (
                          <div className="flex items-center gap-2 text-xs text-zinc-400">
                            <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-indigo-500" />
                            正在检索与生成回答…
                          </div>
                        )}

                        {/* Quick Citation Pills */}
                        {msg.citations.length > 0 && (
                          <div className="mt-3 flex flex-wrap items-center gap-1.5 border-t border-zinc-200/80 pt-2.5 dark:border-zinc-800/80">
                            <span className="text-[10.5px] font-medium text-zinc-500 dark:text-zinc-400">
                              引用来源:
                            </span>
                            {msg.citations.map((c) => {
                              const active = activeCiteIdx === c.citation_index;
                              return (
                                <button
                                  key={c.chunk_id}
                                  type="button"
                                  onClick={() => {
                                    setSelectedMessageId(msg.id);
                                    setExpandedCitation((prev) =>
                                      prev?.messageId === msg.id &&
                                      prev.citationIndex === c.citation_index
                                        ? null
                                        : {
                                            messageId: msg.id,
                                            citationIndex: c.citation_index,
                                          },
                                    );
                                  }}
                                  className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 text-[11px] transition-colors ${
                                    active
                                      ? "border-indigo-600 bg-indigo-600 text-white"
                                      : "border-zinc-200 bg-white text-zinc-700 hover:border-indigo-500/40 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-300 dark:hover:border-indigo-400/40"
                                  }`}
                                >
                                  <span className="font-mono font-semibold">
                                    [{c.citation_index}]
                                  </span>
                                  <span className="max-w-[150px] truncate font-mono text-[10.5px]">
                                    {c.doc_name}
                                  </span>
                                </button>
                              );
                            })}
                          </div>
                        )}

                        {/* Expanded Citation Context Card */}
                        {expandedCitationItem && (
                          <CitationDetailCard
                            citation={expandedCitationItem}
                            onClose={() => setExpandedCitation(null)}
                          />
                        )}

                        {/* Metrics Footer */}
                        {!msg.streaming && (msg.ttftMs != null || msg.totalMs != null || msg.trace) && (
                          <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 border-t border-zinc-200/70 pt-2 text-[10.5px] text-zinc-500 dark:border-zinc-800/80 dark:text-zinc-400">
                            <div className="flex flex-wrap items-center gap-2.5 font-mono">
                              {msg.ttftMs != null && (
                                <span className="inline-flex items-center gap-1">
                                  <Zap className="h-3 w-3 text-amber-500" />
                                  TTFT {msg.ttftMs.toFixed(0)}ms
                                </span>
                              )}
                              {msg.totalMs != null && (
                                <span className="inline-flex items-center gap-1">
                                  <Clock className="h-3 w-3 text-zinc-400" />
                                  总计 {msg.totalMs.toFixed(0)}ms
                                </span>
                              )}
                              {msg.tokenUsage && (
                                <span>
                                  Tokens {msg.tokenUsage.total_tokens} ({msg.tokenUsage.prompt_tokens}+
                                  {msg.tokenUsage.completion_tokens})
                                </span>
                              )}
                              {msg.modelUsed && (
                                <span className="rounded border border-zinc-200/80 bg-zinc-100/70 px-1.5 py-0.5 text-[10px] dark:border-zinc-800 dark:bg-zinc-900">
                                  {msg.modelUsed}
                                </span>
                              )}
                            </div>

                            {msg.trace && (
                              <button
                                type="button"
                                onClick={() => setSelectedMessageId(msg.id)}
                                className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[11px] font-medium transition-colors ${
                                  activeMessage?.id === msg.id
                                    ? "bg-indigo-500/10 text-indigo-700 dark:text-indigo-300"
                                    : "hover:bg-zinc-200/60 dark:hover:bg-zinc-800"
                                }`}
                              >
                                <Eye className="h-3 w-3" />
                                X 光链路
                              </button>
                            )}
                          </div>
                        )}
                      </>
                    )}
                  </div>

                  {isUser && (
                    <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-md border border-zinc-200 bg-zinc-100 text-zinc-600 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400">
                      <User className="h-3.5 w-3.5" />
                    </div>
                  )}
                </div>
              );
            })
          )}
          <div ref={bottomRef} />
        </div>

        {/* Error Alert */}
        {error && (
          <div className="mx-4 mb-2 flex items-center gap-2 rounded-md border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-700 dark:text-rose-300">
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span className="flex-1 font-mono text-[11.5px]">{error}</span>
            <button
              type="button"
              onClick={() => setError(null)}
              className="text-xs underline"
            >
              关闭
            </button>
          </div>
        )}

        {/* Composer */}
        <div className="border-t border-zinc-200/80 bg-zinc-50/50 p-3 dark:border-zinc-800/80 dark:bg-[#09090B]/50">
          <div className="flex items-end gap-2">
            <textarea
              rows={2}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
                  e.preventDefault();
                  handleSend();
                }
              }}
              placeholder="输入技术问题、错误码或寄存器地址…（Ctrl/⌘ + Enter 发送）"
              className="flex-1 resize-none rounded-md border border-zinc-200 bg-white px-3 py-2 text-[13px] text-zinc-900 placeholder:text-zinc-400 focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500/30 dark:border-zinc-800 dark:bg-[#111113] dark:text-zinc-100"
            />
            {streaming ? (
              <button
                type="button"
                onClick={handleStop}
                className="inline-flex h-9 items-center gap-1.5 rounded-md bg-rose-600 px-3.5 text-xs font-medium text-white transition-colors hover:bg-rose-500"
              >
                <Square className="h-3.5 w-3.5 fill-current" />
                停止
              </button>
            ) : (
              <button
                type="button"
                onClick={() => handleSend()}
                disabled={!input.trim()}
                className="inline-flex h-9 items-center gap-1.5 rounded-md bg-indigo-600 px-4 text-xs font-medium text-white transition-colors hover:bg-indigo-500 disabled:opacity-40"
              >
                <Send className="h-3.5 w-3.5" />
                发送
              </button>
            )}
          </div>
        </div>
      </main>

      {/* Right Column: X-Ray Trace Panel */}
      <TraceXRayPanel
        trace={activeTrace}
        streaming={streaming}
        highlightedChunkId={highlightedChunkId}
      />
    </div>
  );
};

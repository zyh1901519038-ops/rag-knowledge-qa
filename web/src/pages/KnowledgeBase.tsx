import React, { useRef, useState } from "react";
import {
  AlertCircle,
  BookOpen,
  CheckCircle2,
  Database,
  Eye,
  FileCode2,
  FileText,
  Layers,
  Lock,
  RefreshCw,
  RotateCcw,
  Scissors,
  Trash2,
  UploadCloud,
} from "lucide-react";
import {
  ApiClientError,
  deleteDocument,
  getDocumentDetail,
  previewChunksFile,
  previewChunksJson,
  resetDemo,
  uploadDocument,
} from "../api/client";
import type {
  ChunkPreviewResponse,
  ChunkRecord,
  DemoStatusResponse,
  DocumentDetailResponse,
  DocumentRecord,
} from "../types/api";

interface KnowledgeBaseProps {
  docs: DocumentRecord[];
  demoStatus: DemoStatusResponse | null;
  onRefresh: () => Promise<void> | void;
}

const ACCEPTED_EXTENSIONS =
  ".pdf,.md,.txt,.log,.csv,.json,.py,.ts,.tsx,.js,.c,.h,.go,.rs";

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

interface ChunkListViewerProps {
  title: string;
  subtitle: string;
  chunks: ChunkRecord[];
  chunkSize: number;
  chunkOverlap: number;
  loading?: boolean;
}

const ChunkBoundaryVisualizer: React.FC<ChunkListViewerProps> = ({
  title,
  subtitle,
  chunks,
  chunkSize,
  chunkOverlap,
  loading = false,
}) => {
  return (
    <div
      data-testid="chunk-boundary-visualizer"
      className="flex h-full flex-col overflow-hidden rounded-lg border border-zinc-200/90 bg-white dark:border-zinc-800/90 dark:bg-[#111113]"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-zinc-200/80 px-4 py-3 dark:border-zinc-800/80">
        <div>
          <div className="flex items-center gap-2">
            <Scissors className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400" />
            <h3 className="text-[13px] font-semibold tracking-tight text-zinc-900 dark:text-zinc-100">
              {title}
            </h3>
          </div>
          <p className="mt-0.5 text-[11.5px] text-zinc-500 dark:text-zinc-400">{subtitle}</p>
        </div>
        <div className="flex flex-wrap items-center gap-1.5 font-mono text-[10.5px]">
          <span className="rounded border border-indigo-500/25 bg-indigo-500/10 px-2 py-0.5 text-indigo-700 dark:text-indigo-300">
            共 {chunks.length} 个分块
          </span>
          <span className="rounded border border-zinc-200 bg-zinc-50 px-2 py-0.5 text-zinc-600 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400">
            size={chunkSize}
          </span>
          <span className="rounded border border-amber-500/25 bg-amber-500/10 px-2 py-0.5 text-amber-700 dark:text-amber-300">
            overlap={chunkOverlap}
          </span>
        </div>
      </div>

      {/* Legend */}
      <div className="flex items-center gap-4 border-b border-zinc-100 bg-zinc-50/70 px-4 py-1.5 text-[11px] text-zinc-500 dark:border-zinc-800/70 dark:bg-[#09090B]/60 dark:text-zinc-400">
        <span className="inline-flex items-center gap-1.5">
          <span className="inline-block h-2.5 w-4 rounded-sm bg-amber-300/60 dark:bg-amber-400/30" />
          重叠窗口前缀 (<code className="font-mono text-[10px]">overlap_prefix_len</code>)
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="inline-block h-2.5 w-4 rounded-sm border border-zinc-300 bg-white dark:border-zinc-700 dark:bg-zinc-900" />
          当前块独立正文
        </span>
      </div>

      <div className="flex-1 overflow-y-auto p-4 space-y-3">
        {loading ? (
          <div className="flex items-center justify-center py-14 text-xs text-zinc-400">
            <RefreshCw className="mr-2 h-4 w-4 animate-spin" />
            正在解析与切分预览…
          </div>
        ) : chunks.length === 0 ? (
          <div className="flex flex-col items-center justify-center py-16 text-center text-xs text-zinc-400">
            <Layers className="h-7 w-7 opacity-40" />
            <p className="mt-2.5">选择左侧文档查看分块，或上传/粘贴文本预览切分边界</p>
          </div>
        ) : (
          chunks.map((chunk) => {
            const overlapLen = Math.max(
              0,
              Math.min(chunk.overlap_prefix_len ?? 0, chunk.text.length),
            );
            const overlapText = chunk.text.slice(0, overlapLen);
            const bodyText = chunk.text.slice(overlapLen);

            const locBadges: string[] = [];
            if (chunk.page_no !== null) locBadges.push(`P.${chunk.page_no}`);
            if (chunk.line_start !== null) {
              locBadges.push(
                chunk.line_end !== null && chunk.line_end !== chunk.line_start
                  ? `L${chunk.line_start}-${chunk.line_end}`
                  : `L${chunk.line_start}`,
              );
            }
            locBadges.push(`chars ${chunk.char_start}..${chunk.char_end}`);

            return (
              <article
                key={chunk.id || `${chunk.doc_id}-${chunk.chunk_index}`}
                data-testid={`chunk-card-${chunk.chunk_index}`}
                className="rounded-md border border-zinc-200/80 bg-zinc-50/40 p-3 text-xs dark:border-zinc-800/90 dark:bg-[#09090B]/60"
              >
                <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-zinc-200/70 dark:border-zinc-800/80">
                  <div className="flex flex-wrap items-center gap-1.5 min-w-0">
                    <span className="rounded bg-zinc-900 px-1.5 py-0.5 font-mono text-[10.5px] font-semibold text-white dark:bg-zinc-100 dark:text-zinc-950">
                      Chunk #{chunk.chunk_index}
                    </span>
                    {chunk.heading_path && (
                      <span className="inline-flex items-center gap-1 rounded border border-indigo-500/20 bg-indigo-500/10 px-1.5 py-0.5 text-[10.5px] font-medium text-indigo-700 dark:text-indigo-300">
                        <BookOpen className="h-3 w-3 shrink-0" />
                        {chunk.heading_path}
                      </span>
                    )}
                    {overlapLen > 0 && (
                      <span
                        data-testid={`overlap-badge-${chunk.chunk_index}`}
                        className="rounded border border-amber-500/25 bg-amber-500/10 px-1.5 py-0.5 font-mono text-[10px] font-medium text-amber-700 dark:text-amber-300"
                      >
                        重叠区 {overlapLen} 字
                      </span>
                    )}
                  </div>

                  <div className="flex items-center gap-1.5 font-mono text-[10px] text-zinc-500 dark:text-zinc-400">
                    {locBadges.map((b) => (
                      <span
                        key={b}
                        className="rounded border border-zinc-200/80 bg-white px-1.5 py-0.5 dark:border-zinc-800 dark:bg-zinc-900"
                      >
                        {b}
                      </span>
                    ))}
                    <span className="text-zinc-400">{chunk.text.length} 字</span>
                  </div>
                </div>

                <div className="mt-2.5 whitespace-pre-wrap font-mono text-[11.5px] leading-relaxed text-zinc-700 dark:text-zinc-300">
                  {overlapLen > 0 && (
                    <span className="rounded-sm bg-amber-300/55 px-0.5 text-zinc-950 dark:bg-amber-400/25 dark:text-amber-200">
                      {overlapText}
                    </span>
                  )}
                  <span>{bodyText}</span>
                </div>
              </article>
            );
          })
        )}
      </div>
    </div>
  );
};

export const KnowledgeBase: React.FC<KnowledgeBaseProps> = ({
  docs,
  demoStatus,
  onRefresh,
}) => {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [dragActive, setDragActive] = useState(false);

  // Upload & preview state
  const [inputMode, setInputMode] = useState<"file" | "paste">("file");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [pasteFilename, setPasteFilename] = useState("sample-runbook.md");
  const [pasteContent, setPasteContent] = useState("");
  const [chunkSize, setChunkSize] = useState(450);
  const [chunkOverlap, setChunkOverlap] = useState(80);

  const [previewResult, setPreviewResult] = useState<ChunkPreviewResponse | null>(null);
  const [selectedDocDetail, setSelectedDocDetail] = useState<DocumentDetailResponse | null>(
    null,
  );
  const [viewerMode, setViewerMode] = useState<"preview" | "doc">("doc");

  const [loadingPreview, setLoadingPreview] = useState(false);
  const [loadingDoc, setLoadingDoc] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [resetting, setResetting] = useState(false);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleSelectFile = async (file: File) => {
    setSelectedFile(file);
    setError(null);
    setStatusMsg(null);
    setViewerMode("preview");
    setLoadingPreview(true);
    try {
      const preview = await previewChunksFile(file, {
        chunk_size: chunkSize,
        chunk_overlap: chunkOverlap,
      });
      setPreviewResult(preview);
    } catch (err) {
      setError(err instanceof ApiClientError ? `[${err.code}] ${err.message}` : "切分预览失败");
    } finally {
      setLoadingPreview(false);
    }
  };

  const handleRunPreview = async () => {
    setError(null);
    setStatusMsg(null);
    setViewerMode("preview");
    setLoadingPreview(true);
    try {
      if (inputMode === "file") {
        if (!selectedFile) {
          setError("请先选择一个文件再预览切分");
          return;
        }
        const preview = await previewChunksFile(selectedFile, {
          chunk_size: chunkSize,
          chunk_overlap: chunkOverlap,
        });
        setPreviewResult(preview);
      } else {
        if (!pasteContent.trim()) {
          setError("请先输入或粘贴文本内容");
          return;
        }
        const preview = await previewChunksJson({
          filename: pasteFilename.trim() || "snippet.md",
          content: pasteContent,
          chunk_size: chunkSize,
          chunk_overlap: chunkOverlap,
        });
        setPreviewResult(preview);
      }
    } catch (err) {
      setError(err instanceof ApiClientError ? `[${err.code}] ${err.message}` : "切分预览失败");
    } finally {
      setLoadingPreview(false);
    }
  };

  const handleUpload = async () => {
    setError(null);
    setStatusMsg(null);
    let fileToUpload = selectedFile;
    if (inputMode === "paste") {
      if (!pasteContent.trim()) {
        setError("请先输入文本内容");
        return;
      }
      fileToUpload = new File([pasteContent], pasteFilename.trim() || "snippet.md", {
        type: "text/plain",
      });
    }
    if (!fileToUpload) {
      setError("请先拖拽或选择要上传的文件");
      return;
    }

    setUploading(true);
    try {
      const res = await uploadDocument(fileToUpload, {
        chunk_size: chunkSize,
        chunk_overlap: chunkOverlap,
      });
      setStatusMsg(
        res.message || `已入库「${res.document.name}」（${res.document.chunk_count} 个分块）`,
      );
      setSelectedDocDetail({
        document: res.document,
        chunks: res.chunks_preview,
      });
      setViewerMode("doc");
      setSelectedFile(null);
      await onRefresh();
    } catch (err) {
      setError(err instanceof ApiClientError ? `[${err.code}] ${err.message}` : "上传入库失败");
    } finally {
      setUploading(false);
    }
  };

  const handleInspectDoc = async (doc: DocumentRecord) => {
    setError(null);
    setViewerMode("doc");
    setLoadingDoc(true);
    try {
      const detail = await getDocumentDetail(doc.id);
      setSelectedDocDetail(detail);
    } catch (err) {
      setError(
        err instanceof ApiClientError ? `[${err.code}] ${err.message}` : "获取文档分块失败",
      );
    } finally {
      setLoadingDoc(false);
    }
  };

  const handleDeleteDoc = async (doc: DocumentRecord) => {
    setError(null);
    setStatusMsg(null);
    setDeletingId(doc.id);
    try {
      await deleteDocument(doc.id);
      setStatusMsg(`已删除文档「${doc.name}」`);
      if (selectedDocDetail?.document.id === doc.id) {
        setSelectedDocDetail(null);
      }
      await onRefresh();
    } catch (err) {
      setError(err instanceof ApiClientError ? `[${err.code}] ${err.message}` : "删除失败");
    } finally {
      setDeletingId(null);
    }
  };

  const handleResetDemo = async () => {
    setError(null);
    setStatusMsg(null);
    setResetting(true);
    try {
      const res = await resetDemo();
      setStatusMsg(
        `演示环境已重置：清除 ${res.deleted_custom_docs} 份自定义文档、${res.cleared_messages} 条对话，保留 ${res.preset_docs} 套预置知识库。`,
      );
      setSelectedDocDetail(null);
      await onRefresh();
    } catch (err) {
      setError(
        err instanceof ApiClientError ? `[${err.code}] ${err.message}` : "重置演示环境失败",
      );
    } finally {
      setResetting(false);
    }
  };

  const totalChunks = docs.reduce((acc, d) => acc + d.chunk_count, 0);
  const presetCount = docs.filter((d) => d.is_preset).length;

  return (
    <div className="mx-auto max-w-[1600px] px-5 py-4 space-y-4">
      {/* Top Action Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-zinc-200/90 bg-white px-4 py-3 dark:border-zinc-800/90 dark:bg-[#111113]">
        <div className="flex flex-wrap items-center gap-3">
          <div className="flex h-8 w-8 items-center justify-center rounded-md border border-zinc-200 bg-zinc-50 text-indigo-600 dark:border-zinc-800 dark:bg-zinc-900 dark:text-indigo-400">
            <Database className="h-4 w-4" />
          </div>
          <div>
            <h1 className="text-sm font-semibold tracking-tight text-zinc-900 dark:text-zinc-100">
              知识库管理与结构感知切分预览
            </h1>
            <p className="mt-0.5 font-mono text-[11px] text-zinc-500 dark:text-zinc-400">
              共 {docs.length} 份文档（预置 {presetCount} 份 / 自定义{" "}
              {Math.max(0, docs.length - presetCount)} 份）· {totalChunks} 个分块
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => onRefresh()}
            className="inline-flex items-center gap-1.5 rounded-md border border-zinc-200 bg-white px-3 py-1.5 text-xs font-medium text-zinc-700 transition-colors hover:bg-zinc-50 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-300 dark:hover:bg-zinc-800"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            刷新列表
          </button>
          <button
            type="button"
            onClick={handleResetDemo}
            disabled={resetting}
            data-testid="reset-demo-btn"
            className="inline-flex items-center gap-1.5 rounded-md border border-amber-500/30 bg-amber-500/10 px-3 py-1.5 text-xs font-medium text-amber-800 transition-colors hover:bg-amber-500/15 disabled:opacity-50 dark:text-amber-300 dark:hover:bg-amber-500/20"
          >
            <RotateCcw className={`h-3.5 w-3.5 ${resetting ? "animate-spin" : ""}`} />
            {resetting ? "重置中…" : "重置演示环境"}
          </button>
        </div>
      </div>

      {/* Feedback Banners */}
      {error && (
        <div className="flex items-center gap-2 rounded-md border border-rose-500/30 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-700 dark:text-rose-300">
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span className="flex-1 font-mono text-[11.5px]">{error}</span>
          <button type="button" onClick={() => setError(null)} className="underline">
            关闭
          </button>
        </div>
      )}
      {statusMsg && (
        <div className="flex items-center gap-2 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-700 dark:text-emerald-300">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span className="flex-1">{statusMsg}</span>
          <button type="button" onClick={() => setStatusMsg(null)} className="underline">
            关闭
          </button>
        </div>
      )}

      {/* Main 2-column Grid */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-[430px_minmax(0,1fr)]">
        {/* Left Column: Uploader + Document List */}
        <div className="space-y-4">
          {/* Upload & Chunking Config Card */}
          <section className="rounded-lg border border-zinc-200/90 bg-white p-4 dark:border-zinc-800/90 dark:bg-[#111113]">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-zinc-900 dark:text-zinc-100">
                <UploadCloud className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400" />
                文档摄入与上传前切分预览
              </h2>
              <div className="flex rounded-md border border-zinc-200/80 bg-zinc-100/70 p-0.5 text-[11px] dark:border-zinc-800 dark:bg-zinc-900">
                <button
                  type="button"
                  onClick={() => setInputMode("file")}
                  className={`rounded px-2 py-0.5 font-medium transition-colors ${
                    inputMode === "file"
                      ? "bg-white text-zinc-900 shadow-sm dark:bg-zinc-800 dark:text-zinc-100"
                      : "text-zinc-500 dark:text-zinc-400"
                  }`}
                >
                  文件拖拽
                </button>
                <button
                  type="button"
                  onClick={() => setInputMode("paste")}
                  className={`rounded px-2 py-0.5 font-medium transition-colors ${
                    inputMode === "paste"
                      ? "bg-white text-zinc-900 shadow-sm dark:bg-zinc-800 dark:text-zinc-100"
                      : "text-zinc-500 dark:text-zinc-400"
                  }`}
                >
                  粘贴文本
                </button>
              </div>
            </div>

            {inputMode === "file" ? (
              <div
                onDragOver={(e) => {
                  e.preventDefault();
                  setDragActive(true);
                }}
                onDragLeave={() => setDragActive(false)}
                onDrop={(e) => {
                  e.preventDefault();
                  setDragActive(false);
                  const f = e.dataTransfer.files?.[0];
                  if (f) handleSelectFile(f);
                }}
                onClick={() => fileInputRef.current?.click()}
                className={`cursor-pointer rounded-md border border-dashed p-5 text-center transition-colors ${
                  dragActive
                    ? "border-indigo-500 bg-indigo-500/5"
                    : "border-zinc-300 bg-zinc-50/70 hover:border-indigo-400 dark:border-zinc-700 dark:bg-[#09090B]/60"
                }`}
              >
                <input
                  ref={fileInputRef}
                  type="file"
                  accept={ACCEPTED_EXTENSIONS}
                  className="hidden"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) handleSelectFile(f);
                  }}
                />
                <UploadCloud className="mx-auto h-6 w-6 text-zinc-400" />
                {selectedFile ? (
                  <div className="mt-2">
                    <p className="font-mono text-xs font-medium text-zinc-900 dark:text-zinc-100">
                      {selectedFile.name}
                    </p>
                    <p className="mt-0.5 font-mono text-[10.5px] text-zinc-500">
                      {formatBytes(selectedFile.size)}
                    </p>
                  </div>
                ) : (
                  <div className="mt-2">
                    <p className="text-xs font-medium text-zinc-700 dark:text-zinc-300">
                      拖拽文件到此处，或点击选择文件
                    </p>
                    <p className="mt-1 font-mono text-[10px] text-zinc-400">
                      支持 .pdf / .md / .txt / .py / .ts / .c / .h / .go / .rs
                    </p>
                  </div>
                )}
              </div>
            ) : (
              <div className="space-y-2">
                <input
                  type="text"
                  value={pasteFilename}
                  onChange={(e) => setPasteFilename(e.target.value)}
                  placeholder="文件名（如 runbook.md）"
                  className="w-full rounded-md border border-zinc-200 bg-white px-2.5 py-1.5 font-mono text-xs text-zinc-900 focus:border-indigo-500 focus:outline-none dark:border-zinc-800 dark:bg-[#09090B] dark:text-zinc-100"
                />
                <textarea
                  rows={4}
                  value={pasteContent}
                  onChange={(e) => setPasteContent(e.target.value)}
                  placeholder="粘贴 Markdown / 代码 / 技术文档内容，实时预览结构感知切分边界…"
                  className="w-full resize-none rounded-md border border-zinc-200 bg-white p-2.5 font-mono text-xs text-zinc-900 focus:border-indigo-500 focus:outline-none dark:border-zinc-800 dark:bg-[#09090B] dark:text-zinc-100"
                />
              </div>
            )}

            {/* Chunk Sliders */}
            <div className="mt-3.5 grid grid-cols-2 gap-3 text-xs">
              <div>
                <div className="flex justify-between text-[11px]">
                  <span className="text-zinc-600 dark:text-zinc-400">分块大小 chunk_size</span>
                  <span className="font-mono font-semibold text-zinc-900 dark:text-zinc-100">
                    {chunkSize}
                  </span>
                </div>
                <input
                  type="range"
                  min={150}
                  max={1200}
                  step={50}
                  value={chunkSize}
                  onChange={(e) => setChunkSize(Number(e.target.value))}
                  className="mt-1.5 w-full"
                />
              </div>
              <div>
                <div className="flex justify-between text-[11px]">
                  <span className="text-zinc-600 dark:text-zinc-400">重叠窗口 overlap</span>
                  <span className="font-mono font-semibold text-amber-600 dark:text-amber-400">
                    {chunkOverlap}
                  </span>
                </div>
                <input
                  type="range"
                  min={0}
                  max={250}
                  step={10}
                  value={chunkOverlap}
                  onChange={(e) => setChunkOverlap(Number(e.target.value))}
                  className="mt-1.5 w-full"
                />
              </div>
            </div>

            <div className="mt-3.5 flex items-center gap-2">
              <button
                type="button"
                onClick={handleRunPreview}
                disabled={loadingPreview}
                className="flex-1 inline-flex items-center justify-center gap-1.5 rounded-md border border-zinc-200 bg-white px-3 py-1.5 text-xs font-medium text-zinc-700 transition-colors hover:border-zinc-300 hover:bg-zinc-50 disabled:opacity-50 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-200 dark:hover:bg-zinc-800"
              >
                <Eye className="h-3.5 w-3.5" />
                {loadingPreview ? "切分预览中…" : "预览切分边界"}
              </button>
              <button
                type="button"
                onClick={handleUpload}
                disabled={uploading}
                className="flex-1 inline-flex items-center justify-center gap-1.5 rounded-md bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white transition-colors hover:bg-indigo-500 disabled:opacity-50"
              >
                <UploadCloud className="h-3.5 w-3.5" />
                {uploading ? "入库中…" : "确认上传入库"}
              </button>
            </div>
          </section>

          {/* Document Inventory */}
          <section className="rounded-lg border border-zinc-200/90 bg-white p-4 dark:border-zinc-800/90 dark:bg-[#111113]">
            <h2 className="mb-3 flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-zinc-900 dark:text-zinc-100">
              <span>已入库文档列表 ({docs.length})</span>
              {demoStatus?.public_demo_mode && (
                <span className="font-mono text-[10px] font-normal normal-case text-zinc-500">
                  上限 {demoStatus.current_custom_docs}/{demoStatus.max_custom_docs} 自定义
                </span>
              )}
            </h2>

            {docs.length === 0 ? (
              <p className="py-8 text-center text-xs text-zinc-400">暂无文档</p>
            ) : (
              <div className="max-h-[420px] space-y-2 overflow-y-auto pr-1">
                {docs.map((doc) => {
                  const isSelected =
                    viewerMode === "doc" && selectedDocDetail?.document.id === doc.id;
                  const readonlyLocked =
                    doc.is_preset && (demoStatus?.preset_docs_readonly ?? false);

                  return (
                    <div
                      key={doc.id}
                      data-testid={`doc-row-${doc.id}`}
                      className={`group rounded-md border p-3 transition-colors ${
                        isSelected
                          ? "border-indigo-500/60 bg-indigo-500/5 dark:border-indigo-400/60 dark:bg-indigo-500/10"
                          : "border-zinc-200/80 bg-zinc-50/40 hover:border-zinc-300 dark:border-zinc-800/90 dark:bg-[#09090B]/50 dark:hover:border-zinc-700"
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <button
                          type="button"
                          onClick={() => handleInspectDoc(doc)}
                          className="flex min-w-0 flex-1 items-start gap-2.5 text-left"
                        >
                          {[".py", ".ts", ".tsx", ".js", ".c", ".h", ".go", ".rs"].includes(
                            doc.file_type,
                          ) ? (
                            <FileCode2 className="mt-0.5 h-4 w-4 shrink-0 text-indigo-500" />
                          ) : (
                            <FileText className="mt-0.5 h-4 w-4 shrink-0 text-zinc-400" />
                          )}
                          <div className="min-w-0 flex-1">
                            <div className="flex flex-wrap items-center gap-1.5">
                              <span className="truncate font-mono text-xs font-medium text-zinc-900 dark:text-zinc-100">
                                {doc.name}
                              </span>
                              {doc.is_preset && (
                                <span
                                  data-testid={`preset-badge-${doc.id}`}
                                  className="inline-flex items-center gap-0.5 rounded border border-indigo-500/25 bg-indigo-500/10 px-1.5 py-0.5 text-[10px] font-medium text-indigo-700 dark:text-indigo-300"
                                >
                                  预置知识库
                                </span>
                              )}
                              {readonlyLocked && (
                                <span
                                  title="公网演示模式下预置文档只读"
                                  className="inline-flex items-center gap-0.5 rounded border border-zinc-200 bg-zinc-100 px-1.5 py-0.5 text-[10px] text-zinc-500 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400"
                                >
                                  <Lock className="h-2.5 w-2.5" />
                                  只读
                                </span>
                              )}
                            </div>
                            <div className="mt-1 flex flex-wrap items-center gap-2 font-mono text-[10.5px] text-zinc-500 dark:text-zinc-400">
                              <span>{doc.chunk_count} chunks</span>
                              <span className="text-zinc-300 dark:text-zinc-700">·</span>
                              <span>{formatBytes(doc.size_bytes)}</span>
                              <span className="text-zinc-300 dark:text-zinc-700">·</span>
                              <span>
                                {doc.chunk_size}/{doc.chunk_overlap}
                              </span>
                            </div>
                          </div>
                        </button>

                        <button
                          type="button"
                          disabled={readonlyLocked || deletingId === doc.id}
                          onClick={() => handleDeleteDoc(doc)}
                          title={readonlyLocked ? "预置知识库在演示模式下不可删除" : "删除文档"}
                          aria-label={`删除 ${doc.name}`}
                          className="rounded-md p-1.5 text-zinc-400 transition-colors hover:bg-rose-500/10 hover:text-rose-600 disabled:cursor-not-allowed disabled:opacity-30 dark:hover:text-rose-400"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </section>
        </div>

        {/* Right Column: Chunk Boundary Visualizer */}
        <div className="min-h-[580px]">
          {viewerMode === "preview" && previewResult ? (
            <ChunkBoundaryVisualizer
              title={`上传前切分预览 · ${previewResult.filename}`}
              subtitle={`文件类型 ${previewResult.file_type} · 尚未写入数据库，可继续微调 chunk_size / overlap`}
              chunks={previewResult.chunks}
              chunkSize={previewResult.chunk_size}
              chunkOverlap={previewResult.chunk_overlap}
              loading={loadingPreview}
            />
          ) : selectedDocDetail ? (
            <ChunkBoundaryVisualizer
              title={`文档分块详情 · ${selectedDocDetail.document.name}`}
              subtitle={`模型 ${selectedDocDetail.document.embed_model} · ${
                selectedDocDetail.document.is_preset ? "预置知识库" : "自定义上传文档"
              }`}
              chunks={selectedDocDetail.chunks}
              chunkSize={selectedDocDetail.document.chunk_size}
              chunkOverlap={selectedDocDetail.document.chunk_overlap}
              loading={loadingDoc}
            />
          ) : (
            <ChunkBoundaryVisualizer
              title="切分边界实时预览器"
              subtitle="点击左侧任意已入库文档，或拖拽/粘贴文本查看结构感知分块与重叠区高亮"
              chunks={[]}
              chunkSize={chunkSize}
              chunkOverlap={chunkOverlap}
              loading={loadingPreview || loadingDoc}
            />
          )}
        </div>
      </div>
    </div>
  );
};

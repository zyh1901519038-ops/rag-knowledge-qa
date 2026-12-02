import React, { useMemo } from "react";
import { BookOpen, FileText, Hash, X } from "lucide-react";
import type { CitationItem } from "../types/api";

/**
 * Escapes regex metacharacters safely so matched_terms never break RegExp.
 */
function escapeRegExp(str: string): string {
  return str.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/**
 * Highlights matched_terms inside plain text using pure React nodes (zero XSS risk).
 */
export function highlightMatchedTerms(
  text: string,
  matchedTerms: string[] | undefined,
): React.ReactNode {
  if (!text) return null;
  const terms = (matchedTerms ?? [])
    .map((t) => t.trim())
    .filter((t) => t.length > 0);
  if (terms.length === 0) return text;

  // Sort longer terms first so multi-char error codes match before sub-tokens
  const sorted = Array.from(new Set(terms)).sort((a, b) => b.length - a.length);
  const pattern = new RegExp(`(${sorted.map(escapeRegExp).join("|")})`, "gi");
  const lowerSet = new Set(sorted.map((t) => t.toLowerCase()));

  const parts = text.split(pattern);
  return parts.map((part, idx) => {
    if (lowerSet.has(part.toLowerCase())) {
      return (
        <mark
          key={idx}
          className="rounded-sm bg-amber-300/60 px-0.5 font-medium text-zinc-950 dark:bg-amber-400/25 dark:text-amber-200"
        >
          {part}
        </mark>
      );
    }
    return <React.Fragment key={idx}>{part}</React.Fragment>;
  });
}

interface CitationTextProps {
  content: string;
  citations: CitationItem[];
  activeCitationIndex: number | null;
  onSelectCitation?: (citationIndex: number) => void;
}

/**
 * Renders assistant answer text with clickable inline [1][2] citation capsules
 * and safe inline code/bold formatting. Never uses dangerouslySetInnerHTML.
 */
export const CitationText: React.FC<CitationTextProps> = ({
  content,
  citations,
  activeCitationIndex,
  onSelectCitation,
}) => {
  const citationMap = useMemo(() => {
    const map = new Map<number, CitationItem>();
    for (const c of citations) {
      map.set(c.citation_index, c);
    }
    return map;
  }, [citations]);

  const renderInline = (line: string, lineKey: number) => {
    // Match [1], `inline code`, or **bold**
    const tokenRegex = /(\[\d+\]|`[^`]+`|\*\*[^*]+\*\*)/g;
    const segments = line.split(tokenRegex);

    return segments.map((seg, segIdx) => {
      const key = `${lineKey}-${segIdx}`;
      const citeMatch = /^\[(\d+)\]$/.exec(seg);
      if (citeMatch) {
        const idx = Number(citeMatch[1]);
        const item = citationMap.get(idx);
        const isActive = activeCitationIndex === idx;
        return (
          <button
            key={key}
            type="button"
            data-testid={`citation-capsule-${idx}`}
            title={
              item
                ? `[${idx}] ${item.doc_name}${item.heading_path ? ` · ${item.heading_path}` : ""}`
                : `引用 [${idx}]`
            }
            onClick={() => onSelectCitation?.(idx)}
            className={`mx-0.5 inline-flex items-center justify-center rounded px-1.5 py-0.5 text-[11px] font-mono font-medium align-baseline transition-colors ${
              isActive
                ? "bg-indigo-600 text-white ring-1 ring-indigo-500"
                : item
                  ? "border border-indigo-500/25 bg-indigo-500/10 text-indigo-700 hover:bg-indigo-500/20 dark:border-indigo-400/25 dark:bg-indigo-500/15 dark:text-indigo-300 dark:hover:bg-indigo-500/25"
                  : "border border-zinc-200 bg-zinc-100 text-zinc-500 dark:border-zinc-800 dark:bg-zinc-800 dark:text-zinc-400"
            }`}
          >
            [{idx}]
          </button>
        );
      }

      if (seg.startsWith("`") && seg.endsWith("`") && seg.length > 2) {
        return (
          <code
            key={key}
            className="rounded border border-zinc-200/80 bg-zinc-100/80 px-1 py-0.5 font-mono text-[0.85em] text-zinc-800 dark:border-zinc-800 dark:bg-zinc-800/80 dark:text-indigo-300"
          >
            {seg.slice(1, -1)}
          </code>
        );
      }

      if (seg.startsWith("**") && seg.endsWith("**") && seg.length > 4) {
        return (
          <strong key={key} className="font-semibold text-zinc-900 dark:text-zinc-100">
            {seg.slice(2, -2)}
          </strong>
        );
      }

      return <React.Fragment key={key}>{seg}</React.Fragment>;
    });
  };

  const lines = content.split("\n");
  return (
    <div className="space-y-1.5 text-[13.5px] leading-relaxed text-zinc-800 dark:text-zinc-200 break-words">
      {lines.map((line, idx) =>
        line.trim() === "" ? (
          <div key={idx} className="h-1" />
        ) : (
          <p key={idx} className="whitespace-pre-wrap">
            {renderInline(line, idx)}
          </p>
        ),
      )}
    </div>
  );
};

interface CitationDetailCardProps {
  citation: CitationItem;
  onClose?: () => void;
}

export const CitationDetailCard: React.FC<CitationDetailCardProps> = ({
  citation,
  onClose,
}) => {
  const locationParts: string[] = [];
  if (citation.page_no !== null) locationParts.push(`P.${citation.page_no}`);
  if (citation.line_start !== null) {
    locationParts.push(
      citation.line_end !== null && citation.line_end !== citation.line_start
        ? `L${citation.line_start}-${citation.line_end}`
        : `L${citation.line_start}`,
    );
  }
  locationParts.push(`Chunk #${citation.chunk_index}`);

  return (
    <div
      data-testid="citation-detail-card"
      className="mt-3 rounded-lg border border-indigo-500/30 bg-zinc-50/90 p-3 text-xs dark:border-indigo-500/30 dark:bg-[#09090B]/90"
    >
      <div className="flex items-start justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5 min-w-0">
          <span className="inline-flex items-center rounded bg-indigo-600 px-1.5 py-0.5 font-mono text-[10.5px] font-medium text-white">
            [{citation.citation_index}]
          </span>
          <span className="inline-flex items-center gap-1 font-mono text-[11.5px] font-medium text-zinc-900 dark:text-zinc-100 truncate">
            <FileText className="h-3.5 w-3.5 text-zinc-400 shrink-0" />
            {citation.doc_name}
          </span>
          {citation.heading_path && (
            <span className="inline-flex items-center gap-1 rounded border border-zinc-200/80 bg-white px-1.5 py-0.5 text-[11px] text-zinc-600 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-300">
              <BookOpen className="h-3 w-3 text-zinc-400 shrink-0" />
              {citation.heading_path}
            </span>
          )}
          <span className="inline-flex items-center gap-0.5 rounded border border-zinc-200/80 bg-white px-1.5 py-0.5 font-mono text-[10.5px] text-zinc-600 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400">
            <Hash className="h-2.5 w-2.5" />
            {locationParts.join(" · ")}
          </span>
          <span className="rounded border border-emerald-500/25 bg-emerald-500/10 px-1.5 py-0.5 font-mono text-[10.5px] font-medium text-emerald-700 dark:text-emerald-400">
            Score {citation.score.toFixed(3)}
          </span>
        </div>
        {onClose && (
          <button
            type="button"
            onClick={onClose}
            aria-label="关闭引用预览"
            className="rounded-md p-1 text-zinc-400 transition-colors hover:bg-zinc-200/60 hover:text-zinc-700 dark:hover:bg-zinc-800 dark:hover:text-zinc-200"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        )}
      </div>

      {citation.matched_terms.length > 0 && (
        <div className="mt-2 flex flex-wrap items-center gap-1">
          <span className="text-[10.5px] text-zinc-500 dark:text-zinc-400">命中词:</span>
          {citation.matched_terms.map((term, i) => (
            <span
              key={`${term}-${i}`}
              className="rounded border border-amber-500/25 bg-amber-500/10 px-1.5 py-0.5 font-mono text-[10.5px] text-amber-800 dark:text-amber-300"
            >
              {term}
            </span>
          ))}
        </div>
      )}

      <div className="mt-2 max-h-48 overflow-y-auto rounded-md border border-zinc-200/80 bg-white p-2.5 font-mono text-[11.5px] leading-relaxed text-zinc-700 whitespace-pre-wrap dark:border-zinc-800 dark:bg-zinc-900/70 dark:text-zinc-300">
        {highlightMatchedTerms(citation.text, citation.matched_terms)}
      </div>
    </div>
  );
};

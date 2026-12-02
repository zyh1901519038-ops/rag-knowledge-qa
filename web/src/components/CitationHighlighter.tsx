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
          className="rounded bg-amber-300/70 px-0.5 text-slate-950 dark:bg-amber-400/30 dark:text-amber-200 font-medium"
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
            className={`mx-0.5 inline-flex items-center justify-center rounded-full px-1.5 py-0.5 text-[11px] font-mono font-semibold align-baseline transition-colors ${
              isActive
                ? "bg-indigo-600 text-white ring-2 ring-indigo-400/60"
                : item
                  ? "bg-indigo-500/15 text-indigo-700 hover:bg-indigo-500/25 dark:bg-indigo-400/20 dark:text-indigo-300 dark:hover:bg-indigo-400/35"
                  : "bg-slate-200 text-slate-600 dark:bg-slate-800 dark:text-slate-400"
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
            className="rounded bg-slate-200/80 px-1 py-0.5 font-mono text-[0.85em] text-indigo-700 dark:bg-slate-800 dark:text-indigo-300"
          >
            {seg.slice(1, -1)}
          </code>
        );
      }

      if (seg.startsWith("**") && seg.endsWith("**") && seg.length > 4) {
        return (
          <strong key={key} className="font-semibold text-slate-900 dark:text-white">
            {seg.slice(2, -2)}
          </strong>
        );
      }

      return <React.Fragment key={key}>{seg}</React.Fragment>;
    });
  };

  const lines = content.split("\n");
  return (
    <div className="space-y-1.5 text-sm leading-relaxed text-slate-800 dark:text-slate-200 break-words">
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
      className="mt-3 rounded-xl border border-indigo-200 bg-indigo-50/60 p-3 text-xs dark:border-indigo-500/30 dark:bg-indigo-950/30"
    >
      <div className="flex items-start justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5 min-w-0">
          <span className="inline-flex items-center rounded-full bg-indigo-600 px-2 py-0.5 font-mono text-[11px] font-semibold text-white">
            [{citation.citation_index}]
          </span>
          <span className="inline-flex items-center gap-1 font-semibold text-slate-900 dark:text-slate-100 truncate">
            <FileText className="h-3.5 w-3.5 text-indigo-500 shrink-0" />
            {citation.doc_name}
          </span>
          {citation.heading_path && (
            <span className="inline-flex items-center gap-1 rounded bg-white/80 px-1.5 py-0.5 text-slate-600 dark:bg-slate-900/70 dark:text-slate-300">
              <BookOpen className="h-3 w-3 text-slate-400 shrink-0" />
              {citation.heading_path}
            </span>
          )}
          <span className="inline-flex items-center gap-0.5 rounded bg-slate-200/70 px-1.5 py-0.5 font-mono text-[11px] text-slate-700 dark:bg-slate-800 dark:text-slate-300">
            <Hash className="h-3 w-3" />
            {locationParts.join(" · ")}
          </span>
          <span className="rounded bg-emerald-500/15 px-1.5 py-0.5 font-mono text-[11px] font-medium text-emerald-700 dark:text-emerald-300">
            Score {citation.score.toFixed(3)}
          </span>
        </div>
        {onClose && (
          <button
            type="button"
            onClick={onClose}
            aria-label="关闭引用预览"
            className="rounded p-1 text-slate-400 hover:bg-slate-200/60 hover:text-slate-700 dark:hover:bg-slate-800 dark:hover:text-slate-200"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        )}
      </div>

      {citation.matched_terms.length > 0 && (
        <div className="mt-2 flex flex-wrap items-center gap-1">
          <span className="text-[11px] text-slate-500 dark:text-slate-400">命中词：</span>
          {citation.matched_terms.map((term, i) => (
            <span
              key={`${term}-${i}`}
              className="rounded bg-amber-300/60 px-1.5 py-0.5 font-mono text-[11px] text-slate-900 dark:bg-amber-400/20 dark:text-amber-200"
            >
              {term}
            </span>
          ))}
        </div>
      )}

      <div className="mt-2 max-h-48 overflow-y-auto rounded-lg border border-slate-200/80 bg-white/90 p-2.5 font-mono text-xs leading-relaxed text-slate-700 whitespace-pre-wrap dark:border-slate-800 dark:bg-slate-950/70 dark:text-slate-300">
        {highlightMatchedTerms(citation.text, citation.matched_terms)}
      </div>
    </div>
  );
};

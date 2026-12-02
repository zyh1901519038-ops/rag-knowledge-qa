"""Markdown and zero-CDN single-file HTML report generation.

Both renderers consume the frozen ``EvalRunDetail`` contract and are pure
functions, which keeps them easy to unit-test and reuse from the FastAPI layer.
The HTML report embeds all CSS and inline SVG charts - no external CDN, font,
script, or image requests are made.
"""

from __future__ import annotations

import html
import math
import re
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

from app.schemas import EvalCaseResult, EvalRunDetail, StrategyMetrics

__all__ = [
    "render_html_report",
    "render_markdown_report",
    "render_report",
    "write_reports",
]

_QUALITY_GROUPS: tuple[tuple[str, str], ...] = (
    ("Recall@3", "recall_at_3"),
    ("Recall@5", "recall_at_5"),
    ("MRR", "mrr"),
    ("Refusal Acc.", "refusal_accuracy"),
    ("Citation Faith.", "citation_faithfulness"),
)

_MODE_COLORS = ("#2563eb", "#16a34a", "#d97706", "#7c3aed")
_MODE_LABELS = {
    "vector_only": "Vector Only",
    "bm25_only": "BM25 Only",
    "hybrid_rrf": "Hybrid RRF",
    "hybrid_rerank": "Hybrid + Rerank",
}
_CATEGORY_ORDER = ("exact_code", "semantic_paraphrase", "cross_section", "refusal")

_STEM_SANITIZER = re.compile(r"[^A-Za-z0-9._-]+")


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _unique_cases(detail: EvalRunDetail) -> list[EvalCaseResult]:
    """One result per case_id, preserving first-seen order."""
    seen: set[str] = set()
    unique: list[EvalCaseResult] = []
    for result in detail.case_results:
        if result.case_id not in seen:
            seen.add(result.case_id)
            unique.append(result)
    return unique


def _category_summary(detail: EvalRunDetail) -> str:
    counts = Counter(case.category for case in _unique_cases(detail))
    order = {category: index for index, category in enumerate(_CATEGORY_ORDER)}
    return " · ".join(
        f"{category} {counts[category]}"
        for category in sorted(counts, key=lambda item: (order.get(item, 99), item))
    )


def _answerable_count(detail: EvalRunDetail) -> int:
    return sum(1 for case in _unique_cases(detail) if not case.should_refuse)


def _best_mode(metrics: Sequence[StrategyMetrics], attribute: str) -> StrategyMetrics | None:
    if not metrics:
        return None
    return max(metrics, key=lambda metric: float(getattr(metric, attribute)))


def _best_value(metrics: Sequence[StrategyMetrics], attribute: str) -> float:
    return max((float(getattr(metric, attribute)) for metric in metrics), default=0.0)


def _best_modes(
    metrics: Sequence[StrategyMetrics],
    attribute: str,
) -> list[StrategyMetrics]:
    best = _best_value(metrics, attribute)
    return [
        metric
        for metric in metrics
        if abs(float(getattr(metric, attribute)) - best) <= 1e-9
    ]


def _mode_label(mode: str) -> str:
    return _MODE_LABELS.get(mode, mode)


def _fmt_metric(value: float) -> str:
    return f"{value:.4f}"


def _fmt_ms(value: float) -> str:
    if value < 1.0:
        return f"{value:.4f}"
    if value < 10.0:
        return f"{value:.2f}"
    return f"{value:.1f}"


def _fmt_ms_axis(value: float, max_value: float) -> str:
    if max_value < 1.0:
        return f"{value:.4f}"
    if max_value < 10.0:
        return f"{value:.2f}"
    return f"{value:.0f}"


def _truncate(text: str, limit: int) -> str:
    compact = " ".join((text or "").split())
    if len(compact) <= limit:
        return compact
    return compact[: limit - 1] + "…"


def _md_cell(text: str) -> str:
    return (text or "").replace("|", "\\|").replace("\n", " ").strip()


def _bad_cases_for_mode(detail: EvalRunDetail, mode: str) -> list[EvalCaseResult]:
    return [
        result
        for result in detail.case_results
        if result.mode == mode and result.is_bad_case
    ]


def _total_bad_cases(detail: EvalRunDetail) -> int:
    return sum(1 for result in detail.case_results if result.is_bad_case)


# ---------------------------------------------------------------------------
# Markdown
# ---------------------------------------------------------------------------


def render_markdown_report(detail: EvalRunDetail) -> str:
    """Render a readable Markdown comparison report with bad-case details."""
    summary = detail.summary
    metrics = summary.metrics_by_mode
    categories = _category_summary(detail)
    answerable = _answerable_count(detail)
    lines: list[str] = [
        "# Hybrid RAG 自动化评测报告",
        "",
        f"- **Run**: {summary.run_name} (`{summary.run_id}`)",
        f"- **状态**: {summary.status} · **创建时间**: {summary.created_at}",
        f"- **数据集**: {summary.dataset_size} 题（{categories}）",
        f"- **策略**: {', '.join(summary.modes)}",
        f"- **模型**: embed `{summary.embed_model}` · rerank `{summary.reranker_model}`",
        f"- **耗时**: {summary.duration_ms:.1f} ms",
        "",
        "## 1. 四策略指标对比",
        "",
        "| 策略 | Recall@3 | Recall@5 | MRR | Refusal Acc. | Citation Faith. | "
        "P50 (ms) | P95 (ms) | Bad cases |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for metric in metrics:
        lines.append(
            f"| {_mode_label(metric.mode)} | {_fmt_metric(metric.recall_at_3)} | "
            f"{_fmt_metric(metric.recall_at_5)} | {_fmt_metric(metric.mrr)} | "
            f"{_fmt_metric(metric.refusal_accuracy)} | "
            f"{_fmt_metric(metric.citation_faithfulness)} | "
            f"{_fmt_ms(metric.p50_latency_ms)} | {_fmt_ms(metric.p95_latency_ms)} | "
            f"{metric.bad_case_count} |"
        )
    lines.extend(
        [
            "",
            f"> Recall@3 / Recall@5 / MRR 仅在 {answerable} 道可回答题上统计；"
            "Refusal Accuracy 与 Citation Faithfulness 覆盖全部题目。",
            "",
            "### 指标冠军",
            "",
        ]
    )
    champions = (
        ("Recall@3", "recall_at_3", _fmt_metric),
        ("Recall@5", "recall_at_5", _fmt_metric),
        ("MRR", "mrr", _fmt_metric),
        ("Refusal Accuracy", "refusal_accuracy", _fmt_metric),
        ("Citation Faithfulness", "citation_faithfulness", _fmt_metric),
        ("P50 Latency", "p50_latency_ms", _fmt_ms),
        ("P95 Latency", "p95_latency_ms", _fmt_ms),
    )
    for label, attribute, formatter in champions:
        best_modes = _best_modes(metrics, attribute)
        if not best_modes:
            continue
        formatted = formatter(float(getattr(best_modes[0], attribute)))
        suffix = " ms" if "Latency" in label else ""
        winners = " / ".join(_mode_label(metric.mode) for metric in best_modes)
        lines.append(f"- **{label}**: {winners} — {formatted}{suffix}")

    lines.extend(["", "## 2. Bad-case 明细", ""])
    any_bad = False
    for mode in summary.modes:
        bad_cases = _bad_cases_for_mode(detail, mode)
        if not bad_cases:
            continue
        any_bad = True
        lines.append(f"### {_mode_label(mode)}（{len(bad_cases)}）")
        lines.append("")
        lines.append("| Case | 类别 | 问题 | 失败原因 | Top 文档 |")
        lines.append("|---|---|---|---|---|")
        for case in bad_cases:
            lines.append(
                "| {case_id} | {category} | {question} | {reason} | {docs} |".format(
                    case_id=_md_cell(case.case_id),
                    category=_md_cell(case.category),
                    question=_md_cell(_truncate(case.question, 90)),
                    reason=_md_cell(case.failure_reason or "-"),
                    docs=_md_cell(" / ".join(case.top_doc_names) or "-"),
                )
            )
        lines.append("")
    if not any_bad:
        lines.extend(
            [
                "本次运行没有 Bad case：所有题目的检索证据、拒答决策与引用忠实度均达标。",
                "",
            ]
        )

    lines.extend(
        [
            "## 3. 评测口径",
            "",
            "- **Recall@K**：Top-K 引用对 `expected_doc_names` 的覆盖比例；"
            "引用需同时命中期望文档与至少一个期望关键词。",
            "- **MRR**：首个相关引用排名的倒数均值。",
            "- **Refusal Accuracy**：应拒答题正确拒答、应作答题未误拒的比例。",
            "- **Citation Faithfulness**：50% 引用标号合法性与 50% 证据关键词覆盖度。",
            "- **P50 / P95**：单题检索延迟的线性插值分位数（毫秒）。",
            "",
            "_本报告由 `app.eval.report` 自动生成。_",
            "",
        ]
    )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# HTML
# ---------------------------------------------------------------------------


def _h(text: object) -> str:
    return html.escape(str(text), quote=True)


def _nice_ceiling(value: float) -> float:
    if value <= 0.0:
        return 1.0
    exponent = 10.0 ** math.floor(math.log10(value))
    for multiplier in (1.0, 2.0, 2.5, 5.0, 10.0):
        candidate = multiplier * exponent
        if value <= candidate:
            return candidate
    return 10.0 * exponent


def _grouped_bar_svg(
    metrics: Sequence[StrategyMetrics],
    groups: Sequence[tuple[str, str]],
    *,
    max_value: float,
    axis_formatter,
    value_formatter,
    aria_label: str,
) -> str:
    """Build an inline grouped bar chart with no external dependencies."""
    width, height = 980, 380
    left, right, top, bottom = 76, 24, 54, 58
    plot_width = width - left - right
    plot_height = height - top - bottom
    group_width = plot_width / max(1, len(groups))
    slot = group_width / max(1, len(metrics))
    bar_width = slot * 0.58

    parts: list[str] = [
        f'<svg class="chart" viewBox="0 0 {width} {height}" role="img" '
        f'aria-label="{_h(aria_label)}">'
    ]
    # Legend.
    legend_x = left
    for index, metric in enumerate(metrics):
        color = _MODE_COLORS[index % len(_MODE_COLORS)]
        parts.append(
            f'<rect x="{legend_x}" y="16" width="12" height="12" rx="3" fill="{color}"/>'
        )
        parts.append(
            f'<text x="{legend_x + 17}" y="26" class="legend">{_h(_mode_label(metric.mode))}</text>'
        )
        legend_x += 150
    # Horizontal grid lines and y-axis labels.
    for tick in range(5):
        ratio = tick / 4.0
        y = top + plot_height - ratio * plot_height
        parts.append(
            f'<line x1="{left}" y1="{y:.1f}" x2="{width - right}" y2="{y:.1f}" '
            'class="grid"/>'
        )
        parts.append(
            f'<text x="{left - 10}" y="{y + 4:.1f}" class="axis axis-right">'
            f"{_h(axis_formatter(ratio * max_value))}</text>"
        )
    # Bars.
    for group_index, (label, attribute) in enumerate(groups):
        group_x = left + group_index * group_width
        for mode_index, metric in enumerate(metrics):
            value = max(0.0, float(getattr(metric, attribute)))
            ratio = value / max_value if max_value > 0 else 0.0
            bar_height = min(plot_height, ratio * plot_height)
            x = group_x + mode_index * slot + (slot - bar_width) / 2.0
            y = top + plot_height - bar_height
            color = _MODE_COLORS[mode_index % len(_MODE_COLORS)]
            parts.append(
                f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_width:.1f}" '
                f'height="{bar_height:.1f}" rx="3" fill="{color}">'
                f"<title>{_h(_mode_label(metric.mode))} · {_h(label)} = "
                f"{_h(value_formatter(value))}</title></rect>"
            )
            if bar_height > 4:
                parts.append(
                    f'<text x="{x + bar_width / 2:.1f}" y="{y - 5:.1f}" '
                    f'class="bar-value">{_h(value_formatter(value))}</text>'
                )
        parts.append(
            f'<text x="{group_x + group_width / 2:.1f}" y="{top + plot_height + 24}" '
            f'class="axis">{_h(label)}</text>'
        )
    parts.append("</svg>")
    return "".join(parts)


def _comparison_table(detail: EvalRunDetail) -> str:
    metrics = detail.summary.metrics_by_mode
    best = {
        attribute: _best_value(metrics, attribute)
        for _, attribute in _QUALITY_GROUPS
    }
    rows: list[str] = []
    for metric in metrics:
        cells: list[str] = [f"<th scope=\"row\">{_h(_mode_label(metric.mode))}</th>"]
        for _, attribute in _QUALITY_GROUPS:
            value = float(getattr(metric, attribute))
            css = " best" if value >= best[attribute] - 1e-9 else ""
            cells.append(f"<td class=\"{css.strip()}\">{_fmt_metric(value)}</td>")
        cells.append(f"<td>{_fmt_ms(metric.p50_latency_ms)}</td>")
        cells.append(f"<td>{_fmt_ms(metric.p95_latency_ms)}</td>")
        cells.append(f"<td>{metric.bad_case_count}</td>")
        rows.append(
            f'<tr data-mode="{_h(metric.mode)}">' + "".join(cells) + "</tr>"
        )
    return (
        "<table class=\"comparison\"><thead><tr>"
        "<th>策略</th>"
        + "".join(f"<th>{_h(label)}</th>" for label, _ in _QUALITY_GROUPS)
        + "<th>P50 (ms)</th><th>P95 (ms)</th><th>Bad cases</th>"
        "</tr></thead><tbody>"
        + "".join(rows)
        + "</tbody></table>"
    )


def _kpi_cards(detail: EvalRunDetail) -> str:
    metrics = detail.summary.metrics_by_mode
    cards: list[tuple[str, str, str]] = []
    for label, attribute in (
        ("Recall@5 最佳", "recall_at_5"),
        ("MRR 最佳", "mrr"),
        ("Refusal 最佳", "refusal_accuracy"),
        ("Citation 最佳", "citation_faithfulness"),
    ):
        best = _best_mode(metrics, attribute)
        if best is None:
            cards.append((label, "—", "无数据"))
            continue
        cards.append(
            (
                label,
                _fmt_metric(float(getattr(best, attribute))),
                _mode_label(best.mode),
            )
        )
    cards.append(("Bad cases", str(_total_bad_cases(detail)), "全部策略合计"))
    cards.append(("题目数", str(detail.summary.dataset_size), "黄金评测集"))
    return "".join(
        f'<div class="kpi"><span class="kpi-label">{_h(label)}</span>'
        f'<strong>{_h(value)}</strong><span class="kpi-sub">{_h(sub)}</span></div>'
        for label, value, sub in cards
    )


def _bad_case_sections(detail: EvalRunDetail) -> str:
    blocks: list[str] = []
    for mode in detail.summary.modes:
        bad_cases = _bad_cases_for_mode(detail, mode)
        if not bad_cases:
            continue
        rows: list[str] = []
        for case in bad_cases:
            rows.append(
                "<tr>"
                f"<td class=\"mono\">{_h(case.case_id)}</td>"
                f"<td><span class=\"tag\">{_h(case.category)}</span></td>"
                f"<td>{_h(case.question)}</td>"
                f"<td>{_h(case.failure_reason or '-')}</td>"
                f"<td>{_h(' / '.join(case.top_doc_names) or '-')}</td>"
                f"<td class=\"mono preview\">{_h(case.answer_preview or '-')}</td>"
                "</tr>"
            )
        blocks.append(
            f'<details class="badcase" open><summary>'
            f'<span class="badge">{_h(_mode_label(mode))}</span>'
            f'{len(bad_cases)} 个 Bad case</summary>'
            '<div class="table-wrap"><table><thead><tr>'
            "<th>Case</th><th>类别</th><th>问题</th><th>失败原因</th>"
            "<th>Top 文档</th><th>答案 / 证据预览</th>"
            "</tr></thead><tbody>"
            + "".join(rows)
            + "</tbody></table></div></details>"
        )
    if not blocks:
        return (
            '<p class="clean">本次运行没有 Bad case：'
            "检索证据、拒答决策与引用忠实度全部达标。</p>"
        )
    return "".join(blocks)


_HTML_STYLE = """
:root {
  color-scheme: light;
  --ink: #0f172a; --muted: #475569; --line: #e2e8f0; --bg: #f1f5f9;
  --card: #ffffff; --accent: #2563eb; --good: #15803d; --bad: #b91c1c;
}
* { box-sizing: border-box; }
body {
  margin: 0; background: var(--bg); color: var(--ink);
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei",
    "PingFang SC", "Noto Sans CJK SC", sans-serif;
  line-height: 1.6;
}
.page { max-width: 1120px; margin: 0 auto; padding: 32px 24px 56px; }
.hero {
  background: linear-gradient(135deg, #0f172a 0%, #1e3a8a 58%, #2563eb 100%);
  color: #f8fafc; border-radius: 20px; padding: 32px 36px;
  box-shadow: 0 18px 40px rgba(15, 23, 42, .22);
}
.eyebrow { margin: 0 0 8px; font-size: 12px; letter-spacing: .16em;
  text-transform: uppercase; color: #bfdbfe; }
.hero h1 { margin: 0 0 6px; font-size: 30px; letter-spacing: -.01em; }
.run-name { margin: 0 0 18px; color: #dbeafe; font-size: 15px; }
.chips { display: flex; flex-wrap: wrap; gap: 8px; }
.chip { background: rgba(255,255,255,.13); border: 1px solid rgba(255,255,255,.22);
  border-radius: 999px; padding: 4px 12px; font-size: 12px; color: #eff6ff; }
.kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 14px; margin: 22px 0 30px; }
.kpi { background: var(--card); border: 1px solid var(--line); border-radius: 14px;
  padding: 14px 16px; box-shadow: 0 1px 2px rgba(15,23,42,.05); }
.kpi-label { display: block; color: var(--muted); font-size: 12px; }
.kpi strong { display: block; font-size: 24px; margin: 2px 0; color: var(--accent); }
.kpi-sub { color: var(--muted); font-size: 12px; }
section { background: var(--card); border: 1px solid var(--line); border-radius: 16px;
  padding: 22px 24px; margin-bottom: 22px; box-shadow: 0 1px 2px rgba(15,23,42,.05); }
h2 { margin: 0 0 4px; font-size: 20px; }
.section-note { margin: 0 0 16px; color: var(--muted); font-size: 13px; }
.table-wrap { overflow-x: auto; }
table { width: 100%; border-collapse: collapse; font-size: 13px; }
th, td { border-bottom: 1px solid var(--line); padding: 9px 10px; text-align: left;
  vertical-align: top; }
thead th { background: #f8fafc; color: var(--muted); font-weight: 600;
  font-size: 12px; white-space: nowrap; }
tbody tr:hover { background: #f8fafc; }
td.best { background: #dcfce7; color: var(--good); font-weight: 700; border-radius: 6px; }
.mono { font-family: "Cascadia Code", Consolas, "SF Mono", monospace; font-size: 12px; }
.preview { max-width: 320px; color: var(--muted); }
.tag { background: #e0e7ff; color: #3730a3; border-radius: 999px; padding: 2px 8px;
  font-size: 11px; white-space: nowrap; }
.badge { background: var(--accent); color: #fff; border-radius: 999px;
  padding: 2px 10px; font-size: 11px; margin-right: 8px; }
.chart { width: 100%; height: auto; display: block; }
.chart .grid { stroke: #e2e8f0; stroke-width: 1; }
.chart .axis { fill: #64748b; font-size: 12px; text-anchor: middle; }
.chart .axis-right { text-anchor: end; }
.chart .legend { fill: #334155; font-size: 12px; }
.chart .bar-value { fill: #334155; font-size: 10px; text-anchor: middle; }
.badcase { border: 1px solid var(--line); border-radius: 12px; padding: 12px 14px;
  margin-top: 12px; background: #fffcfc; }
.badcase summary { cursor: pointer; font-weight: 600; color: var(--bad); }
.clean { background: #f0fdf4; border: 1px solid #bbf7d0; color: var(--good);
  border-radius: 12px; padding: 14px 16px; margin: 0; }
footer { color: var(--muted); font-size: 12px; text-align: center; margin-top: 28px; }
@media print {
  body { background: #fff; }
  .page { max-width: none; padding: 0; }
  section, .hero { box-shadow: none; }
  details { break-inside: avoid; }
}
"""


def render_html_report(detail: EvalRunDetail) -> str:
    """Render a single-file offline HTML report with inline CSS and SVG charts."""
    summary = detail.summary
    metrics = summary.metrics_by_mode
    quality_svg = _grouped_bar_svg(
        metrics,
        _QUALITY_GROUPS,
        max_value=1.0,
        axis_formatter=lambda value: f"{value:.0%}",
        value_formatter=lambda value: f"{value:.3f}",
        aria_label="四策略质量指标柱状对比图",
    )
    latency_max = _nice_ceiling(
        max(
            (max(metric.p50_latency_ms, metric.p95_latency_ms) for metric in metrics),
            default=0.0,
        )
    )
    latency_svg = _grouped_bar_svg(
        metrics,
        (("P50 (ms)", "p50_latency_ms"), ("P95 (ms)", "p95_latency_ms")),
        max_value=latency_max,
        axis_formatter=lambda value: _fmt_ms_axis(value, latency_max),
        value_formatter=lambda value: _fmt_ms(value),
        aria_label="四策略延迟分位数柱状对比图",
    )
    chips = [
        f"状态 {summary.status}",
        f"创建于 {summary.created_at}",
        f"耗时 {summary.duration_ms:.1f} ms",
        f"embed {summary.embed_model}",
        f"rerank {summary.reranker_model}",
    ]
    chips_html = "".join(f'<span class="chip">{_h(chip)}</span>' for chip in chips)

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Hybrid RAG 评测报告 · {_h(summary.run_name)}</title>
<style>{_HTML_STYLE}</style>
</head>
<body>
<main class="page">
  <header class="hero">
    <p class="eyebrow">B2 Hybrid RAG · Automated Evaluation</p>
    <h1>四策略自动化评测报告</h1>
    <p class="run-name">{_h(summary.run_name)} · <span class="mono">{_h(summary.run_id)}</span></p>
    <div class="chips">{chips_html}</div>
  </header>

  <div class="kpis">{_kpi_cards(detail)}</div>

  <section>
    <h2>策略指标对比</h2>
    <p class="section-note">数据集 {summary.dataset_size} 题（{_h(_category_summary(detail))}）。
      Recall@K / MRR 仅在 {_answerable_count(detail)} 道可回答题上统计；绿色单元格为该列最优值。</p>
    <div class="table-wrap">{_comparison_table(detail)}</div>
  </section>

  <section>
    <h2>质量指标</h2>
    <p class="section-note">数值越接近 1.0 越好；Refusal Accuracy 同时惩罚应拒未拒与误拒。</p>
    {quality_svg}
  </section>

  <section>
    <h2>延迟分位数</h2>
    <p class="section-note">单题检索耗时（毫秒），P95 反映长尾抖动。</p>
    {latency_svg}
  </section>

  <section>
    <h2>Bad-case 明细</h2>
    <p class="section-note">仅列出未通过检索覆盖、拒答决策或引用忠实度校验的题目。</p>
    {_bad_case_sections(detail)}
  </section>

  <footer>本报告为单文件离线生成，无任何外部 CDN、字体或脚本依赖。
  由 app.eval.report 自动生成。</footer>
</main>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------


def render_report(detail: EvalRunDetail, fmt: str) -> str:
    """Dispatch to the Markdown or HTML renderer (``fmt`` is ``md`` or ``html``)."""
    normalized = fmt.lower().lstrip(".")
    if normalized in {"md", "markdown"}:
        return render_markdown_report(detail)
    if normalized in {"html", "htm"}:
        return render_html_report(detail)
    raise ValueError(f"Unsupported report format: {fmt}")


def write_reports(
    detail: EvalRunDetail,
    output_dir: str | Path,
    stem: str | None = None,
) -> dict[str, Path]:
    """Write ``<stem>.md`` and ``<stem>.html`` into ``output_dir``.

    The default stem is the run id, sanitized so an externally supplied name can
    never escape the output directory.
    """
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    base = stem or detail.summary.run_id
    safe_stem = _STEM_SANITIZER.sub("-", base).strip("._-") or detail.summary.run_id
    paths = {
        "md": directory / f"{safe_stem}.md",
        "html": directory / f"{safe_stem}.html",
    }
    paths["md"].write_text(render_markdown_report(detail), encoding="utf-8")
    paths["html"].write_text(render_html_report(detail), encoding="utf-8")
    return paths

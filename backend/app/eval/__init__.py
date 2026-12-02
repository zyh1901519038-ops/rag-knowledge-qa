"""Automated multi-strategy RAG evaluation and reporting engine."""

from __future__ import annotations

from app.eval.metrics import (
    aggregate_strategy_metrics,
    citation_faithfulness,
    percentile,
    recall_at_k,
    reciprocal_rank,
    refusal_accuracy,
)
from app.eval.report import (
    render_html_report,
    render_markdown_report,
    render_report,
    write_reports,
)
from app.eval.runner import DATASET_PATH, DEFAULT_MODES, EvalRunner, load_dataset

__all__ = [
    "DATASET_PATH",
    "DEFAULT_MODES",
    "EvalRunner",
    "aggregate_strategy_metrics",
    "citation_faithfulness",
    "load_dataset",
    "percentile",
    "recall_at_k",
    "reciprocal_rank",
    "refusal_accuracy",
    "render_html_report",
    "render_markdown_report",
    "render_report",
    "write_reports",
]

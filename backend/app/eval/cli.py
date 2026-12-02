"""Command-line entry point for the four-strategy evaluation matrix.

Examples
--------
Run the packaged 24-case golden set with the built-in offline demo retriever::

    python -m app.eval.cli --output-dir reports

Wire the real hybrid retriever after Package B lands::

    python -m app.eval.cli --output-dir reports \\
        --retriever app.retrieval.hybrid:HybridRetriever

The demo retriever exists only so the CLI is runnable before the retrieval
package is merged.  It is clearly labelled in the run name and must not be
treated as a real retrieval benchmark.
"""

from __future__ import annotations

import argparse
import importlib
import sys
from collections.abc import Sequence
from pathlib import Path

from app.eval.report import write_reports
from app.eval.runner import DATASET_PATH, DEFAULT_MODES, EvalRunner, load_dataset
from app.schemas import (
    CitationItem,
    EvalCase,
    EvalRunDetail,
    EvalRunRequest,
    RetrievalConfig,
    RetrievalDebugTrace,
    StageTimingsMs,
)

__all__ = ["DemoRetriever", "build_parser", "main"]


class DemoRetriever:
    """Deterministic offline retriever used for CLI smoke runs.

    Evidence chunks are derived from the golden dataset reference answers so the
    report renderer can be exercised without Package B.  To keep the comparison
    and bad-case sections meaningful, ``vector_only`` intentionally drops the
    second evidence chunk of multi-document cases - a classic dense-retrieval
    failure mode.  Real numbers must come from the injected ``HybridRetriever``.
    """

    def __init__(self, cases: Sequence[EvalCase]) -> None:
        self._by_question = {case.question: case for case in cases}

    def retrieve(
        self,
        query: str,
        config: RetrievalConfig | None = None,
    ) -> tuple[list[CitationItem], RetrievalDebugTrace]:
        cfg = config or RetrievalConfig()
        case = self._by_question.get(query)
        if case is None or case.should_refuse:
            reason = "no_matching_evidence" if case is None else "top1_score_below_threshold"
            trace = RetrievalDebugTrace(
                query=query,
                mode=cfg.mode,
                config=cfg,
                stage_timings_ms=StageTimingsMs(total_retrieval_ms=0.01),
                refused=True,
                refusal_reason=reason,
            )
            return [], trace

        doc_names = list(case.expected_doc_names) or ["demo-evidence.md"]
        if cfg.mode == "vector_only" and len(doc_names) > 1:
            doc_names = doc_names[:1]
        doc_names = doc_names[: cfg.top_k]

        citations: list[CitationItem] = []
        for index, doc_name in enumerate(doc_names, start=1):
            keywords = "、".join(case.expected_keywords)
            text = case.reference_answer or case.question
            if keywords:
                text = f"{text} 关键词：{keywords}"
            citations.append(
                CitationItem(
                    citation_index=index,
                    chunk_id=f"demo-{case.case_id}-{index}",
                    doc_id=f"demo-{doc_name}",
                    doc_name=doc_name,
                    chunk_index=index - 1,
                    heading_path=f"Demo evidence · {doc_name}",
                    text=text,
                    score=round(1.0 - 0.05 * (index - 1), 2),
                    matched_terms=list(case.expected_keywords),
                )
            )

        trace = RetrievalDebugTrace(
            query=query,
            mode=cfg.mode,
            config=cfg,
            stage_timings_ms=StageTimingsMs(total_retrieval_ms=0.01),
            reranked_final=[],
            refused=False,
        )
        return citations, trace


def _load_attribute(spec: str):
    module_name, separator, attribute = spec.partition(":")
    if not separator or not module_name or not attribute:
        raise ValueError(f"Expected 'module:attribute', got {spec!r}")
    module = importlib.import_module(module_name)
    return getattr(module, attribute)


def _instantiate(spec: str):
    return _load_attribute(spec)()


def _unit_float(value: str) -> float:
    parsed = float(value)
    if not 0.0 <= parsed <= 1.0:
        raise argparse.ArgumentTypeError("must be between 0 and 1")
    return parsed


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser (also used by tests)."""
    parser = argparse.ArgumentParser(
        prog="python -m app.eval.cli",
        description="Run the 4-strategy hybrid RAG evaluation matrix and export MD/HTML reports.",
    )
    parser.add_argument("--output-dir", required=True, help="Directory for the MD/HTML reports.")
    parser.add_argument(
        "--dataset",
        default=str(DATASET_PATH),
        help="Path to the golden dataset JSON (default: packaged 24-case set).",
    )
    parser.add_argument(
        "--modes",
        nargs="+",
        choices=list(DEFAULT_MODES),
        default=list(DEFAULT_MODES),
        help="Retrieval modes to evaluate (default: all four).",
    )
    parser.add_argument(
        "--top-k",
        type=int,
        default=5,
        choices=range(1, 21),
        metavar="K",
        help="Top-K citations per case (1-20).",
    )
    parser.add_argument(
        "--min-rerank-score",
        type=_unit_float,
        default=0.22,
        help="Refusal threshold forwarded to the retriever config.",
    )
    parser.add_argument(
        "--case-id",
        action="append",
        dest="case_ids",
        metavar="CASE_ID",
        help="Evaluate only this case id (repeatable).",
    )
    parser.add_argument("--run-name", default=None, help="Human-readable run name.")
    parser.add_argument(
        "--retriever",
        default=None,
        metavar="MODULE:CLASS",
        help="Real retriever class, e.g. app.retrieval.hybrid:HybridRetriever.",
    )
    parser.add_argument(
        "--storage",
        default=None,
        metavar="MODULE:CLASS",
        help="Optional StorageProtocol implementation for persisting the run.",
    )
    return parser


def _print_summary(detail: EvalRunDetail, paths: dict[str, Path], demo: bool) -> None:
    summary = detail.summary
    print(f"Run      : {summary.run_name} ({summary.run_id})")
    print(f"Dataset  : {summary.dataset_size} cases · {summary.duration_ms:.1f} ms")
    if demo:
        print("Retriever: built-in DemoRetriever (offline smoke run, not a real benchmark)")
    header = (
        f"{'mode':<16}{'R@3':>8}{'R@5':>8}{'MRR':>8}"
        f"{'Refusal':>10}{'Citation':>10}{'P95 ms':>10}{'Bad':>6}"
    )
    print(header)
    print("-" * len(header))
    for metric in summary.metrics_by_mode:
        print(
            f"{metric.mode:<16}{metric.recall_at_3:>8.3f}{metric.recall_at_5:>8.3f}"
            f"{metric.mrr:>8.3f}{metric.refusal_accuracy:>10.3f}"
            f"{metric.citation_faithfulness:>10.3f}{metric.p95_latency_ms:>10.2f}"
            f"{metric.bad_case_count:>6}"
        )
    print("Reports  :")
    for fmt, path in paths.items():
        print(f"  {fmt.upper():<4} {path}")


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return a process exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        cases = load_dataset(args.dataset)
        demo = args.retriever is None
        retriever = DemoRetriever(cases) if demo else _instantiate(args.retriever)
        storage = _instantiate(args.storage) if args.storage else None
    except (OSError, ValueError, ImportError, AttributeError, TypeError) as exc:
        parser.exit(2, f"error: {exc}\n")
        return 2  # pragma: no cover - parser.exit raises SystemExit

    run_name = args.run_name
    if run_name is None and demo:
        run_name = "Offline demo matrix (stub retriever; run with --retriever for real results)"

    request = EvalRunRequest(
        modes=args.modes,
        top_k=args.top_k,
        min_rerank_score=args.min_rerank_score,
        case_ids=args.case_ids,
        run_name=run_name,
    )
    runner = EvalRunner(retriever, storage=storage, dataset=cases)
    detail = runner.run(request)
    paths = write_reports(detail, args.output_dir)
    _print_summary(detail, paths, demo=demo)
    return 0


if __name__ == "__main__":
    sys.exit(main())

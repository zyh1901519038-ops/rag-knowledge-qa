"""Four-strategy evaluation runner for the hybrid RAG workbench.

The runner receives a ``RetrieverProtocol`` implementation through dependency
injection, so development and CI can use a tiny in-memory stub while production
wiring passes the real ``HybridRetriever``.  An optional ``StorageProtocol``
persists the resulting ``EvalRunSummary`` / ``EvalCaseResult`` rows.

Typical usage::

    runner = EvalRunner(retriever, storage=storage)
    detail = runner.run(EvalRunRequest())
"""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.eval import metrics
from app.retrieval.base import RetrieverProtocol
from app.schemas import (
    CitationItem,
    EvalCase,
    EvalCaseResult,
    EvalRunDetail,
    EvalRunRequest,
    EvalRunSummary,
    RetrievalConfig,
    RetrievalDebugTrace,
    RetrievalMode,
)
from app.storage.base import StorageProtocol

__all__ = [
    "DATASET_PATH",
    "DEFAULT_MODES",
    "EvalRunner",
    "load_dataset",
]

DATASET_PATH = Path(__file__).with_name("golden_dataset.json")

DEFAULT_MODES: tuple[RetrievalMode, ...] = (
    "vector_only",
    "bm25_only",
    "hybrid_rrf",
    "hybrid_rerank",
)

# A retrieval result is allowed to contain more citations than the requested
# ``top_k``; the runner trims them before scoring and reporting.
_MAX_ANSWER_PREVIEW = 180


def load_dataset(path: str | Path | None = None) -> list[EvalCase]:
    """Load and validate the golden dataset JSON into frozen ``EvalCase`` models."""
    dataset_path = Path(path) if path is not None else DATASET_PATH
    payload = json.loads(dataset_path.read_text(encoding="utf-8"))
    raw_cases: Any = payload.get("cases") if isinstance(payload, dict) else payload
    if not isinstance(raw_cases, list) or not raw_cases:
        raise ValueError(f"Golden dataset at {dataset_path} contains no cases")

    cases = [EvalCase.model_validate(raw_case) for raw_case in raw_cases]
    seen: set[str] = set()
    for case in cases:
        if case.case_id in seen:
            raise ValueError(f"Duplicate case_id in golden dataset: {case.case_id}")
        seen.add(case.case_id)
    return cases


class EvalRunner:
    """Execute the 4-strategy matrix over the golden dataset.

    Parameters
    ----------
    retriever:
        Any object satisfying ``RetrieverProtocol``.  It receives the question
        plus a per-mode ``RetrievalConfig`` and returns ``(citations, trace)``.
    storage:
        Optional ``StorageProtocol`` implementation.  When supplied, the run is
        persisted through ``save_eval_run`` after all cases finish.
    dataset:
        Optional pre-validated case list.  When omitted the packaged
        ``golden_dataset.json`` (or ``dataset_path``) is loaded.
    clock:
        Injectable monotonic clock, used to measure per-case latency in tests.
    """

    def __init__(
        self,
        retriever: RetrieverProtocol,
        storage: StorageProtocol | None = None,
        dataset: Sequence[EvalCase] | None = None,
        dataset_path: str | Path | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._retriever = retriever
        self._storage = storage
        self._cases = list(dataset) if dataset is not None else load_dataset(dataset_path)
        if not self._cases:
            raise ValueError("EvalRunner requires at least one evaluation case")
        self._clock = clock or time.perf_counter

    @property
    def cases(self) -> list[EvalCase]:
        """Return a defensive copy of the loaded dataset."""
        return list(self._cases)

    def run(self, request: EvalRunRequest | None = None) -> EvalRunDetail:
        """Evaluate every selected case under every requested retrieval mode."""
        run_request = request or EvalRunRequest()
        modes: list[RetrievalMode] = list(run_request.modes)
        if not modes:
            raise ValueError("At least one retrieval mode is required")
        cases = self._select_cases(run_request.case_ids)
        if not cases:
            raise ValueError("No evaluation cases selected")

        started = time.perf_counter()
        case_results: list[EvalCaseResult] = []
        for mode in modes:
            for case in cases:
                case_results.append(self._run_case(case, mode, run_request))

        duration_ms = max(0.0, (time.perf_counter() - started) * 1000.0)
        summary = EvalRunSummary(
            run_id=self._new_run_id(),
            run_name=run_request.run_name
            or f"{len(cases)}-case golden set · {len(modes)}-strategy matrix",
            created_at=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            status="completed",
            dataset_size=len(cases),
            modes=modes,
            embed_model=getattr(
                getattr(self._retriever, "embedder", None), "model_name", "local_proj_384"
            ),
            reranker_model=getattr(
                getattr(self._retriever, "reranker", None), "model_name", "heuristic_cross"
            ),
            duration_ms=round(duration_ms, 3),
            metrics_by_mode=[
                metrics.aggregate_strategy_metrics(
                    mode,
                    [row for row in case_results if row.mode == mode],
                )
                for mode in modes
            ],
        )
        detail = EvalRunDetail(summary=summary, case_results=case_results)

        if self._storage is not None:
            self._storage.save_eval_run(summary, case_results)
        return detail

    # -- internals ---------------------------------------------------------

    def _select_cases(self, case_ids: list[str] | None) -> list[EvalCase]:
        if case_ids is None:
            return list(self._cases)
        by_id = {case.case_id: case for case in self._cases}
        missing = [case_id for case_id in case_ids if case_id not in by_id]
        if missing:
            raise ValueError(f"Unknown evaluation case ids: {', '.join(missing)}")
        return [by_id[case_id] for case_id in case_ids]

    def _run_case(
        self,
        case: EvalCase,
        mode: RetrievalMode,
        request: EvalRunRequest,
    ) -> EvalCaseResult:
        config = RetrievalConfig(
            mode=mode,
            top_k=request.top_k,
            min_rerank_score=request.min_rerank_score,
            doc_ids=case.doc_ids,
        )
        started = self._clock()
        try:
            citations, trace = self._retriever.retrieve(case.question, config)
            elapsed_ms = max(0.0, (self._clock() - started) * 1000.0)
        except Exception as exc:  # noqa: BLE001 - one bad case must not abort the matrix
            elapsed_ms = max(0.0, (self._clock() - started) * 1000.0)
            return self._error_result(case, mode, elapsed_ms, exc)

        return self._build_result(case, mode, citations, trace, elapsed_ms, request.top_k)

    def _build_result(
        self,
        case: EvalCase,
        mode: RetrievalMode,
        citations: Sequence[CitationItem],
        trace: RetrievalDebugTrace,
        elapsed_ms: float,
        top_k: int,
    ) -> EvalCaseResult:
        top = list(citations)[:top_k]
        actual_refused = bool(trace.refused)
        refusal_correct = actual_refused == case.should_refuse

        recall_at_3 = metrics.recall_at_k(top, case, 3)
        recall_at_5 = metrics.recall_at_k(top, case, 5)
        mrr = metrics.reciprocal_rank(top, case)
        faithfulness = metrics.citation_faithfulness(
            top, case, refused=actual_refused
        )
        matched = metrics.matched_keywords(top, case)

        failures: list[str] = []
        if case.should_refuse and not actual_refused:
            failures.append("expected refusal but the retriever answered")
        if not case.should_refuse and actual_refused:
            reason = trace.refusal_reason or "insufficient_evidence"
            failures.append(f"unexpected refusal ({reason})")
        if not case.should_refuse and not actual_refused:
            if recall_at_5 < 1.0:
                failures.append(
                    f"missed expected evidence in top-5 (coverage={recall_at_5:.2f})"
                )
            if faithfulness < 0.5:
                failures.append(f"citation faithfulness {faithfulness:.2f} < 0.50")

        if actual_refused:
            reason = trace.refusal_reason or "insufficient_evidence"
            answer_preview = f"[refused] {reason}"
        elif top:
            answer_preview = f"[1] {_compact(top[0].text)}"
        else:
            answer_preview = ""

        top_doc_names = list(dict.fromkeys(citation.doc_name for citation in top))
        return EvalCaseResult(
            case_id=case.case_id,
            category=case.category,
            mode=mode,
            question=case.question,
            should_refuse=case.should_refuse,
            actual_refused=actual_refused,
            refusal_correct=refusal_correct,
            recall_at_3=round(recall_at_3, 6),
            recall_at_5=round(recall_at_5, 6),
            mrr=round(mrr, 6),
            citation_faithfulness=round(faithfulness, 6),
            latency_ms=round(elapsed_ms, 3),
            top_chunk_ids=[citation.chunk_id for citation in top],
            top_doc_names=top_doc_names,
            matched_keywords=matched,
            answer_preview=answer_preview,
            is_bad_case=bool(failures),
            failure_reason="; ".join(failures) if failures else None,
        )

    def _error_result(
        self,
        case: EvalCase,
        mode: RetrievalMode,
        elapsed_ms: float,
        exc: Exception,
    ) -> EvalCaseResult:
        message = f"{type(exc).__name__}: {exc}"
        return EvalCaseResult(
            case_id=case.case_id,
            category=case.category,
            mode=mode,
            question=case.question,
            should_refuse=case.should_refuse,
            actual_refused=False,
            refusal_correct=not case.should_refuse,
            recall_at_3=0.0,
            recall_at_5=0.0,
            mrr=0.0,
            citation_faithfulness=0.0,
            latency_ms=round(elapsed_ms, 3),
            answer_preview=f"[error] {message}",
            is_bad_case=True,
            failure_reason=f"retriever error: {message}",
        )

    @staticmethod
    def _new_run_id() -> str:
        stamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
        return f"run_{stamp}_{uuid.uuid4().hex[:8]}"


def _compact(text: str) -> str:
    """Collapse whitespace and trim an evidence preview for the report."""
    compact = " ".join((text or "").split())
    if len(compact) <= _MAX_ANSWER_PREVIEW:
        return compact
    return compact[: _MAX_ANSWER_PREVIEW - 1] + "…"

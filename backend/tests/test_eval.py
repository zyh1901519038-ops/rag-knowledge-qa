"""Phase 1 Package C tests: golden dataset, metrics, runner, reports, and CLI."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

import pytest

from app.eval import cli
from app.eval.metrics import (
    aggregate_strategy_metrics,
    citation_faithfulness,
    citation_index_legality,
    citation_marker_legality,
    evidence_coverage_at_k,
    latency_percentiles,
    matched_keywords,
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
from app.schemas import (
    CitationItem,
    EvalCase,
    EvalCaseResult,
    EvalRunDetail,
    EvalRunRequest,
    RetrievalConfig,
    RetrievalDebugTrace,
    StageTimingsMs,
)

PRESET_DOCS = {
    "rk3568-linux-driver-troubleshooting.md",
    "coding-agent-runtime-architecture.md",
    "microservice-gateway-sla-runbook.md",
}
FROZEN_CATEGORIES = {
    "exact_code": 6,
    "semantic_paraphrase": 6,
    "cross_section": 6,
    "refusal": 6,
}


# ---------------------------------------------------------------------------
# Helpers & stubs
# ---------------------------------------------------------------------------


def make_case(
    *,
    case_id: str = "case_1",
    category: str = "exact_code",
    expected_doc_names: Sequence[str] = ("doc_a.md",),
    expected_keywords: Sequence[str] = ("ERR_TEST_0x01", "0xABC"),
    should_refuse: bool = False,
) -> EvalCase:
    return EvalCase(
        case_id=case_id,
        category=category,
        question=f"question for {case_id}",
        expected_doc_names=list(expected_doc_names),
        expected_keywords=list(expected_keywords),
        should_refuse=should_refuse,
        reference_answer="reference",
    )


def make_citation(
    doc_name: str,
    text: str,
    *,
    index: int = 1,
    chunk_id: str = "chunk_1",
) -> CitationItem:
    return CitationItem(
        citation_index=index,
        chunk_id=chunk_id,
        doc_id=f"doc::{doc_name}",
        doc_name=doc_name,
        chunk_index=max(0, index - 1),
        heading_path="heading",
        text=text,
        score=0.9,
    )


def make_result(
    *,
    case_id: str = "case_1",
    should_refuse: bool = False,
    actual_refused: bool = False,
    recall_at_3: float = 1.0,
    recall_at_5: float = 1.0,
    mrr: float = 1.0,
    citation_faithfulness_value: float = 1.0,
    latency_ms: float = 1.0,
    is_bad_case: bool = False,
) -> EvalCaseResult:
    return EvalCaseResult(
        case_id=case_id,
        category="refusal" if should_refuse else "exact_code",
        mode="hybrid_rerank",
        question="question",
        should_refuse=should_refuse,
        actual_refused=actual_refused,
        refusal_correct=actual_refused == should_refuse,
        recall_at_3=recall_at_3,
        recall_at_5=recall_at_5,
        mrr=mrr,
        citation_faithfulness=citation_faithfulness_value,
        latency_ms=latency_ms,
        is_bad_case=is_bad_case,
    )


class StubRetriever:
    """In-memory RetrieverProtocol stub returning evidence built from EvalCase."""

    def __init__(
        self,
        cases: Sequence[EvalCase],
        *,
        drop_second_doc: bool = False,
        answer_refusals: bool = False,
        fail_question: str | None = None,
    ) -> None:
        self._cases = {case.question: case for case in cases}
        self._drop_second_doc = drop_second_doc
        self._answer_refusals = answer_refusals
        self._fail_question = fail_question
        self.calls: list[tuple[str, RetrievalConfig]] = []

    def retrieve(
        self,
        query: str,
        config: RetrievalConfig | None = None,
    ) -> tuple[list[CitationItem], RetrievalDebugTrace]:
        cfg = config or RetrievalConfig()
        self.calls.append((query, cfg))
        if self._fail_question is not None and query == self._fail_question:
            raise RuntimeError("boom")

        case = self._cases[query]
        trace = RetrievalDebugTrace(
            query=query,
            mode=cfg.mode,
            config=cfg,
            stage_timings_ms=StageTimingsMs(total_retrieval_ms=1.0),
        )
        if case.should_refuse and not self._answer_refusals:
            trace.refused = True
            trace.refusal_reason = "top1_score_below_threshold"
            return [], trace
        if case.should_refuse:
            trace.refused = False
            return [
                make_citation("forged-source.md", "fabricated answer", index=1)
            ], trace

        docs = list(case.expected_doc_names)
        if self._drop_second_doc and len(docs) > 1:
            docs = docs[:1]
        docs = docs[: cfg.top_k]

        citations: list[CitationItem] = []
        for index, doc_name in enumerate(docs, start=1):
            keyword_text = " ".join(case.expected_keywords)
            citations.append(
                make_citation(
                    doc_name,
                    f"{case.reference_answer} {keyword_text}",
                    index=index,
                    chunk_id=f"{case.case_id}_c{index}",
                )
            )
        return citations, trace


class RecordingStorage:
    """Minimal StorageProtocol stub that records persisted eval runs."""

    def __init__(self) -> None:
        self.saved: list[tuple[object, list[EvalCaseResult]]] = []

    def save_eval_run(self, summary, case_results) -> None:
        self.saved.append((summary, list(case_results)))


class FakeClock:
    """Monotonic fake clock that advances a fixed step on every read."""

    def __init__(self, step_ms: float = 5.0) -> None:
        self._now_ms = 0.0
        self._step_ms = step_ms

    def __call__(self) -> float:
        current = self._now_ms
        self._now_ms += self._step_ms
        return current / 1000.0


# ---------------------------------------------------------------------------
# Golden dataset
# ---------------------------------------------------------------------------


def test_golden_dataset_matches_frozen_schema_and_distribution() -> None:
    payload = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    assert payload["version"]
    assert payload["name"]
    cases = load_dataset()
    assert len(cases) == 24
    assert len({case.case_id for case in cases}) == 24

    counts = Counter(case.category for case in cases)
    assert counts == FROZEN_CATEGORIES
    assert payload["category_distribution"] == dict(counts)

    for case in cases:
        assert isinstance(case, EvalCase)
        assert case.question.strip()
        assert case.reference_answer.strip()
        if case.should_refuse:
            assert case.category == "refusal"
            assert case.expected_doc_names == []
            assert case.expected_keywords == []
        else:
            assert case.category != "refusal"
            assert case.expected_doc_names
            assert case.expected_keywords
            assert set(case.expected_doc_names).issubset(PRESET_DOCS)


def test_golden_dataset_covers_preset_docs_and_exact_tokens() -> None:
    cases = load_dataset()
    covered_docs = {
        doc_name
        for case in cases
        if not case.should_refuse
        for doc_name in case.expected_doc_names
    }
    assert covered_docs == PRESET_DOCS

    answerable_keywords = {
        keyword for case in cases if not case.should_refuse for keyword in case.expected_keywords
    }
    for exact_token in (
        "ERR_RK3568_I2C_NACK_0x12",
        "0xFDD60000",
        "GW-5032",
        "CMA_ALLOC_FAIL_ENOMEM",
        "copy_to_user",
        "wait_event_interruptible",
    ):
        assert exact_token in answerable_keywords

    refusal_questions = " ".join(case.question for case in cases if case.should_refuse)
    assert "ERR_RK3568_PCIe_0x99" in refusal_questions
    assert "GW-9999" in refusal_questions
    assert "CMA_ALLOC_FAIL_EAGAIN" in refusal_questions

    categories = {case.category for case in cases}
    assert categories == set(FROZEN_CATEGORIES)


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------


def test_recall_mrr_and_matched_keywords() -> None:
    case = make_case(expected_doc_names=["doc_a.md"], expected_keywords=["ERR_TEST_0x01"])
    citations = [
        make_citation("doc_b.md", "unrelated", index=1),
        make_citation("doc_a.md", "no exact token", index=2),
        make_citation("doc_a.md", "hit ERR_TEST_0x01", index=3),
    ]
    assert recall_at_k(citations, case, 2) == 0.0
    assert recall_at_k(citations, case, 3) == 1.0
    assert evidence_coverage_at_k(citations, case, 3) == 1.0
    assert reciprocal_rank(citations, case) == pytest.approx(1.0 / 3.0)
    assert matched_keywords(citations, case) == ["ERR_TEST_0x01"]

    # Documentation match alone is not evidence unless keywords are present.
    weak = [make_citation("doc_a.md", "nothing relevant", index=1)]
    assert recall_at_k(weak, case, 5) == 0.0
    assert reciprocal_rank(weak, case) == 0.0


def test_recall_handles_multi_document_coverage() -> None:
    case = make_case(
        category="cross_section",
        expected_doc_names=["doc_a.md", "doc_b.md"],
        expected_keywords=["K1", "K2"],
    )
    citations = [
        make_citation("doc_a.md", "K1 evidence", index=1),
        make_citation("doc_b.md", "unrelated", index=2),
        make_citation("doc_a.md", "K1 duplicate", index=3),
        make_citation("doc_b.md", "K2 evidence", index=4),
    ]
    assert recall_at_k(citations, case, 3) == 0.5
    assert recall_at_k(citations, case, 5) == 1.0
    assert reciprocal_rank(citations, case) == 1.0

    refusal_case = make_case(should_refuse=True, expected_doc_names=[], expected_keywords=[])
    assert recall_at_k(citations, refusal_case, 5) == 0.0


def test_refusal_accuracy_counts_false_refusals() -> None:
    correct_refusal = make_result(
        case_id="ref_ok", should_refuse=True, actual_refused=True, recall_at_3=0.0, recall_at_5=0.0
    )
    false_refusal = make_result(
        case_id="answer_but_refused", should_refuse=False, actual_refused=True
    )
    assert refusal_accuracy([correct_refusal]) == 1.0
    assert refusal_accuracy([correct_refusal, false_refusal]) == 0.5
    assert refusal_accuracy([]) == 0.0


def test_citation_faithfulness_legality_and_overlap() -> None:
    case = make_case(expected_keywords=["ERR_TEST_0x01", "0xABC"])
    good = [
        make_citation("doc_a.md", "ERR_TEST_0x01 detail", index=1),
        make_citation("doc_a.md", "0xABC detail", index=2),
    ]
    assert citation_index_legality(good) == 1.0
    assert citation_faithfulness(good, case) == 1.0

    bad_indices = [
        make_citation("doc_a.md", "ERR_TEST_0x01 detail", index=1),
        make_citation("doc_a.md", "0xABC detail", index=3),
    ]
    assert citation_index_legality(bad_indices) == 0.5
    assert citation_faithfulness(bad_indices, case) == pytest.approx(0.75)

    partial = [make_citation("doc_a.md", "ERR_TEST_0x01 only", index=1)]
    assert citation_faithfulness(partial, case) == pytest.approx(0.75)

    assert citation_faithfulness([], case) == 0.0
    refusal_case = make_case(should_refuse=True, expected_doc_names=[], expected_keywords=[])
    assert citation_faithfulness([], refusal_case) == 1.0
    assert citation_faithfulness([], refusal_case, refused=True) == 1.0
    assert citation_faithfulness([], refusal_case, refused=False) == 0.0


def test_citation_markers_are_validated_when_answer_is_supplied() -> None:
    case = make_case(expected_keywords=["ERR_TEST_0x01"])
    citations = [
        make_citation("doc_a.md", "ERR_TEST_0x01 detail", index=1),
        make_citation("doc_a.md", "extra detail", index=2),
    ]
    assert citation_marker_legality("plain answer", 2) == 0.0
    assert citation_marker_legality("see [1] and [2]", 2) == 1.0
    assert citation_marker_legality("see [1] and [9]", 2) == 0.5
    assert citation_faithfulness(citations, case, answer="see [1] and [9]") == pytest.approx(0.75)


def test_percentiles_and_latency_boundaries() -> None:
    assert percentile([], 50) == 0.0
    assert percentile([42.0], 95) == 42.0
    assert percentile([10.0, 20.0, 30.0, 40.0], 50) == 25.0
    assert percentile([10.0, 20.0, 30.0, 40.0], 95) == pytest.approx(38.5)
    assert latency_percentiles([]) == (0.0, 0.0)
    p50, p95 = latency_percentiles([4.0, 8.0, 12.0])
    assert p50 <= p95
    with pytest.raises(ValueError):
        percentile([1.0], 101)


def test_aggregate_strategy_metrics_excludes_refusals_from_recall() -> None:
    results = [
        make_result(
            case_id="a",
            recall_at_3=1.0,
            recall_at_5=1.0,
            mrr=1.0,
            citation_faithfulness_value=0.9,
            latency_ms=10.0,
        ),
        make_result(
            case_id="b",
            recall_at_3=0.5,
            recall_at_5=1.0,
            mrr=0.5,
            citation_faithfulness_value=0.8,
            latency_ms=20.0,
        ),
        make_result(
            case_id="ref",
            should_refuse=True,
            actual_refused=True,
            recall_at_3=0.0,
            recall_at_5=0.0,
            mrr=0.0,
            citation_faithfulness_value=1.0,
            latency_ms=30.0,
            is_bad_case=True,
        ),
    ]
    metrics = aggregate_strategy_metrics("hybrid_rerank", results)
    assert metrics.mode == "hybrid_rerank"
    assert metrics.total_cases == 3
    assert metrics.recall_at_3 == pytest.approx(0.75)
    assert metrics.recall_at_5 == pytest.approx(1.0)
    assert metrics.mrr == pytest.approx(0.75)
    assert metrics.refusal_accuracy == 1.0
    assert metrics.citation_faithfulness == pytest.approx(0.9)
    assert metrics.p50_latency_ms == 20.0
    assert metrics.p95_latency_ms == pytest.approx(29.0)
    assert metrics.bad_case_count == 1

    empty = aggregate_strategy_metrics("bm25_only", [])
    assert empty.total_cases == 0
    assert empty.recall_at_5 == 0.0
    assert empty.p95_latency_ms == 0.0


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------


def test_runner_runs_four_strategy_matrix_and_persists() -> None:
    cases = load_dataset()
    retriever = StubRetriever(cases)
    storage = RecordingStorage()
    runner = EvalRunner(retriever, storage=storage, dataset=cases, clock=FakeClock())
    detail = runner.run()

    assert detail.summary.status == "completed"
    assert detail.summary.dataset_size == 24
    assert detail.summary.modes == list(DEFAULT_MODES)
    assert len(detail.summary.metrics_by_mode) == 4
    assert len(detail.case_results) == 96
    assert detail.summary.duration_ms >= 0.0

    for metrics in detail.summary.metrics_by_mode:
        assert metrics.total_cases == 24
        assert metrics.recall_at_5 == pytest.approx(1.0)
        assert metrics.refusal_accuracy == pytest.approx(1.0)
        assert metrics.citation_faithfulness == pytest.approx(1.0)
        assert metrics.bad_case_count == 0

    for result in detail.case_results:
        assert result.latency_ms == pytest.approx(5.0, abs=1e-6)
        assert result.is_bad_case is False

    assert len(storage.saved) == 1
    saved_summary, saved_results = storage.saved[0]
    assert saved_summary.run_id == detail.summary.run_id
    assert len(saved_results) == 96
    assert len(retriever.calls) == 96


def test_runner_supports_case_filter_modes_and_run_name() -> None:
    cases = load_dataset()
    runner = EvalRunner(StubRetriever(cases), dataset=cases, clock=FakeClock())
    detail = runner.run(
        EvalRunRequest(
            modes=["vector_only"],
            top_k=3,
            case_ids=["ec_01"],
            run_name="smoke run",
        )
    )
    assert detail.summary.run_name == "smoke run"
    assert detail.summary.dataset_size == 1
    assert detail.summary.modes == ["vector_only"]
    assert len(detail.case_results) == 1
    assert detail.case_results[0].case_id == "ec_01"
    assert detail.case_results[0].mode == "vector_only"
    assert detail.case_results[0].top_chunk_ids == ["ec_01_c1"]

    with pytest.raises(ValueError, match="Unknown evaluation case ids"):
        runner.run(EvalRunRequest(case_ids=["missing_case"]))
    with pytest.raises(ValueError, match="At least one retrieval mode"):
        runner.run(EvalRunRequest(modes=[]))
    with pytest.raises(ValueError, match="No evaluation cases selected"):
        runner.run(EvalRunRequest(case_ids=[]))


def test_runner_marks_bad_cases_for_missing_evidence() -> None:
    cases = load_dataset()
    runner = EvalRunner(
        StubRetriever(cases, drop_second_doc=True),
        dataset=cases,
        clock=FakeClock(),
    )
    detail = runner.run(EvalRunRequest(modes=["hybrid_rrf"], case_ids=["mh_06"]))
    result = detail.case_results[0]
    assert result.case_id == "mh_06"
    assert result.recall_at_5 == 0.5
    assert result.is_bad_case is True
    assert result.failure_reason is not None
    assert "coverage=0.50" in result.failure_reason
    assert detail.summary.metrics_by_mode[0].bad_case_count == 1


def test_runner_marks_bad_cases_for_wrong_refusal_decision() -> None:
    cases = load_dataset()
    runner = EvalRunner(
        StubRetriever(cases, answer_refusals=True),
        dataset=cases,
        clock=FakeClock(),
    )
    detail = runner.run(EvalRunRequest(modes=["hybrid_rerank"], case_ids=["ref_01"]))
    result = detail.case_results[0]
    assert result.should_refuse is True
    assert result.actual_refused is False
    assert result.refusal_correct is False
    assert result.is_bad_case is True
    assert result.failure_reason is not None
    assert "expected refusal" in result.failure_reason


def test_runner_isolates_retriever_exceptions_per_case() -> None:
    cases = load_dataset()
    first_question = cases[0].question
    runner = EvalRunner(
        StubRetriever(cases, fail_question=first_question),
        dataset=cases,
        clock=FakeClock(),
    )
    detail = runner.run(
        EvalRunRequest(modes=["bm25_only"], case_ids=[cases[0].case_id, cases[1].case_id])
    )
    assert len(detail.case_results) == 2
    failed, ok = detail.case_results
    assert failed.is_bad_case is True
    assert failed.failure_reason is not None
    assert "retriever error: RuntimeError: boom" in failed.failure_reason
    assert ok.is_bad_case is False
    assert detail.summary.status == "completed"


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------


def _report_detail() -> EvalRunDetail:
    cases = load_dataset()
    runner = EvalRunner(
        StubRetriever(cases, drop_second_doc=True),
        dataset=cases,
        clock=FakeClock(),
    )
    return runner.run(EvalRunRequest(run_name="Report <Smoke> & Test"))


def test_markdown_report_contains_comparison_and_bad_cases() -> None:
    detail = _report_detail()
    markdown = render_markdown_report(detail)
    assert "# Hybrid RAG 自动化评测报告" in markdown
    assert "Report <Smoke> & Test" in markdown
    assert "| 策略 | Recall@3 |" in markdown
    for mode in DEFAULT_MODES:
        assert mode in markdown
    assert "Bad-case 明细" in markdown
    assert "mh_06" in markdown
    assert "coverage=0.50" in markdown
    assert "Recall@3 / Recall@5 / MRR 仅在 18 道可回答题上统计" in markdown
    assert render_report(detail, "md") == markdown
    with pytest.raises(ValueError):
        render_report(detail, "pdf")


def test_html_report_is_single_file_zero_cdn_with_inline_svg() -> None:
    detail = _report_detail()
    html_report = render_html_report(detail)
    assert html_report.startswith("<!DOCTYPE html>")
    assert '<html lang="zh-CN">' in html_report
    assert "<style>" in html_report
    assert "<svg" in html_report
    assert "Report &lt;Smoke&gt; &amp; Test" in html_report
    assert "mh_06" in html_report
    for mode in DEFAULT_MODES:
        assert mode in html_report
    lowered = html_report.lower()
    assert "<script" not in lowered
    assert "<link" not in lowered
    assert "@import" not in lowered
    assert "cdn." not in lowered
    assert "http://" not in lowered
    assert "https://" not in lowered
    assert 'src="' not in lowered


def test_write_reports_creates_markdown_and_html_files(tmp_path: Path) -> None:
    detail = _report_detail()
    paths = write_reports(detail, tmp_path / "reports", stem="../escape/name")
    assert paths["md"].exists()
    assert paths["html"].exists()
    assert paths["md"].parent == tmp_path / "reports"
    assert paths["html"].parent == tmp_path / "reports"
    assert paths["md"].name == "escape-name.md"
    assert paths["html"].name == "escape-name.html"
    assert paths["md"].read_text(encoding="utf-8").startswith("# Hybrid RAG")
    assert "<svg" in paths["html"].read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def test_cli_generates_reports_with_demo_retriever(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    output_dir = tmp_path / "cli-reports"
    exit_code = cli.main(
        [
            "--output-dir",
            str(output_dir),
            "--modes",
            "vector_only",
            "--case-id",
            "mh_06",
        ]
    )
    assert exit_code == 0
    captured = capsys.readouterr()
    assert "DemoRetriever" in captured.out
    assert "Reports" in captured.out

    reports = sorted(output_dir.iterdir())
    assert {path.suffix for path in reports} == {".md", ".html"}
    html_path = next(path for path in reports if path.suffix == ".html")
    html_report = html_path.read_text(encoding="utf-8")
    assert "<svg" in html_report
    assert "mh_06" in html_report
    assert "http://" not in html_report
    assert "https://" not in html_report

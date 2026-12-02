"""Metric primitives for the hybrid RAG evaluation engine.

The functions in this module are deliberately pure and dependency-free so they
can be unit-tested against plain ``CitationItem`` / ``EvalCase`` objects.  The
runner only orchestrates retriever calls; all scoring arithmetic lives here.

Metric definitions
------------------
* ``Recall@K`` - coverage of ``expected_doc_names`` by *relevant* citations in
  the top-K.  A citation is relevant when its document matches an expected
  document **and** it contains at least one expected keyword.  Multi-document
  cases therefore score 0.5 when only one of two expected documents is found.
* ``MRR`` - reciprocal rank of the first relevant citation.
* ``Refusal accuracy`` - fraction of cases whose refusal decision matches
  ``should_refuse`` (including false refusals on answerable cases).
* ``Citation faithfulness`` - 50% citation-index / ``[k]`` marker legality and
  50% expected-keyword coverage inside the cited evidence.
* ``P50 / P95`` - linearly interpolated latency percentiles in milliseconds.

Recall and MRR are only meaningful for answerable cases, so
:func:`aggregate_strategy_metrics` averages them over cases whose
``should_refuse`` flag is false.  Refusal accuracy and citation faithfulness
are averaged over every case.
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence

from app.schemas import (
    CitationItem,
    EvalCase,
    EvalCaseResult,
    RetrievalMode,
    StrategyMetrics,
)

__all__ = [
    "aggregate_strategy_metrics",
    "citation_faithfulness",
    "citation_index_legality",
    "citation_marker_legality",
    "evidence_coverage_at_k",
    "first_relevant_rank",
    "keyword_matches",
    "latency_percentiles",
    "matched_keywords",
    "mean",
    "percentile",
    "recall_at_k",
    "reciprocal_rank",
    "refusal_accuracy",
]

_MARKER_RE = re.compile(r"\[(\d+)\]")


# ---------------------------------------------------------------------------
# Small numeric helpers
# ---------------------------------------------------------------------------


def _clamp01(value: float) -> float:
    """Clamp a metric to the inclusive [0.0, 1.0] range used by the contracts."""
    if not math.isfinite(value):
        return 0.0
    return max(0.0, min(1.0, float(value)))


def mean(values: Sequence[float]) -> float:
    """Return the arithmetic mean, or ``0.0`` for an empty sequence."""
    if not values:
        return 0.0
    return sum(values) / len(values)


def percentile(values: Sequence[float], p: float) -> float:
    """Linearly interpolated percentile (``p`` in ``[0, 100]``).

    Empty input returns ``0.0`` and a single sample returns itself, which keeps
    the runner robust when a strategy fails before recording any latency.
    """
    if not 0.0 <= p <= 100.0:
        raise ValueError("percentile must be between 0 and 100")
    if not values:
        return 0.0
    ordered = sorted(float(value) for value in values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * (p / 100.0)
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    weight = position - lower
    return ordered[lower] * (1.0 - weight) + ordered[upper] * weight


def latency_percentiles(latencies: Sequence[float]) -> tuple[float, float]:
    """Return ``(P50, P95)`` latency percentile pair."""
    return percentile(latencies, 50.0), percentile(latencies, 95.0)


# ---------------------------------------------------------------------------
# Keyword / citation relevance
# ---------------------------------------------------------------------------


def keyword_matches(text: str, keywords: Sequence[str]) -> list[str]:
    """Return the expected keywords found in ``text`` (case-insensitive)."""
    haystack = (text or "").casefold()
    matched: list[str] = []
    for keyword in keywords:
        needle = (keyword or "").casefold().strip()
        if not needle:
            continue
        if needle in haystack and keyword not in matched:
            matched.append(keyword)
    return matched


def _citation_text(citation: CitationItem) -> str:
    return f"{citation.heading_path}\n{citation.text}"


def _is_relevant(citation: CitationItem, case: EvalCase) -> bool:
    """A citation is relevant when it matches expected docs and keywords."""
    if case.expected_doc_names and citation.doc_name not in case.expected_doc_names:
        return False
    if case.expected_keywords:
        return bool(keyword_matches(_citation_text(citation), case.expected_keywords))
    return bool(case.expected_doc_names)


def matched_keywords(
    citations: Sequence[CitationItem],
    case: EvalCase,
    top_k: int | None = None,
) -> list[str]:
    """Return the union of expected keywords present in the selected citations."""
    selected = citations[:top_k] if top_k is not None else citations
    found: list[str] = []
    for citation in selected:
        for keyword in keyword_matches(_citation_text(citation), case.expected_keywords):
            if keyword not in found:
                found.append(keyword)
    return found


def evidence_coverage_at_k(
    citations: Sequence[CitationItem],
    case: EvalCase,
    k: int,
) -> float:
    """Fraction of expected documents covered by relevant citations in top-K."""
    if k <= 0 or not case.expected_doc_names:
        return 0.0
    covered = {
        citation.doc_name
        for citation in citations[:k]
        if citation.doc_name in case.expected_doc_names and _is_relevant(citation, case)
    }
    return _clamp01(len(covered) / len(case.expected_doc_names))


def recall_at_k(citations: Sequence[CitationItem], case: EvalCase, k: int) -> float:
    """Public ``Recall@K`` helper."""
    return evidence_coverage_at_k(citations, case, k)


def first_relevant_rank(citations: Sequence[CitationItem], case: EvalCase) -> int:
    """1-based rank of the first relevant citation, or ``0`` when absent."""
    for rank, citation in enumerate(citations, start=1):
        if _is_relevant(citation, case):
            return rank
    return 0


def reciprocal_rank(citations: Sequence[CitationItem], case: EvalCase) -> float:
    """``MRR`` contribution of one case."""
    rank = first_relevant_rank(citations, case)
    return 1.0 / rank if rank else 0.0


# ---------------------------------------------------------------------------
# Refusal & citation faithfulness
# ---------------------------------------------------------------------------


def refusal_accuracy(results: Sequence[EvalCaseResult]) -> float:
    """Fraction of per-case results with the correct refusal decision."""
    if not results:
        return 0.0
    correct = sum(1.0 for result in results if result.refusal_correct)
    return _clamp01(correct / len(results))


def citation_index_legality(citations: Sequence[CitationItem]) -> float:
    """Fraction of citations carrying valid, unique 1-based indices.

    A fully legal citation list uses exactly ``1..N``; anything else degrades
    proportionally (used for the "引用标号合法性" half of faithfulness).
    """
    if not citations:
        return 1.0
    total = len(citations)
    valid = 0
    seen: set[int] = set()
    for citation in citations:
        index = citation.citation_index
        if 1 <= index <= total and index not in seen:
            valid += 1
            seen.add(index)
    return _clamp01(valid / total)


def citation_marker_legality(answer: str, citation_count: int) -> float:
    """Fraction of ``[k]`` markers in ``answer`` that reference an existing citation.

    An answer without any marker scores ``0.0`` because it is ungrounded.
    """
    markers = _MARKER_RE.findall(answer or "")
    if not markers:
        return 0.0
    valid = sum(1 for marker in markers if 1 <= int(marker) <= citation_count)
    return _clamp01(valid / len(markers))


def citation_faithfulness(
    citations: Sequence[CitationItem],
    case: EvalCase,
    answer: str | None = None,
    refused: bool | None = None,
) -> float:
    """Citation faithfulness in ``[0, 1]``.

    The score mixes citation legality (index sequence, or inline ``[k]``
    markers when an answer is supplied) with expected-keyword coverage inside
    the cited evidence.  A correctly refused case with no citations is fully
    faithful; an answerable case with no citations is not.  ``refused`` lets the
    runner disambiguate a refusal case that wrongly answered without citations.
    """
    if case.should_refuse and not citations and refused is not False:
        return 1.0
    if not citations:
        return 0.0

    if answer is not None and _MARKER_RE.search(answer):
        index_score = citation_marker_legality(answer, len(citations))
    else:
        index_score = citation_index_legality(citations)

    if case.expected_keywords:
        evidence_text = "\n".join(_citation_text(citation) for citation in citations)
        evidence_score = len(keyword_matches(evidence_text, case.expected_keywords)) / len(
            case.expected_keywords
        )
    else:
        evidence_score = 1.0

    return _clamp01(0.5 * index_score + 0.5 * evidence_score)


# ---------------------------------------------------------------------------
# Aggregation
# ---------------------------------------------------------------------------


def aggregate_strategy_metrics(
    mode: RetrievalMode,
    results: Sequence[EvalCaseResult],
) -> StrategyMetrics:
    """Aggregate per-case results into the frozen ``StrategyMetrics`` contract.

    Recall@3 / Recall@5 / MRR are averaged over answerable cases only.  Refusal
    accuracy and citation faithfulness are averaged over every case.  Latency
    percentiles use all recorded case latencies.
    """
    rows = list(results)
    answerable = [row for row in rows if not row.should_refuse]
    answerable_count = len(answerable)

    def _answerable_mean(attribute: str) -> float:
        if not answerable_count:
            return 0.0
        return _clamp01(
            sum(float(getattr(row, attribute)) for row in answerable) / answerable_count
        )

    p50, p95 = latency_percentiles([row.latency_ms for row in rows])

    return StrategyMetrics(
        mode=mode,
        total_cases=len(rows),
        recall_at_3=_answerable_mean("recall_at_3"),
        recall_at_5=_answerable_mean("recall_at_5"),
        mrr=_answerable_mean("mrr"),
        refusal_accuracy=refusal_accuracy(rows),
        citation_faithfulness=_clamp01(
            mean([float(row.citation_faithfulness) for row in rows])
        ),
        p50_latency_ms=max(0.0, p50),
        p95_latency_ms=max(0.0, p95),
        bad_case_count=sum(1 for row in rows if row.is_bad_case),
    )

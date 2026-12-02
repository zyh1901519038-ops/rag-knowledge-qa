import math
import re
from collections.abc import Sequence

import httpx

from app.retrieval.embedder import ProviderError
from app.retrieval.tokenizer import technical_terms, tokenize
from app.schemas import ScoredChunk


def _rank(rows: list[ScoredChunk], top_k: int) -> list[ScoredChunk]:
    rows.sort(key=lambda row: -row.rerank_score)
    return [
        row.model_copy(
            update={
                "rank": rank,
                "rank_delta": row.rrf_rank - rank if row.rrf_rank else None,
                "score": row.rerank_score,
            }
        )
        for rank, row in enumerate(rows[:top_k], 1)
    ]


class HeuristicCrossReranker:
    model_name = "heuristic_cross"

    def rerank(
        self,
        query: str,
        candidates: Sequence[ScoredChunk],
        top_k: int,
    ) -> list[ScoredChunk]:
        terms = {t.casefold() for t in tokenize(query)}
        codes = technical_terms(query)
        phrase = query.casefold().strip(" ?!？。！")
        results = []
        for row in candidates:
            body = row.text.casefold()
            body_terms = {t.casefold() for t in tokenize(row.text)}
            heading = {t.casefold() for t in tokenize(row.heading_path)}
            positions = [
                match.start()
                for match in re.finditer(r"[A-Za-z0-9_-]+|[\u3400-\u9fff]", body)
                if match.group() in terms
            ]
            matching = terms & (body_terms | heading)
            density = 0.0
            if len(positions) > 1 and len(matching) > 1:
                density = max(
                    1 / (1 + (b - a) / 36) for a, b in zip(positions, positions[1:], strict=False)
                )
            exact = bool(codes & (body_terms | heading)) or (
                len(phrase) >= 2
                and bool(
                    re.search(
                        rf"(?<![a-z0-9_-]){re.escape(phrase)}(?![a-z0-9_-])",
                        body,
                    )
                )
            )
            breakdown = {
                "exact_match": 0.40 * exact,
                "term_coverage": 0.33 * len(matching) / max(1, len(terms)),
                "heading_match": 0.13 * len(terms & heading) / max(1, len(terms)),
                "co_occurrence": 0.07 * bool(row.bm25_rank and row.vector_rank),
                "term_proximity": 0.07 * density,
            }
            score = sum(breakdown.values())
            results.append(
                row.model_copy(
                    update={
                        "rerank_score": min(1.0, score),
                        "score_breakdown": breakdown,
                    }
                )
            )
        return _rank(results, top_k)


class APIReranker:
    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.siliconflow.cn/v1",
        model: str = "BAAI/bge-reranker-v2-m3",
    ) -> None:
        self._key = api_key
        self.base_url = base_url.rstrip("/")
        self.model_name = model

    def rerank(
        self,
        query: str,
        candidates: Sequence[ScoredChunk],
        top_k: int,
    ) -> list[ScoredChunk]:
        if not candidates:
            return []
        try:
            response = httpx.post(
                f"{self.base_url}/rerank",
                headers={"Authorization": f"Bearer {self._key}"},
                json={
                    "model": self.model_name,
                    "query": query,
                    "top_n": top_k,
                    "documents": [f"{row.heading_path}\n{row.text}" for row in candidates],
                },
                timeout=30,
            )
            response.raise_for_status()
            rows = []
            seen = set()
            for result in response.json()["results"]:
                index = result["index"]
                score = float(result["relevance_score"])
                if not 0 <= index < len(candidates) or index in seen or not math.isfinite(score):
                    raise ValueError("Invalid rerank result")
                seen.add(index)
                score = max(0.0, min(1.0, score))
                rows.append(
                    candidates[index].model_copy(
                        update={
                            "rerank_score": score,
                            "score_breakdown": {"api_relevance": score},
                        }
                    )
                )
        except (httpx.HTTPError, httpx.InvalidURL, ValueError, KeyError, TypeError):
            raise ProviderError("Rerank provider request failed.") from None
        return _rank(rows, top_k)

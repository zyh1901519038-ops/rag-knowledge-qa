from collections.abc import Iterable
from time import perf_counter

import numpy as np

from app.retrieval.base import EmbedderProtocol, RerankerProtocol
from app.retrieval.bm25 import BM25Okapi, matched_terms
from app.retrieval.embedder import LocalProjEmbedder
from app.retrieval.fusion import reciprocal_rank_fusion
from app.retrieval.reranker import HeuristicCrossReranker
from app.retrieval.tokenizer import technical_terms, tokenize
from app.schemas import CitationItem, RetrievalConfig, RetrievalDebugTrace, ScoredChunk
from app.storage.base import StorageProtocol


class HybridRetriever:
    def __init__(
        self,
        storage: StorageProtocol,
        embedder: EmbedderProtocol | None = None,
        reranker: RerankerProtocol | None = None,
    ) -> None:
        self.storage = storage
        self.embedder = embedder if embedder is not None else LocalProjEmbedder()
        self.reranker = reranker if reranker is not None else HeuristicCrossReranker()

    def retrieve(
        self,
        query: str,
        config: RetrievalConfig | None = None,
    ) -> tuple[list[CitationItem], RetrievalDebugTrace]:
        start = perf_counter()
        config = config or RetrievalConfig()
        query_tokens = tokenize(query)
        trace = RetrievalDebugTrace(
            query=query,
            mode=config.mode,
            config=config,
            query_tokens=query_tokens,
            embed_model=self.embedder.model_name,
            reranker_model=self.reranker.model_name,
        )
        times = trace.stage_timings_ms
        times.tokenize_ms = (perf_counter() - start) * 1000
        chunks = self.storage.list_chunks(config.doc_ids) if config.doc_ids != [] else []
        candidates = {}
        tokenized = []
        tick = perf_counter()
        for chunk in chunks:
            tokens = tokenize(f"{chunk.heading_path}\n{chunk.text}")
            tokenized.append(tokens)
            candidates[chunk.id] = ScoredChunk(
                **chunk.model_dump(
                    include={
                        "doc_id",
                        "doc_name",
                        "chunk_index",
                        "heading_path",
                        "page_no",
                        "line_start",
                        "line_end",
                        "text",
                    }
                ),
                chunk_id=chunk.id,
                rank=1,
                score=0,
                matched_terms=matched_terms(query_tokens, {t.casefold() for t in tokens}),
            )
        times.tokenize_ms += (perf_counter() - tick) * 1000

        if config.mode != "vector_only":
            tick = perf_counter()
            scores = BM25Okapi(tokenized).get_scores(query_tokens)
            trace.bm25_top_k = self._stage(candidates, zip(candidates, scores, strict=True), "bm25")
            times.bm25_ms = (perf_counter() - tick) * 1000

        if config.mode != "bm25_only" and chunks:
            tick = perf_counter()
            stored, vectors = self.storage.load_chunks_with_vectors(
                config.doc_ids,
                self.embedder.model_name,
            )
            by_id = {}
            if vectors.shape == (len(stored), self.embedder.dimension):
                by_id = {
                    chunk.id: vector
                    for chunk, vector in zip(stored, vectors, strict=True)
                    if chunk.embed_model == self.embedder.model_name
                    and np.isfinite(vector).all()
                    and np.any(vector)
                }
            missing = [chunk for chunk in chunks if chunk.id not in by_id]
            if missing:
                computed = self.embedder.embed_texts([chunk.text for chunk in missing])
                by_id.update(zip((chunk.id for chunk in missing), computed, strict=True))
            query_vector = self.embedder.embed_query(query)
            matrix = np.stack([by_id[chunk.id] for chunk in chunks])
            norms = np.linalg.norm(matrix, axis=1)
            scores = np.divide(
                matrix @ query_vector, norms, out=np.zeros_like(norms), where=norms > 0
            )
            trace.vector_top_k = self._stage(
                candidates,
                zip(candidates, scores, strict=True),
                "vector",
                floor=0.10,
            )
            times.vector_ms = (perf_counter() - tick) * 1000

        if config.mode.startswith("hybrid"):
            tick = perf_counter()
            trace.rrf_merged = reciprocal_rank_fusion(trace.bm25_top_k, trace.vector_top_k, config)
            ranked = trace.rrf_merged
            times.rrf_ms = (perf_counter() - tick) * 1000
        else:
            ranked = trace.bm25_top_k or trace.vector_top_k

        tick = perf_counter()
        reranker = self.reranker if config.mode == "hybrid_rerank" else HeuristicCrossReranker()
        requested_codes = technical_terms(query)
        grounded = ranked
        if requested_codes:
            code_parts = {t.casefold() for code in requested_codes for t in tokenize(code)}
            grounded = [
                row
                for row in ranked
                if requested_codes & technical_terms(f"{row.heading_path}\n{row.text}")
                or any(
                    len(term) > 1 and term.casefold() not in code_parts
                    for term in row.matched_terms
                )
            ]
        if config.mode != "hybrid_rerank":
            grounded = grounded[: config.top_k]
        confidence = reranker.rerank(query, grounded, config.top_k)
        trace.reranked_final = confidence if config.mode == "hybrid_rerank" else grounded
        times.rerank_ms = (perf_counter() - tick) * 1000
        top_score = confidence[0].rerank_score if confidence else 0.0
        # Vector-only and RRF can also answer paraphrases with strong cosine evidence.
        if config.mode in {"vector_only", "hybrid_rrf"}:
            top_score = max(top_score or 0, max((r.vector_score or 0 for r in grounded), default=0))
        cited_codes = (
            set().union(
                *(
                    technical_terms(f"{row.heading_path}\n{row.text}")
                    for row in trace.reranked_final
                )
            )
            if requested_codes
            else set()
        )
        trace.refused = (
            not trace.reranked_final
            or not requested_codes <= cited_codes
            or (top_score or 0) < config.min_rerank_score
        )
        if trace.refused:
            trace.refusal_reason = "top1_score_below_threshold"
        times.total_retrieval_ms = (perf_counter() - start) * 1000
        if trace.refused:
            return [], trace

        fields = set(CitationItem.model_fields) - {"citation_index"}
        citations = [
            CitationItem(citation_index=i, **row.model_dump(include=fields))
            for i, row in enumerate(trace.reranked_final, 1)
        ]
        return citations, trace

    @staticmethod
    def _stage(
        candidates: dict[str, ScoredChunk],
        scores: Iterable[tuple[str, float]],
        name: str,
        floor: float = 0.0,
    ) -> list[ScoredChunk]:
        ordered = sorted(
            ((chunk_id, float(score)) for chunk_id, score in scores if score > floor),
            key=lambda pair: (-pair[1], pair[0]),
        )[:20]
        return [
            candidates[chunk_id].model_copy(
                update={
                    "rank": rank,
                    "score": score,
                    f"{name}_score": score,
                    f"{name}_rank": rank,
                }
            )
            for rank, (chunk_id, score) in enumerate(ordered, 1)
        ]

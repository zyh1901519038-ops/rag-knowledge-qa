from app.schemas import RetrievalConfig, ScoredChunk


def reciprocal_rank_fusion(
    sparse: list[ScoredChunk],
    dense: list[ScoredChunk],
    config: RetrievalConfig,
) -> list[ScoredChunk]:
    merged = {}
    for rows, weight, stage in (
        (sparse, config.bm25_weight, "bm25"),
        (dense, config.vector_weight, "vector"),
    ):
        for row in rows:
            existing = merged.get(row.chunk_id, row)
            score = (existing.rrf_score or 0.0) + weight / (config.rrf_k + row.rank)
            merged[row.chunk_id] = existing.model_copy(
                update={
                    f"{stage}_rank": row.rank,
                    f"{stage}_score": row.score,
                    "rrf_score": score,
                    "matched_terms": row.matched_terms or existing.matched_terms,
                }
            )
    ordered = sorted(
        (row for row in merged.values() if row.rrf_score),
        key=lambda row: (-row.rrf_score, row.chunk_id),
    )
    return [
        row.model_copy(update={"rank": rank, "rrf_rank": rank, "score": row.rrf_score})
        for rank, row in enumerate(ordered, 1)
    ]

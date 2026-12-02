from fastapi import APIRouter, Request

from app.schemas import DemoStatusResponse, HealthResponse

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
def health(request: Request) -> HealthResponse:
    state = request.app.state
    documents = state.storage.list_documents()
    return HealthResponse(
        document_count=len(documents),
        chunk_count=sum(doc.chunk_count for doc in documents),
        embed_model=state.embedder.model_name,
        reranker_model=state.reranker_model,
        llm_configured=bool(state.settings.llm_api_key and not state.settings.llm_offline),
        public_demo_mode=state.settings.public_demo_mode,
    )


@router.get("/demo/status", response_model=DemoStatusResponse)
def demo_status(request: Request) -> DemoStatusResponse:
    state = request.app.state
    settings = state.settings
    used, exhausted = state.guard.budget_status()
    mode = "offline"
    if settings.llm_api_key and not settings.llm_offline:
        mode = "budget_fallback" if exhausted else "configured"
    return DemoStatusResponse(
        public_demo_mode=settings.public_demo_mode,
        llm_mode=mode,
        daily_token_budget=settings.daily_token_budget,
        daily_tokens_used=used,
        budget_exhausted=exhausted,
        max_upload_bytes=settings.max_upload_bytes,
        max_chunks_per_doc=settings.max_chunks_per_doc,
        max_custom_docs=settings.max_custom_docs,
        current_custom_docs=state.storage.count_custom_documents(),
        preset_docs_readonly=settings.public_demo_mode,
        rate_limits_per_hour=state.guard.rate_limits if settings.public_demo_mode else {},
        notice="Daily token budget exhausted. Answers use offline synthesis." if exhausted else "",
    )


@router.post("/demo/reset")
def reset_demo(request: Request):
    state = request.app.state
    with state.guard.document_lock:
        return {
            "deleted_custom_docs": state.storage.delete_custom_documents(),
            "cleared_messages": state.storage.clear_messages(),
            "preset_docs": sum(doc.is_preset for doc in state.storage.list_documents()),
        }

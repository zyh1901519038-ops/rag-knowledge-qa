from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from starlette.exceptions import HTTPException

from app.api import routes_chat, routes_docs, routes_eval, routes_health
from app.config import Settings
from app.retrieval.base import EmbedderProtocol, RerankerProtocol, RetrieverProtocol
from app.retrieval.embedder import LocalProjEmbedder, OpenAICompatEmbedder, ProviderError
from app.retrieval.pipeline import HybridRetriever
from app.retrieval.reranker import APIReranker, HeuristicCrossReranker
from app.security.guard import ApiError, DemoGuard
from app.storage.base import StorageProtocol


def create_app(
    storage: StorageProtocol | None = None,
    retriever: RetrieverProtocol | None = None,
    eval_runner=None,
    *,
    settings: Settings | None = None,
    embedder: EmbedderProtocol | None = None,
    reranker: RerankerProtocol | None = None,
) -> FastAPI:
    settings = settings if settings is not None else Settings()
    if embedder is None:
        if settings.embed_api_key:
            embedder = OpenAICompatEmbedder(
                settings.embed_api_key.get_secret_value(),
                settings.embed_base_url,
                settings.embed_model,
                settings.embed_dimension,
            )
        else:
            embedder = LocalProjEmbedder()
    if reranker is None:
        if settings.rerank_api_key:
            reranker = APIReranker(
                settings.rerank_api_key.get_secret_value(),
                settings.rerank_base_url,
                settings.rerank_model,
            )
        else:
            reranker = HeuristicCrossReranker()

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        if application.state.storage is None:
            from app.storage.db import SQLiteStorage

            application.state.storage = SQLiteStorage(settings.database_path)
        application.state.storage.initialize()
        if application.state.retriever is None:
            application.state.retriever = HybridRetriever(
                application.state.storage,
                embedder,
                reranker,
            )
        if storage is None:
            from app.ingestion.presets import seed_preset_documents

            seed_preset_documents(application.state.storage, application.state.embedder)
        yield

    application = FastAPI(
        title="Hybrid RAG API",
        version="2.0.0",
        lifespan=lifespan,
        docs_url="/api/swagger",
        swagger_ui_oauth2_redirect_url="/api/swagger/oauth2-redirect",
        redoc_url="/api/redoc",
        openapi_url="/api/openapi.json",
    )
    state = application.state
    state.settings = settings
    state.guard = DemoGuard(settings)
    state.storage = storage
    state.retriever = retriever
    if state.retriever is None and storage is not None:
        state.retriever = HybridRetriever(storage, embedder, reranker)
    state.eval_runner = eval_runner
    state.embedder = getattr(state.retriever, "embedder", embedder)
    state.reranker_model = getattr(state.retriever, "reranker", reranker).model_name
    routers = (routes_health.router, routes_docs.router, routes_chat.router, routes_eval.router)
    for router in routers:
        application.include_router(router, prefix="/api")

    @application.exception_handler(ApiError)
    async def api_error(request: Request, exc: ApiError):
        headers = {}
        if exc.payload.code == "RATE_LIMITED":
            headers["Retry-After"] = str(exc.payload.detail["retry_after_seconds"])
        return JSONResponse(exc.payload.model_dump(), status_code=exc.status, headers=headers)

    @application.exception_handler(ProviderError)
    async def provider_error(request: Request, exc: ProviderError):
        return await api_error(request, ApiError(502, "UPSTREAM_LLM_ERROR", str(exc)))

    @application.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        return await api_error(request, ApiError(400, "INVALID_REQUEST", "Invalid request."))

    @application.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        code = "NOT_FOUND" if exc.status_code == 404 else "INVALID_REQUEST"
        return JSONResponse(
            {"code": code, "message": str(exc.detail), "detail": None},
            status_code=exc.status_code,
            headers=exc.headers,
        )

    @application.middleware("http")
    async def internal_errors(request: Request, call_next):
        try:
            return await call_next(request)
        except Exception:
            return await api_error(
                request,
                ApiError(500, "INTERNAL_ERROR", "Unable to complete the request."),
            )

    @application.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def spa(path: str):
        if path == "api" or path.startswith("api/"):
            raise ApiError(404, "NOT_FOUND", "API route not found.")
        root = settings.web_dist.resolve()
        candidate = (root / path).resolve()
        if candidate.is_relative_to(root):
            if candidate.is_file():
                return FileResponse(candidate)
            index = root / "index.html"
            if index.is_file():
                return FileResponse(index)
        raise ApiError(404, "NOT_FOUND", "Page not found.")

    return application


app = create_app()

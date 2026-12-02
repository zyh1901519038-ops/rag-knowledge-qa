import json
from contextlib import aclosing
from datetime import UTC, datetime
from time import perf_counter
from uuid import uuid4

from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool

from app.llm.client import (
    REFUSAL,
    Generation,
    build_messages,
    offline_answer,
    select_generation,
    stream_completion,
)
from app.retrieval.embedder import ProviderError
from app.schemas import (
    ChatDonePayload,
    ChatMessageRecord,
    ChatRequest,
    ChatResponse,
    ErrorPayload,
)
from app.security.guard import ApiError

router = APIRouter()


async def _answer(request: Request, chat: ChatRequest, generation: Generation):
    state = request.app.state
    start = perf_counter()
    citations, trace = await run_in_threadpool(
        state.retriever.retrieve,
        chat.question,
        chat.retrieval_config,
    )
    yield "trace", trace
    yield "citations", citations

    ttft = 0.0
    answer = []
    if trace.refused:
        generation = Generation()
        blocks = [REFUSAL]
    else:
        blocks = offline_answer(chat.question, citations) if not generation.key else []

    reservation = None
    reserved = 0
    if generation.key:
        messages = build_messages(chat.question, citations)
        if generation.mode == "configured" and state.settings.public_demo_mode:
            # UTF-8 bytes plus message overhead conservatively cover typical prompt tokenizers.
            reserved = sum(len(msg["content"].encode()) + 16 for msg in messages)
            reserved += state.settings.llm_max_tokens
            reservation = state.guard.reserve(reserved)
            if reservation is None:
                generation = Generation(mode="budget_fallback")
                blocks = offline_answer(chat.question, citations)
    if generation.key:
        try:
            stream = stream_completion(generation, messages, state.settings.llm_max_tokens)
            async with aclosing(stream):
                async for delta in stream:
                    if not answer:
                        ttft = (perf_counter() - start) * 1000
                    answer.append(delta)
                    yield "delta", {"delta": delta}
        finally:
            if reservation is not None:
                state.guard.settle(
                    reservation,
                    reserved,
                    generation.usage.total_tokens or reserved,
                )
    else:
        for block in blocks:
            for offset in range(0, len(block), 96):
                delta = block[offset : offset + 96]
                if not answer:
                    ttft = (perf_counter() - start) * 1000
                answer.append(delta)
                yield "delta", {"delta": delta}

    assistant = ChatDonePayload(
        message_id=uuid4().hex,
        session_id=chat.session_id,
        refused=trace.refused,
        refusal_reason=trace.refusal_reason,
        model_used=generation.model,
        llm_mode=generation.mode,
        ttft_ms=ttft,
        total_ms=(perf_counter() - start) * 1000,
        token_usage=generation.usage,
    )
    now = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    await run_in_threadpool(
        state.storage.save_message,
        ChatMessageRecord(
            id=uuid4().hex,
            session_id=chat.session_id,
            role="user",
            content=chat.question,
            created_at=now,
        ),
    )
    await run_in_threadpool(
        state.storage.save_message,
        ChatMessageRecord(
            id=assistant.message_id,
            session_id=chat.session_id,
            role="assistant",
            content="".join(answer),
            citations=citations,
            trace=trace,
            refused=trace.refused,
            model_used=assistant.model_used,
            ttft_ms=ttft,
            total_ms=assistant.total_ms,
            token_usage=assistant.token_usage,
            created_at=now,
        ),
    )
    yield "done", assistant


def _admit(request: Request) -> Generation:
    state = request.app.state
    state.guard.check_rate(request, "chat")
    return select_generation(request, state.settings)


@router.post("/chat", response_model=ChatResponse)
async def chat(request: Request, body: ChatRequest) -> ChatResponse:
    generation = _admit(request)
    answer = []
    async for event, value in _answer(request, body, generation):
        match event:
            case "trace":
                trace = value
            case "citations":
                citations = value
            case "delta":
                answer.append(value["delta"])
            case "done":
                return ChatResponse(
                    **value.model_dump(),
                    answer="".join(answer),
                    trace=trace,
                    citations=citations,
                )
    raise RuntimeError("Missing terminal chat event")


def _sse(event: str, data) -> str:
    if isinstance(data, list):
        data = [item.model_dump(mode="json") for item in data]
    elif hasattr(data, "model_dump"):
        data = data.model_dump(mode="json")
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("/chat/stream")
async def chat_stream(request: Request, body: ChatRequest) -> StreamingResponse:
    generation = _admit(request)

    async def events():
        try:
            async with aclosing(_answer(request, body, generation)) as answers:
                async for event, value in answers:
                    yield _sse(event, value)
        except ProviderError as exc:
            yield _sse("error", ErrorPayload(code="UPSTREAM_LLM_ERROR", message=str(exc)))
        except ApiError as exc:
            yield _sse("error", exc.payload)
        except Exception:
            yield _sse(
                "error",
                ErrorPayload(
                    code="INTERNAL_ERROR",
                    message="Unable to complete the chat request.",
                ),
            )

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={
            "X-Accel-Buffering": "no",
            "Cache-Control": "no-cache",
        },
    )


@router.get("/messages", response_model=list[ChatMessageRecord])
def get_messages(request: Request, session_id: str = "default", limit: int = Query(100, ge=1)):
    return request.app.state.storage.list_messages(session_id, limit)


@router.delete("/messages")
def clear_messages(request: Request, session_id: str = "default"):
    return {"deleted": request.app.state.storage.clear_messages(session_id)}

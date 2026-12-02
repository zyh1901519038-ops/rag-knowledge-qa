from datetime import UTC, datetime
from pathlib import PurePosixPath
from uuid import uuid4

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field, ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException

from app.schemas import (
    ChunkPreviewRequest,
    ChunkPreviewResponse,
    DocumentDetailResponse,
    DocumentRecord,
    UploadDocumentResponse,
)
from app.security.guard import ApiError

router = APIRouter()
SUPPORTED_TYPES = frozenset("pdf md txt log csv json py ts tsx js c h go rs".split())


class ChunkOptions(BaseModel):
    chunk_size: int = Field(default=450, ge=100, le=2000)
    chunk_overlap: int = Field(default=80, ge=0, le=500)


def _ingest(filename, content, doc_id, options, embed_model):
    from app.ingestion.chunker import chunk_document
    from app.ingestion.parser import parse_document

    sections = parse_document(filename, content)
    return chunk_document(
        sections,
        doc_id,
        filename,
        options.chunk_size,
        options.chunk_overlap,
        embed_model,
    )


async def _input(request: Request, *, preview: bool):
    state = request.app.state
    multipart = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if multipart not in (
        {"multipart/form-data", "application/json"} if preview else {"multipart/form-data"}
    ):
        raise ApiError(400, "INVALID_REQUEST", "Unsupported document request format.")
    maximum = state.settings.max_upload_bytes if state.settings.public_demo_mode else None
    # Bound multipart framing and worst-case JSON escaping before parsing.
    body_limit = None
    if maximum is not None:
        body_limit = maximum + 65536 if multipart == "multipart/form-data" else 6 * maximum + 65536
    body = bytearray()
    async for part in request.stream():
        if body_limit is not None and len(body) + len(part) > body_limit:
            raise ApiError(413, "UPLOAD_TOO_LARGE", "Upload exceeds the file size limit.")
        body.extend(part)

    try:
        if multipart == "multipart/form-data":

            async def receive():
                return {"type": "http.request", "body": bytes(body), "more_body": False}

            buffered = Request(request.scope, receive)
            async with buffered.form(max_files=1, max_fields=2, max_part_size=1024) as form:
                file = form.get("file")
                if not isinstance(file, UploadFile) or not file.filename:
                    raise ValueError("A file is required")
                filename = file.filename
                content = await file.read()
                options = ChunkOptions.model_validate(
                    {key: form[key] for key in ("chunk_size", "chunk_overlap") if key in form}
                )
        else:
            payload = ChunkPreviewRequest.model_validate_json(body)
            filename, content, options = payload.filename, payload.content.encode(), payload
    except (ValueError, ValidationError, HTTPException):
        raise ApiError(400, "INVALID_REQUEST", "Invalid document or chunk parameters.") from None

    if maximum is not None and len(content) > maximum:
        raise ApiError(413, "UPLOAD_TOO_LARGE", "Upload exceeds the file size limit.")
    filename = PurePosixPath(filename.replace("\\", "/")).name
    file_type = PurePosixPath(filename).suffix.lower().lstrip(".")
    if (
        file_type not in SUPPORTED_TYPES
        or not content
        or "\x00" in filename
        or len(filename) > 255
        or options.chunk_overlap >= options.chunk_size
    ):
        raise ApiError(400, "INVALID_REQUEST", "Invalid document or chunk parameters.")
    return filename, file_type, content, options


def _chunks(state, filename, content, doc_id, options):
    try:
        chunks = _ingest(filename, content, doc_id, options, state.embedder.model_name)
    except ValueError:
        raise ApiError(400, "INVALID_REQUEST", "Unable to parse this document.") from None
    if not chunks:
        raise ApiError(400, "INVALID_REQUEST", "Document has no extractable text.")
    if state.settings.public_demo_mode and len(chunks) > state.settings.max_chunks_per_doc:
        raise ApiError(413, "UPLOAD_TOO_LARGE", "Document exceeds the chunk count limit.")
    return chunks


@router.get("/docs", response_model=list[DocumentRecord])
@router.get("/documents", response_model=list[DocumentRecord], include_in_schema=False)
def list_documents(request: Request):
    return request.app.state.storage.list_documents()


@router.get("/docs/{doc_id}", response_model=DocumentDetailResponse)
def document_detail(request: Request, doc_id: str):
    storage = request.app.state.storage
    document = storage.get_document(doc_id)
    if document is None:
        raise ApiError(404, "NOT_FOUND", "Document not found.")
    return DocumentDetailResponse(document=document, chunks=storage.get_chunks_by_doc(doc_id))


@router.post("/docs/preview-chunks", response_model=ChunkPreviewResponse)
async def preview_chunks(request: Request):
    state = request.app.state
    state.guard.check_rate(request, "upload")
    filename, file_type, content, options = await _input(request, preview=True)
    chunks = await run_in_threadpool(_chunks, state, filename, content, "preview", options)
    return ChunkPreviewResponse(
        filename=filename,
        file_type=file_type,
        chunk_size=options.chunk_size,
        chunk_overlap=options.chunk_overlap,
        total_chunks=len(chunks),
        chunks=chunks,
    )


def _save_upload(state, filename, file_type, content, options):
    doc_id = uuid4().hex
    with state.guard.document_lock:
        if (
            state.settings.public_demo_mode
            and state.storage.count_custom_documents() >= state.settings.max_custom_docs
        ):
            raise ApiError(429, "QUOTA_EXCEEDED", "Custom document quota reached.")
        if state.storage.get_document_by_name(filename) is not None:
            raise ApiError(400, "INVALID_REQUEST", "A document with this name already exists.")
        chunks = _chunks(state, filename, content, doc_id, options)
        document = DocumentRecord(
            id=doc_id,
            name=filename,
            file_type=file_type,
            size_bytes=len(content),
            chunk_count=len(chunks),
            chunk_size=options.chunk_size,
            chunk_overlap=options.chunk_overlap,
            embed_model=state.embedder.model_name,
            created_at=datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        )
        vectors = state.embedder.embed_texts([chunk.text for chunk in chunks])
        state.storage.save_document_with_chunks(document, chunks, vectors)
    return UploadDocumentResponse(document=document, chunks_preview=chunks[:5])


@router.post("/docs/upload", response_model=UploadDocumentResponse)
async def upload_document(request: Request):
    state = request.app.state
    state.guard.check_rate(request, "upload")
    args = await _input(request, preview=False)
    return await run_in_threadpool(_save_upload, state, *args)


@router.delete("/docs/{doc_id}")
def delete_document(request: Request, doc_id: str):
    state = request.app.state
    with state.guard.document_lock:
        document = state.storage.get_document(doc_id)
        if document and document.is_preset and state.settings.public_demo_mode:
            raise ApiError(403, "PRESET_READONLY", "Preset documents are read-only.")
        if document is None or not state.storage.delete_document(doc_id):
            raise ApiError(404, "NOT_FOUND", "Document not found.")
    return {"deleted": True, "doc_id": doc_id}

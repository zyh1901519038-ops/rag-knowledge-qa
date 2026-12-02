"""Structure-aware chunking with source offsets and a dry-run preview."""

from __future__ import annotations

import re
from bisect import bisect_right
from collections.abc import Iterator, Sequence
from uuid import NAMESPACE_URL, uuid5

from app.ingestion.parser import ParsedSection, get_file_type, parse_document
from app.schemas import ChunkPreviewRequest, ChunkPreviewResponse, ChunkRecord

_BREAK = re.compile(r"\s+")


def _windows(section: ParsedSection, size: int, overlap: int) -> Iterator[tuple[int, int, int]]:
    text = section.text
    if section.protected:
        yield 0, len(text), 0
        return
    start = previous_end = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            # Prefer a paragraph, then a line, then whitespace near the limit.
            search_from = max(start + size * 3 // 4, start + overlap, previous_end)
            boundary = text.rfind("\n\n", search_from, end)
            if boundary >= 0:
                end = boundary + 2
            else:
                boundary = text.rfind("\n", search_from, end)
                if boundary >= 0:
                    end = boundary + 1
                else:
                    for whitespace in _BREAK.finditer(text, search_from, end):
                        boundary = whitespace.end()
                    if boundary > previous_end:
                        end = boundary
        yield start, end, previous_end - start
        if end == len(text):
            break
        previous_end = end
        start = end - overlap


def chunk_document(
    sections: Sequence[ParsedSection],
    doc_id: str,
    doc_name: str,
    chunk_size: int = 450,
    chunk_overlap: int = 80,
    embed_model: str = "local_proj_384",
) -> list[ChunkRecord]:
    """Chunk parsed sections. Offsets are half-open and include the overlap prefix."""
    if chunk_size <= 0 or not 0 <= chunk_overlap < chunk_size:
        raise ValueError("Expected 0 <= chunk_overlap < chunk_size")

    chunks: list[ChunkRecord] = []
    document_namespace = uuid5(NAMESPACE_URL, doc_id)
    for section in sections:
        line_ends: list[int] = []
        if section.line_start is not None:
            offset = 0
            for line in section.text.splitlines(keepends=True):
                offset += len(line)
                line_ends.append(offset)

        for start, end, prefix_length in _windows(section, chunk_size, chunk_overlap):
            line_start = line_end = None
            if section.line_start is not None:
                line_start = section.line_start + bisect_right(line_ends, start)
                line_end = section.line_start + bisect_right(line_ends, end - 1)
            index = len(chunks)
            chunks.append(
                ChunkRecord(
                    id=str(uuid5(document_namespace, str(index))),
                    doc_id=doc_id,
                    doc_name=doc_name,
                    chunk_index=index,
                    heading_path=section.heading_path,
                    page_no=section.page_no,
                    line_start=line_start,
                    line_end=line_end,
                    char_start=section.char_start + start,
                    char_end=section.char_start + end,
                    overlap_prefix_len=prefix_length,
                    text=section.text[start:end],
                    embed_model=embed_model,
                )
            )
    return chunks


def preview_chunks(
    filename: str | ChunkPreviewRequest,
    content: str | bytes | None = None,
    chunk_size: int = 450,
    chunk_overlap: int = 80,
) -> ChunkPreviewResponse:
    """Preview either a JSON request or an uploaded file without writing to storage."""
    if isinstance(filename, ChunkPreviewRequest):
        request = filename
        filename, content = request.filename, request.content
        chunk_size, chunk_overlap = request.chunk_size, request.chunk_overlap
    if content is None:
        raise ValueError("Content is required")
    file_type = get_file_type(filename)
    chunks = chunk_document(
        parse_document(filename, content), "preview", filename, chunk_size, chunk_overlap
    )
    if not chunks:
        raise ValueError("No extractable text")
    return ChunkPreviewResponse(
        filename=filename,
        file_type=file_type,
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        total_chunks=len(chunks),
        chunks=chunks,
    )

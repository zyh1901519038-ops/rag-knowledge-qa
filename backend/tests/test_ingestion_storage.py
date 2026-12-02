"""Coverage for Package A ingestion and SQLite persistence."""

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from sqlite3 import IntegrityError, connect

import numpy as np
import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.ingestion import chunk_document, parse_document, preview_chunks, seed_preset_documents
from app.ingestion.presets import PRESET_DOCUMENTS
from app.schemas import (
    ChatMessageRecord,
    ChunkPreviewRequest,
    CitationItem,
    DocumentRecord,
    EvalCaseResult,
    EvalRunSummary,
    RetrievalConfig,
    RetrievalDebugTrace,
    StrategyMetrics,
    TokenUsage,
)
from app.storage import SQLiteStorage, StorageProtocol

STAMP = "2026-12-02T12:00:00Z"


@pytest.fixture
def storage(tmp_path: Path) -> SQLiteStorage:
    store = SQLiteStorage(tmp_path / "rag.sqlite")
    store.initialize()
    return store


def test_pdf_bytes_preserve_page_numbers():
    writer = PdfWriter()
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    for label in (b"First page", None, b"Third page"):
        page = writer.add_blank_page(width=300, height=200)
        if label is None:
            continue
        page[NameObject("/Resources")] = DictionaryObject(
            {
                NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
            }
        )
        stream = DecodedStreamObject()
        stream.set_data(b"BT /F1 12 Tf 10 20 Td (" + label + b") Tj ET")
        page[NameObject("/Contents")] = stream
    output = BytesIO()
    writer.write(output)

    preview = preview_chunks("manual.PDF", output.getvalue())
    assert preview.file_type == "pdf"
    assert [(chunk.page_no, chunk.text) for chunk in preview.chunks] == [
        (1, "First page"),
        (3, "Third page"),
    ]
    assert preview.chunks[1].char_start == len("First page\n\n\n\n")
    assert all(chunk.line_start is None for chunk in preview.chunks)


def test_markdown_heading_stack_and_oversize_fence():
    fence = "\x60" * 4
    block = f"{fence}py\n### Fake\n" + "x" * 125 + "\n" + fence[:-1] + f"\n{fence}\n"
    content = (
        "# Root\nintro\n## Topic ##\ntext\n### Detail\nbefore\n"
        + block
        + "after\n## Sibling\n# New\n### Deep\n"
    )
    preview = preview_chunks(
        ChunkPreviewRequest(filename="notes.md", content=content, chunk_size=100, chunk_overlap=20)
    )
    assert [chunk.heading_path for chunk in preview.chunks] == [
        "Root",
        "Root > Topic",
        "Root > Topic > Detail",
        "Root > Topic > Detail",
        "Root > Topic > Detail",
        "Root > Sibling",
        "New",
        "New > Deep",
    ]
    assert preview.chunks[3].text == block
    assert preview.chunks[3].overlap_prefix_len == 0
    assert (preview.chunks[3].line_start, preview.chunks[3].line_end) == (7, 11)
    assert all(content[chunk.char_start : chunk.char_end] == chunk.text for chunk in preview.chunks)


@pytest.mark.parametrize(
    ("filename", "first", "second"),
    [
        ("module.py", "def first():", "class Second:"),
        ("module.tsx", "export function first() {", "export const Second = () => {"),
        ("module.c", "static int first(void) {", "int second(void) {"),
        ("module.go", "func first() {", "func (s State) second() {"),
        ("module.rs", "pub(crate) fn first() {", "impl Second {"),
    ],
)
def test_code_boundary_and_exact_line_numbers(filename, first, second):
    content = first + "\r\n    one\r\n" + second + "\r\n    two\r\n\r\n    three\r\n"
    chunks = preview_chunks(filename, content).chunks
    assert [(chunk.line_start, chunk.line_end) for chunk in chunks] == [(1, 2), (3, 5), (6, 6)]
    assert "".join(chunk.text for chunk in chunks) == content


@pytest.mark.parametrize("suffix", ["txt", "log", "csv", "json"])
def test_plain_text_overlap_and_source_locations(suffix):
    content = "abcdef" * 25 + "\n" + "qwerty" * 19
    chunks = preview_chunks(f"sample.{suffix}", content, 100, 20).chunks
    assert chunks[0].line_start == chunks[0].line_end == 1
    assert (chunks[1].line_start, chunks[1].line_end) == (1, 2)
    assert [chunk.chunk_index for chunk in chunks] == list(range(len(chunks)))
    for previous, current in zip(chunks[:-1], chunks[1:], strict=True):
        assert current.char_start == previous.char_end - 20
        assert current.overlap_prefix_len == 20
        assert current.text[:20] == previous.text[-20:]
    reconstructed = "".join(chunk.text[chunk.overlap_prefix_len :] for chunk in chunks)
    assert reconstructed == content
    for chunk in chunks:
        assert chunk.text == content[chunk.char_start : chunk.char_end]


@pytest.mark.parametrize(
    ("filename", "content"),
    [
        ("file.exe", b"x"),
        ("file.pdf", b"invalid PDF"),
        ("file.md", " "),
    ],
)
def test_preview_rejects_invalid_input(filename, content):
    with pytest.raises(ValueError):
        preview_chunks(filename, content)


def _document(doc_id: str, *, preset: bool = False, name: str | None = None):
    document = DocumentRecord(
        id=doc_id,
        name=name or f"{doc_id}.txt",
        file_type="txt",
        size_bytes=20,
        is_preset=preset,
        created_at=STAMP,
    )
    chunks = chunk_document(parse_document(document.name, "contents\n" * 2), doc_id, document.name)
    document.chunk_count = len(chunks)
    return document, chunks


def test_sqlite_vector_crud_and_atomic_insert(storage):
    assert isinstance(storage, StorageProtocol)
    document, chunks = _document("first")
    other, other_chunks = _document("second")
    storage.save_document_with_chunks(document, chunks, np.array([[0.25, -0.5]]))
    storage.save_document_with_chunks(other, other_chunks)
    assert storage.get_document("first") == document
    assert storage.get_document_by_name(other.name) == other
    assert storage.list_chunks([]) == []
    assert storage.list_chunks(["second", "second"]) == other_chunks
    stored_chunks, vectors = storage.load_chunks_with_vectors()
    assert stored_chunks == chunks
    assert vectors.dtype == np.float32
    np.testing.assert_array_equal(vectors, [[0.25, -0.5]])

    storage.update_chunk_vectors([other_chunks[0].id], np.array([[1, 2, 3]]), "test-model")
    updated_chunks, vectors = storage.load_chunks_with_vectors(["second"], "test-model")
    assert updated_chunks[0].embed_model == "test-model"
    np.testing.assert_array_equal(vectors, [[1, 2, 3]])
    assert storage.load_chunks_with_vectors([])[1].shape == (0, 0)
    with pytest.raises(ValueError, match="mixed vector dimensions"):
        storage.load_chunks_with_vectors()

    invalid, _ = _document("invalid")
    conflicting = chunks[0].model_copy(update={"doc_id": invalid.id})
    with pytest.raises(IntegrityError):
        storage.save_document_with_chunks(invalid, [conflicting])
    assert storage.get_document(invalid.id) is None
    assert storage.delete_document("first")
    assert not storage.delete_document("first")
    assert storage.get_chunks_by_doc("first") == []


def test_wal_concurrent_read_write_and_reopen(storage):
    with connect(storage.db_path) as observed:
        assert observed.execute("PRAGMA journal_mode").fetchone() == ("wal",)

    def write(index: int):
        document, chunks = _document(str(index))
        storage.save_document_with_chunks(document, chunks, np.array([[index, -index]]))

    def read():
        chunks, vectors = storage.load_chunks_with_vectors()
        expected = np.array([[int(chunk.doc_id), -int(chunk.doc_id)] for chunk in chunks])
        np.testing.assert_array_equal(vectors, expected.reshape(vectors.shape))

    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = []
        for index in range(30):
            futures.extend((pool.submit(write, index), pool.submit(read)))
        for future in futures:
            future.result()

    reopened = SQLiteStorage(storage.db_path)
    reopened.initialize()
    assert reopened.count_custom_documents() == 30
    assert reopened.load_chunks_with_vectors()[1].shape == (30, 2)


def test_message_roundtrip_and_chronological_session_limit(storage):
    first = ChatMessageRecord(id="1", session_id="s", role="user", content="你好", created_at=STAMP)
    second = ChatMessageRecord(
        id="2",
        session_id="s",
        role="assistant",
        content="答复",
        created_at=STAMP,
        citations=[
            CitationItem(
                citation_index=1,
                chunk_id="c",
                doc_id="d",
                doc_name="a.md",
                chunk_index=0,
                text="证据",
                score=1,
            )
        ],
        trace=RetrievalDebugTrace(query="你好", mode="hybrid_rrf", config=RetrievalConfig()),
        token_usage=TokenUsage(prompt_tokens=4, completion_tokens=2, total_tokens=6),
    )
    storage.save_message(first)
    storage.save_message(second)
    storage.save_message(first.model_copy(update={"id": "3", "session_id": "other"}))
    assert storage.list_messages("s") == [first, second]
    assert storage.list_messages("s", limit=1) == [second]
    assert storage.clear_messages("s") == 2
    assert storage.clear_messages() == 1


def test_eval_results_and_metrics_survive_demo_reset(storage):
    metrics = StrategyMetrics(
        mode="bm25_only",
        total_cases=1,
        recall_at_3=1,
        recall_at_5=1,
        mrr=1,
        refusal_accuracy=1,
        citation_faithfulness=1,
        p50_latency_ms=2,
        p95_latency_ms=2,
    )
    summary = EvalRunSummary(
        run_id="run",
        run_name="baseline",
        created_at=STAMP,
        dataset_size=1,
        modes=["bm25_only"],
        metrics_by_mode=[metrics],
    )
    result = EvalCaseResult(
        case_id="case",
        category="exact_code",
        mode="bm25_only",
        question="GW-5032?",
        should_refuse=False,
        actual_refused=False,
        refusal_correct=True,
        recall_at_3=1,
        recall_at_5=1,
        mrr=1,
        citation_faithfulness=1,
        latency_ms=2,
        top_chunk_ids=["c"],
        top_doc_names=["notes.md"],
        matched_keywords=["GW-5032"],
    )
    storage.save_eval_run(summary, [result])
    storage.save_document_with_chunks(*_document("custom"))
    storage.save_document_with_chunks(*_document("preset", preset=True))
    storage.save_message(
        ChatMessageRecord(
            id="m",
            session_id="s",
            role="user",
            content="hi",
            created_at=STAMP,
        )
    )
    assert storage.reset_non_preset() == {
        "deleted_custom_docs": 1,
        "cleared_messages": 1,
        "preset_docs": 1,
    }
    assert storage.get_chunks_by_doc("custom") == []
    assert len(storage.get_chunks_by_doc("preset")) == 1
    assert storage.list_eval_runs() == [summary]
    assert storage.get_eval_run("missing") is None
    detail = storage.get_eval_run("run")
    assert detail is not None
    assert detail.summary == summary
    assert detail.case_results == [result]


def test_preset_seeding_is_idempotent_with_concurrent_startup(storage):
    class Embedder:
        model_name = "stub"

        def embed_texts(self, texts):
            return np.ones((len(texts), 3), dtype=np.float32)

    embedder = Embedder()
    # A custom upload using a bundled filename must not suppress the preset.
    storage.save_document_with_chunks(*_document("custom", name=next(iter(PRESET_DOCUMENTS))))
    with ThreadPoolExecutor(max_workers=3) as pool:
        counts = list(pool.map(lambda _: seed_preset_documents(storage, embedder), range(3)))
    assert sum(counts) == 3
    assert seed_preset_documents(storage, embedder) == 0
    documents = [doc for doc in storage.list_documents() if doc.is_preset]
    assert {doc.name for doc in documents} == set(PRESET_DOCUMENTS)
    assert all(doc.chunk_count > 3 for doc in documents)
    chunks, vectors = storage.load_chunks_with_vectors(embed_model=embedder.model_name)
    assert vectors.shape == (sum(doc.chunk_count for doc in documents), 3)
    assert any("ERR_RK3568_I2C_NACK_0x12" in chunk.text for chunk in chunks)
    assert storage.delete_custom_documents() == 1
    assert storage.count_custom_documents() == 0

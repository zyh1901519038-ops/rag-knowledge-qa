import json
from datetime import UTC, datetime

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.api import routes_docs
from app.config import Settings
from app.main import create_app
from app.retrieval.embedder import LocalProjEmbedder
from app.retrieval.pipeline import HybridRetriever
from app.retrieval.tokenizer import tokenize
from app.schemas import (
    ChunkRecord,
    DocumentRecord,
    EvalRunDetail,
    EvalRunSummary,
    RetrievalConfig,
)

CODE = "ERR_RK3568_I2C_NACK_0x12"
STAMP = datetime.now(UTC).isoformat()


def chunk(chunk_id, text, doc_id="preset", heading=""):
    return ChunkRecord(
        id=chunk_id,
        doc_id=doc_id,
        doc_name=f"{doc_id}.md",
        chunk_index=0,
        text=text,
        heading_path=heading,
    )


class MemoryStorage:
    def __init__(self):
        self.chunks = [
            chunk("driver", f"{CODE} indicates a device did not acknowledge the I2C transfer."),
            chunk("power", "Check I2C pull-up resistors and verify the power rail."),
            chunk("gateway", "GW-5032 identifies an open circuit breaker."),
        ]
        self.documents = {
            "preset": DocumentRecord(
                id="preset",
                name="preset.md",
                file_type="md",
                size_bytes=300,
                chunk_count=3,
                is_preset=True,
                created_at=STAMP,
            )
        }
        self.vectors = {}
        self.messages = []
        self.runs = {}

    def initialize(self):
        pass

    def list_chunks(self, doc_ids=None):
        return [row for row in self.chunks if doc_ids is None or row.doc_id in doc_ids]

    def load_chunks_with_vectors(self, doc_ids=None, embed_model=None):
        rows = [
            row
            for row in self.list_chunks(doc_ids)
            if row.id in self.vectors and row.embed_model == embed_model
        ]
        return rows, np.array([self.vectors[row.id] for row in rows])

    def save_document_with_chunks(self, document, chunks, embeddings=None):
        self.documents[document.id] = document
        self.chunks.extend(chunks)
        if embeddings is not None:
            self.vectors.update(zip((row.id for row in chunks), embeddings, strict=True))

    def list_documents(self):
        return list(self.documents.values())

    def get_document(self, doc_id):
        return self.documents.get(doc_id)

    def get_document_by_name(self, name):
        return next((doc for doc in self.documents.values() if doc.name == name), None)

    def count_custom_documents(self):
        return sum(not row.is_preset for row in self.documents.values())

    def get_chunks_by_doc(self, doc_id):
        return self.list_chunks([doc_id])

    def delete_document(self, doc_id):
        self.chunks = [row for row in self.chunks if row.doc_id != doc_id]
        return self.documents.pop(doc_id, None) is not None

    def delete_custom_documents(self):
        return sum(
            self.delete_document(row.id) for row in self.list_documents() if not row.is_preset
        )

    def save_message(self, message):
        self.messages.append(message)

    def list_messages(self, session_id, limit):
        return [row for row in self.messages if row.session_id == session_id][-limit:]

    def clear_messages(self, session_id=None):
        before = len(self.messages)
        self.messages = [
            row for row in self.messages if session_id is not None and row.session_id != session_id
        ]
        return before - len(self.messages)

    def save_eval_run(self, summary, case_results):
        self.runs[summary.run_id] = EvalRunDetail(summary=summary, case_results=case_results)

    def list_eval_runs(self, limit):
        return [row.summary for row in list(self.runs.values())[::-1][:limit]]

    def get_eval_run(self, run_id):
        return self.runs.get(run_id)


@pytest.fixture
def storage():
    return MemoryStorage()


def test_technical_tokens_and_bm25(storage):
    tokens = tokenize(f"请问 {CODE} GW-5032 0xFDD60000 copyToUser 如何排查")
    assert {CODE, "GW-5032", "0xFDD60000", "NACK", "排查", "查", "User"} <= set(tokens)
    assert "如何" not in tokens
    retriever = HybridRetriever(storage)
    citations, trace = retriever.retrieve(
        f"How to diagnose {CODE}?",
        RetrievalConfig(
            mode="bm25_only",
        ),
    )
    assert citations[0].chunk_id == trace.bm25_top_k[0].chunk_id == "driver"
    assert CODE in trace.bm25_top_k[0].matched_terms
    assert trace.vector_top_k == []


def test_local_projection_is_deterministic_and_normalized():
    texts = ["GW-5032 gateway breaker", "ERR_RK3568 I2C controller", "网关熔断"]
    left = LocalProjEmbedder().embed_texts(texts)
    right = LocalProjEmbedder().embed_texts(texts)
    assert left.shape == (3, 384)
    assert left.dtype == np.float32
    np.testing.assert_array_equal(left, right)
    np.testing.assert_allclose(np.linalg.norm(left, axis=1), 1, atol=1e-6)
    assert not LocalProjEmbedder().embed_query("").any()


def test_rerank_improves_rrf_rank_and_preserves_stage_scores(storage):
    class FixedEmbedder:
        model_name = "fixture"
        dimension = 2

        def embed_query(self, query):
            return np.array([1, 0], dtype=np.float32)

        def embed_texts(self, texts):
            return np.array([[0.5, np.sqrt(0.75)], [1, 0]], dtype=np.float32)

    storage.chunks = [
        chunk("exact", "reset watchdog", heading="Reset watchdog"),
        chunk("noise", "The watchdog interval is configurable. Reset latency varies."),
    ]
    retriever = HybridRetriever(storage, FixedEmbedder())
    options = dict(top_k=1, vector_weight=0.95, bm25_weight=0.05)
    fused, _ = retriever.retrieve("reset watchdog", RetrievalConfig(mode="hybrid_rrf", **options))
    final, trace = retriever.retrieve("reset watchdog", RetrievalConfig(**options))
    assert fused[0].chunk_id == "noise"
    assert final[0].chunk_id == "exact"
    result = trace.reranked_final[0]
    assert result.rank_delta == 1 and result.rrf_rank == 2 and result.rank == 1
    assert result.bm25_score and result.vector_score and result.rrf_score and result.rerank_score
    assert len(result.score_breakdown) == 5
    assert result.score == pytest.approx(sum(result.score_breakdown.values()))
    assert trace.stage_timings_ms.total_retrieval_ms >= trace.stage_timings_ms.rerank_ms


@pytest.mark.parametrize("mode", ["hybrid_rerank", "hybrid_rrf", "bm25_only", "vector_only"])
def test_refuses_missing_code_and_empty_document_filter(storage, mode):
    retriever = HybridRetriever(storage)
    for query, filters in [("ERR_RK3568_I2C_NACK_0x99", None), (CODE, [])]:
        citations, trace = retriever.retrieve(query, RetrievalConfig(mode=mode, doc_ids=filters))
        assert not citations
        assert trace.refused
        assert trace.refusal_reason == "top1_score_below_threshold"


def test_refusal_threshold_and_supporting_citations(storage):
    retriever = HybridRetriever(storage)
    question = f"{CODE} and pull-up resistors"
    citations, trace = retriever.retrieve(question)
    assert not trace.refused
    assert [row.chunk_id for row in citations[:2]] == ["driver", "power"]
    citations, trace = retriever.retrieve(question, RetrievalConfig(min_rerank_score=1))
    assert not citations and trace.refused
    assert trace.reranked_final


def stream_events(response):
    assert response.status_code == 200
    assert response.headers["X-Accel-Buffering"] == "no"
    assert response.headers["Content-Type"].startswith("text/event-stream")
    return [
        (event[7:], json.loads(data[6:]))
        for frame in response.text.strip().split("\n\n")
        for event, data in [frame.splitlines()]
    ]


def test_offline_stream_history_and_refusal(storage):
    with TestClient(create_app(storage=storage)) as client:
        response = client.post("/api/chat/stream", json={"question": f"How to diagnose {CODE}?"})
        events = stream_events(response)
        assert [event for event, _ in events[:2]] == ["trace", "citations"]
        assert all(event == "delta" for event, _ in events[2:-1])
        assert events[-1][0] == "done"
        assert events[-1][1]["llm_mode"] == "offline"
        assert events[1][1][0]["citation_index"] == 1
        answer = "".join(block["delta"] for _, block in events[2:-1])
        assert "[1]" in answer and CODE in answer
        history = client.get("/api/messages").json()
        assert [row["role"] for row in history] == ["user", "assistant"]
        assert history[-1]["content"] == answer
        assert client.delete("/api/messages").json() == {"deleted": 2}
        response = client.post("/api/chat", json={"question": "What is the recipe for cheesecake?"})
        assert response.status_code == 200
        assert response.json()["refused"]
        assert response.json()["citations"] == []


@pytest.mark.parametrize("failed", [False, True])
def test_byok_is_request_scoped_and_provider_errors_are_sanitized(storage, monkeypatch, failed):
    key = "temporary-provider-key"
    calls = []

    def upstream(request):
        calls.append(request)
        if failed:
            return httpx.Response(401, text=key)
        return httpx.Response(
            200,
            text=(
                'data: {"choices":[{"delta":{"content":"Check the device [1]. temporary-"}}]}\n\n'
                'data: {"choices":[{"delta":{"content":"provider-key"}}]}\n\n'
                'data: {"choices":[],"usage":{"total_tokens":7}}\n\n'
                "data: [DONE]\n\n"
            ),
        )

    async_client = httpx.AsyncClient
    monkeypatch.setattr(
        "app.llm.client.httpx.AsyncClient",
        lambda **kwargs: async_client(
            transport=httpx.MockTransport(upstream),
            **kwargs,
        ),
    )
    with TestClient(create_app(storage=storage)) as client:
        result = client.post(
            "/api/chat/stream",
            json={"question": CODE},
            headers={
                "X-LLM-API-Key": key,
                "X-LLM-Base-URL": "https://api.openai.com/v1",
                "X-LLM-Model": "fixture-model",
            },
        )
        events = stream_events(result)
        assert events[-1][0] == ("error" if failed else "done")
        assert key not in result.text
        assert calls[0].headers["Authorization"] == f"Bearer {key}"
        assert calls[0].url.path == "/v1/chat/completions"
        if failed:
            assert events[-1][1]["code"] == "UPSTREAM_LLM_ERROR"
            assert storage.messages == []
        else:
            assert events[-1][1]["llm_mode"] == "byok"
            assert events[-1][1]["token_usage"]["total_tokens"] == 7
            assert all(key not in row.model_dump_json() for row in storage.messages)
        assert client.post("/api/chat", json={"question": CODE}).json()["llm_mode"] == "offline"
        assert len(calls) == 1


def test_public_demo_limits_and_preserves_preset(storage):
    settings = Settings(
        public_demo_mode=True,
        chat_rate_limit=1,
        upload_rate_limit=1,
        trust_proxy_headers=True,
        daily_token_budget=0,
        llm_api_key="server-key",
    )
    with TestClient(create_app(storage=storage, settings=settings)) as client:
        first = client.post("/api/chat", json={"question": CODE})
        assert first.json()["llm_mode"] == "budget_fallback"
        rejected = client.post("/api/chat", json={"question": CODE})
        assert rejected.status_code == 429 and rejected.json()["code"] == "RATE_LIMITED"
        assert int(rejected.headers["Retry-After"]) > 0
        second_ip = {"X-Forwarded-For": "203.0.113.5"}
        assert client.post("/api/chat", json={"question": CODE}, headers=second_ip).is_success
        assert client.post("/api/docs/upload").status_code == 400
        assert client.post("/api/docs/upload").status_code == 429
        assert client.get("/api/demo/status").json()["budget_exhausted"]
        assert client.get("/api/health").json()["chunk_count"] == 3
        forbidden = client.delete("/api/docs/preset")
        assert forbidden.status_code == 403 and forbidden.json()["code"] == "PRESET_READONLY"
        assert client.post("/api/demo/reset").json() == {
            "deleted_custom_docs": 0,
            "cleared_messages": 4,
            "preset_docs": 1,
        }
        assert client.get("/api/docs/preset").is_success


def test_public_byok_rejects_private_upstream(storage):
    with TestClient(create_app(storage, settings=Settings(public_demo_mode=True))) as client:
        response = client.post(
            "/api/chat",
            json={"question": CODE},
            headers={
                "X-LLM-API-Key": "user-key",
                "X-LLM-Base-URL": "https://127.0.0.1",
            },
        )
        assert response.status_code == 400
        assert response.json()["code"] == "INVALID_REQUEST"


def test_document_preview_upload_quota_and_delete(storage, monkeypatch):
    monkeypatch.setattr(
        routes_docs,
        "_ingest",
        lambda name, data, doc_id, *_: [
            chunk(f"{doc_id}-0", data.decode(), doc_id),
        ],
    )
    settings = Settings(public_demo_mode=True, max_upload_bytes=25, max_custom_docs=1)
    with TestClient(create_app(storage, settings=settings)) as client:
        preview = client.post(
            "/api/docs/preview-chunks",
            json={
                "filename": "example.md",
                "content": "# How to reset",
            },
        )
        assert preview.status_code == 200 and preview.json()["total_chunks"] == 1
        multipart = {"file": ("example.md", b"reset the watchdog")}
        assert client.post("/api/docs/preview-chunks", files=multipart).is_success
        assert len(client.get("/api/docs").json()) == 1
        uploaded = client.post("/api/docs/upload", files=multipart)
        assert uploaded.is_success
        doc_id = uploaded.json()["document"]["id"]
        assert client.get(f"/api/docs/{doc_id}").json()["chunks"][0]["text"] == "reset the watchdog"
        oversized = client.post("/api/docs/upload", files={"file": ("big.txt", b"x" * 26)})
        assert oversized.status_code == 413
        quota = client.post("/api/docs/upload", files={"file": ("another.txt", b"hello")})
        assert quota.status_code == 429 and quota.json()["code"] == "QUOTA_EXCEEDED"
        assert client.delete(f"/api/docs/{doc_id}").json()["deleted"]
        assert client.get(f"/api/docs/{doc_id}").json()["code"] == "NOT_FOUND"


def test_eval_run_and_spa(storage, tmp_path):
    class Runner:
        def run(self, request):
            return EvalRunDetail(
                summary=EvalRunSummary(
                    run_id="fixture",
                    run_name="fixture",
                    created_at=STAMP,
                    dataset_size=0,
                    modes=request.modes,
                )
            )

    (tmp_path / "index.html").write_text("<html>RAG workbench</html>", encoding="utf8")
    (tmp_path / "app.js").write_text("const fixture = true", encoding="utf8")
    settings = Settings(web_dist=tmp_path, public_demo_mode=True, eval_rate_limit=1)
    with TestClient(create_app(storage, eval_runner=Runner(), settings=settings)) as client:
        result = client.post("/api/eval/run", json={"modes": ["bm25_only"]})
        assert result.status_code == 200
        assert result.json()["summary"]["modes"] == ["bm25_only"]
        assert client.get("/api/eval/runs").json()[0]["run_id"] == "fixture"
        assert client.get("/api/eval/runs/fixture").json() == result.json()
        assert client.post("/api/eval/run", json={}).status_code == 429
        assert "RAG workbench" in client.get("/knowledge").text
        assert "const fixture" in client.get("/app.js").text
        assert client.get("/api/missing").json()["code"] == "NOT_FOUND"

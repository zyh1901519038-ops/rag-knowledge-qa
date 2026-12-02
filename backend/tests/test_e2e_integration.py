import json
import sqlite3
from contextlib import closing

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.ingestion.presets import PRESET_DOCUMENTS
from app.main import create_app
from app.schemas import EvalRunRequest

ERROR_CODE = "ERR_RK3568_I2C_NACK_0x12"


@pytest.fixture
def settings(tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html>Hybrid RAG workbench</html>", encoding="utf-8")
    (dist / "app.js").write_text("const app = true;", encoding="utf-8")
    return Settings(
        _env_file=None,
        database_path=tmp_path / "rag.db",
        web_dist=dist,
        public_demo_mode=True,
        chat_rate_limit=2,
        eval_rate_limit=1,
        trust_proxy_headers=False,
        embed_api_key=None,
        rerank_api_key=None,
        llm_api_key=None,
        llm_offline=False,
    )


def test_startup_seeds_wal_database_and_serves_spa(settings):
    settings.public_demo_mode = False
    for _ in range(2):
        with TestClient(create_app(settings=settings)) as client:
            health = client.get("/api/health").json()
            assert health["document_count"] == 3
            documents = client.get("/api/docs").json()
            assert {doc["name"] for doc in documents} == PRESET_DOCUMENTS.keys()
            assert all(doc["is_preset"] and doc["chunk_count"] for doc in documents)
            assert client.get("/api/documents").json() == documents
            for path in ("/", "/knowledge", "/eval/saved.run"):
                response = client.get(path)
                assert response.status_code == 200
                assert "Hybrid RAG workbench" in response.text
            assert client.get("/app.js").text == "const app = true;"
            assert client.get("/api/unknown").status_code == 404
    with closing(sqlite3.connect(settings.database_path)) as connection:
        assert connection.execute("PRAGMA journal_mode").fetchone() == ("wal",)


def test_chat_sse_cites_exact_code_and_refuses_out_of_domain(settings):
    with TestClient(create_app(settings=settings)) as client:
        response = client.post("/api/chat/stream", json={"question": ERROR_CODE})
        assert response.is_success
        assert response.headers["content-type"].startswith("text/event-stream")
        events = [
            (event.removeprefix("event: "), json.loads(data.removeprefix("data: ")))
            for frame in response.text.strip().split("\n\n")
            for event, data in [frame.splitlines()]
        ]
        assert [name for name, _ in events[:2]] == ["trace", "citations"]
        assert ERROR_CODE in events[1][1][0]["text"]
        assert len(events) >= 4 and all(name == "delta" for name, _ in events[2:-1])
        assert events[-1][0] == "done" and not events[-1][1]["refused"]

        response = client.post("/api/chat", json={"question": "What is a cheesecake recipe?"})
        assert response.is_success
        assert response.json()["refused"] and response.json()["citations"] == []


def test_real_eval_matrix_persists_and_exports_reports(settings):
    with TestClient(create_app(settings=settings)) as client:
        response = client.post("/api/eval/run", json={})
        assert response.is_success, response.text
        detail = response.json()
        summary = detail["summary"]
        assert summary["status"] == "completed" and summary["dataset_size"] == 24
        metrics = summary["metrics_by_mode"]
        assert [row["mode"] for row in metrics] == EvalRunRequest().modes
        assert all(row["total_cases"] == 24 and row["recall_at_5"] > 0 for row in metrics)
        assert len(detail["case_results"]) == 96
        assert not any(
            row["answer_preview"].startswith("[error]") for row in detail["case_results"]
        )
        assert client.get("/api/eval/runs").json() == [summary]
        assert client.post("/api/eval/run", json={}).status_code == 429

    with TestClient(create_app(settings=settings)) as client:
        path = f'/api/eval/runs/{summary["run_id"]}'
        assert client.get(path).json() == detail
        for format, media_type in (("md", "text/markdown"), ("html", "text/html")):
            response = client.get(f"{path}/report", params={"format": format})
            assert response.is_success
            assert response.headers["content-type"].startswith(media_type)
            assert f"eval-report.{format}" in response.headers["content-disposition"]
            assert "hybrid_rerank" in response.text


def test_public_demo_limits_and_keeps_byok_out_of_sqlite(settings, monkeypatch):
    key = "fixture-request-only-token"
    upstream_calls = []

    def upstream(request):
        upstream_calls.append(request.headers["authorization"])
        return httpx.Response(
            200,
            text=(
                'data: {"choices":[{"delta":{"content":"Inspect the I2C bus [1]."}}]}\n\n'
                "data: [DONE]\n\n"
            ),
        )

    async_client = httpx.AsyncClient
    monkeypatch.setattr(
        "app.llm.client.httpx.AsyncClient",
        lambda **kwargs: async_client(transport=httpx.MockTransport(upstream), **kwargs),
    )

    with TestClient(create_app(settings=settings)) as client:
        preset = client.get("/api/docs").json()[0]
        denied = client.delete(f'/api/docs/{preset["id"]}')
        assert denied.status_code == 403 and denied.json()["code"] == "PRESET_READONLY"
        query = {"question": ERROR_CODE}
        reply = client.post(
            "/api/chat",
            json=query,
            headers={"X-LLM-API-Key": key, "X-LLM-Base-URL": "https://api.openai.com/v1"},
        )
        assert reply.is_success and reply.json()["llm_mode"] == "byok"
        assert upstream_calls == [f"Bearer {key}"]
        assert key not in reply.text
        offline = client.post("/api/chat", json=query)
        assert offline.is_success and offline.json()["llm_mode"] == "offline"
        limited = client.post("/api/chat", json=query)
        assert limited.status_code == 429 and limited.json()["code"] == "RATE_LIMITED"
        assert int(limited.headers["retry-after"]) > 0
        with closing(sqlite3.connect(settings.database_path)) as connection:
            assert all(key not in line for line in connection.iterdump())
        for path in settings.database_path.parent.glob("rag.db*"):
            assert key.encode() not in path.read_bytes()

"""End-to-end API tests against a real PostgreSQL + pgvector instance.

Run with ``TEST_DATABASE_URL=postgresql+asyncpg://... pytest -m integration``.
The tests are skipped automatically when no test database is configured.
"""

from __future__ import annotations

import json
import os
import time
from typing import Any
from uuid import uuid4

import pytest

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not TEST_DATABASE_URL, reason="TEST_DATABASE_URL is not configured"),
]


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


def create_kb(client) -> dict[str, Any]:
    response = client.post(
        "/api/kbs",
        json={"name": f"集成测试-{uuid4().hex[:10]}", "description": "pytest 知识库"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def upload_document(client, kb_id: str, filename: str, content: bytes, mime: str):
    return client.post(
        f"/api/kbs/{kb_id}/documents",
        files={"file": (filename, content, mime)},
    )


def wait_for_document(
    client, kb_id: str, document_id: str, timeout: float = 20.0
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    last: dict[str, Any] | None = None
    while time.monotonic() < deadline:
        response = client.get(f"/api/kbs/{kb_id}/documents")
        assert response.status_code == 200, response.text
        document = next((item for item in response.json() if item["id"] == document_id), None)
        if document is not None:
            last = document
            if document["status"] in {"ready", "failed"}:
                return document
        time.sleep(0.08)
    raise AssertionError(f"document did not finish in time; last state={last}")


def parse_sse(raw: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for block in raw.replace("\r\n", "\n").split("\n\n"):
        if not block.strip():
            continue
        event_name = "message"
        data_lines: list[str] = []
        for line in block.split("\n"):
            if line.startswith("event:"):
                event_name = line[len("event:") :].strip()
            elif line.startswith("data:"):
                data_lines.append(line[len("data:") :].lstrip(" "))
        if data_lines:
            events.append({"event": event_name, "data": json.loads("\n".join(data_lines))})
    return events


def send_message(client, conversation_id: str, content: str) -> list[dict[str, Any]]:
    with client.stream(
        "POST",
        f"/api/conversations/{conversation_id}/messages",
        json={"content": content},
    ) as response:
        assert response.status_code == 200, response.read()
        assert response.headers["content-type"].startswith("text/event-stream")
        assert response.headers.get("x-accel-buffering") == "no"
        raw = "".join(response.iter_text())
    events = parse_sse(raw)
    assert events, f"empty SSE stream: {raw!r}"
    return events


HANDBOOK = """---
title: 员工手册
---

# 假期政策

员工每年享有 10 天带薪年假。年假需要提前三天在 OA 系统提交申请，经直属主管批准后生效。
未使用的年假可以结转至下一年度，但最多结转 5 天。

# 考勤制度

工作时间为每周一至周五 9:00 至 18:00。迟到超过 30 分钟按旷工半天处理。
忘记打卡的员工需要在当天内向人事部门提交补卡申请。
"""


def test_health_status_and_full_cited_rag_flow(client) -> None:
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok", "database": "ok", "pgvector": True}

    status = client.get("/api/status")
    assert status.status_code == 200
    status_body = status.json()
    assert status_body["embedding_dim"] == 64
    assert status_body["retrieval_strategy"] == "pgvector-cosine-single-route"
    assert status_body["demo_mode"] is True
    assert status_body["max_message_chars"] > 0

    kb = create_kb(client)
    kb_id = kb["id"]

    upload = upload_document(
        client, kb_id, "employee_handbook.md", HANDBOOK.encode("utf-8"), "text/markdown"
    )
    assert upload.status_code == 202, upload.text
    document = upload.json()
    assert document["status"] == "queued"
    ready = wait_for_document(client, kb_id, document["id"])
    assert ready["status"] == "ready", ready
    assert ready["title"] == "员工手册"
    assert ready["chunk_count"] >= 2

    kb_after_ingest = client.get(f"/api/kbs/{kb_id}").json()
    assert kb_after_ingest["ready_document_count"] == 1
    assert kb_after_ingest["chunk_count"] == ready["chunk_count"]

    search = client.post(
        f"/api/kbs/{kb_id}/search",
        json={"query": "年假有多少天？", "top_k": 3},
    )
    assert search.status_code == 200, search.text
    hits = search.json()["hits"]
    assert hits
    assert "年假" in hits[0]["content"]
    assert hits[0]["document_title"] == "员工手册"
    assert hits[0]["locator"] == "假期政策"
    assert 0 < hits[0]["score"] <= 1

    conversation_response = client.post(f"/api/kbs/{kb_id}/conversations", json={})
    assert conversation_response.status_code == 201, conversation_response.text
    conversation = conversation_response.json()
    assert conversation["title"] == "新对话"
    conversation_id = conversation["id"]

    question = "员工每年有几天带薪年假？"
    events = send_message(client, conversation_id, question)
    event_names = [event["event"] for event in events]
    assert event_names[0] == "run.started"
    assert event_names[-1] == "run.completed"
    assert "agent.step" in event_names
    assert "tool.started" in event_names
    assert "tool.completed" in event_names
    assert "message.delta" in event_names
    assert "citations" in event_names

    started = events[0]["data"]
    assert started["conversation_id"] == conversation_id
    assert started["assistant_message_id"]
    tool_completed = next(event for event in events if event["event"] == "tool.completed")
    assert tool_completed["data"]["result_count"] >= 1
    assert tool_completed["data"]["trace"]["query"] == question
    deltas = "".join(
        event["data"]["delta"] for event in events if event["event"] == "message.delta"
    )
    assert "年假" in deltas
    assert "[1]" in deltas

    citations_event = next(event for event in events if event["event"] == "citations")
    citations = citations_event["data"]["citations"]
    assert citations
    assert citations[0]["citation_no"] == 1
    assert citations[0]["document_id"] == document["id"]
    assert citations[0]["document_title"] == "员工手册"
    assert citations[0]["locator"] == "假期政策"
    assert "年假" in citations[0]["quote"]

    completed = events[-1]["data"]
    assert completed["status"] == "completed"
    assert completed["message_id"] == started["assistant_message_id"]
    assert completed["citation_count"] == len(citations)

    conversation_after = client.get(f"/api/kbs/{kb_id}/conversations").json()[0]
    assert conversation_after["title"] == question[:30]
    assert conversation_after["message_count"] == 2

    persisted = client.get(f"/api/conversations/{conversation_id}/messages")
    assert persisted.status_code == 200
    messages = persisted.json()
    assert [message["role"] for message in messages] == ["user", "assistant"]
    assert messages[0]["content"] == question
    assert messages[1]["status"] == "completed"
    assert messages[1]["content"] == deltas.strip()
    assert messages[1]["citations"] == citations
    assert messages[1]["trace"][0]["result_count"] >= 1
    assert messages[1]["usage"]["total_tokens"] > 0

    # A second turn reuses conversation history, starts a fresh citation registry,
    # and persists the new answer alongside the first one.
    follow_up = send_message(client, conversation_id, "迟到超过多久会按旷工处理？")
    follow_names = [event["event"] for event in follow_up]
    assert follow_names[0] == "run.started"
    assert follow_names[-1] == "run.completed"
    follow_deltas = "".join(
        event["data"]["delta"] for event in follow_up if event["event"] == "message.delta"
    )
    assert "旷工" in follow_deltas
    assert "[1]" in follow_deltas
    follow_citations = next(event for event in follow_up if event["event"] == "citations")["data"][
        "citations"
    ]
    assert follow_citations[0]["locator"] == "考勤制度"
    assert follow_citations[0]["citation_no"] == 1

    all_messages = client.get(f"/api/conversations/{conversation_id}/messages").json()
    assert [message["role"] for message in all_messages] == [
        "user",
        "assistant",
        "user",
        "assistant",
    ]
    assert all_messages[-1]["status"] == "completed"

    # Deleting the document must remove its vectors from retrieval immediately.
    deleted = client.delete(f"/api/documents/{document['id']}")
    assert deleted.status_code == 204
    assert client.get(f"/api/kbs/{kb_id}/documents").json() == []
    after_delete = client.post(
        f"/api/kbs/{kb_id}/search", json={"query": "年假有多少天？", "top_k": 3}
    )
    assert after_delete.status_code == 200
    assert after_delete.json()["hits"] == []
    assert client.get(f"/api/conversations/{conversation_id}/messages").status_code == 200


def test_upload_validation_duplicate_failure_and_reindex(client) -> None:
    kb = create_kb(client)
    kb_id = kb["id"]

    unsupported = upload_document(
        client, kb_id, "malware.exe", b"MZ....", "application/octet-stream"
    )
    assert unsupported.status_code == 415
    assert "不支持" in unsupported.json()["detail"] or "暂不支持" in unsupported.json()["detail"]

    empty = upload_document(client, kb_id, "empty.txt", b"", "text/plain")
    assert empty.status_code == 400

    content = "差旅报销需要在费用发生后 15 天内提交发票。".encode()
    first = upload_document(client, kb_id, "差旅制度.txt", content, "text/plain")
    assert first.status_code == 202, first.text
    duplicate = upload_document(client, kb_id, "差旅制度-副本.txt", content, "text/plain")
    assert duplicate.status_code == 409
    assert "相同内容" in duplicate.json()["detail"]

    ready = wait_for_document(client, kb_id, first.json()["id"])
    assert ready["status"] == "ready"

    # A corrupt PDF is accepted for background processing, then persisted as a
    # readable failure rather than crashing the request or background task.
    broken = upload_document(client, kb_id, "broken.pdf", b"this is not a pdf", "application/pdf")
    assert broken.status_code == 202, broken.text
    failed = wait_for_document(client, kb_id, broken.json()["id"])
    assert failed["status"] == "failed"
    assert failed["chunk_count"] == 0
    assert "PDF" in (failed["error_message"] or "")

    retried = client.post(f"/api/documents/{broken.json()['id']}/reindex")
    assert retried.status_code == 202, retried.text
    failed_again = wait_for_document(client, kb_id, broken.json()["id"])
    assert failed_again["status"] == "failed"

    # Re-indexing a healthy document moves it back to queued and rebuilds vectors.
    reindex = client.post(f"/api/documents/{ready['id']}/reindex")
    assert reindex.status_code == 202
    ready_again = wait_for_document(client, kb_id, ready["id"])
    assert ready_again["status"] == "ready"
    assert ready_again["chunk_count"] == ready["chunk_count"]
    search = client.post(
        f"/api/kbs/{kb_id}/search", json={"query": "差旅报销发票", "top_k": 3}
    ).json()
    assert search["hits"]
    assert search["hits"][0]["document_id"] == ready["id"]

    # Removing the broken document succeeds; the healthy one remains.
    removed = client.delete(f"/api/documents/{broken.json()['id']}")
    assert removed.status_code == 204
    remaining = client.get(f"/api/kbs/{kb_id}/documents").json()
    assert [item["id"] for item in remaining] == [ready["id"]]


def test_kb_conversation_validation_and_last_kb_rule(client) -> None:
    kb = create_kb(client)
    kb_id = kb["id"]

    duplicate_name = client.post("/api/kbs", json={"name": kb["name"], "description": "duplicate"})
    assert duplicate_name.status_code == 409

    renamed = client.patch(
        f"/api/kbs/{kb_id}", json={"name": f"改名-{uuid4().hex[:6]}", "description": "新描述"}
    )
    assert renamed.status_code == 200
    assert renamed.json()["description"] == "新描述"

    conversation = client.post(f"/api/kbs/{kb_id}/conversations", json={}).json()
    conversation_id = conversation["id"]
    assert (
        client.post(
            f"/api/conversations/{conversation_id}/messages", json={"content": "   "}
        ).status_code
        == 422
    )

    renamed_conversation = client.patch(
        f"/api/conversations/{conversation_id}", json={"title": "我的新标题"}
    )
    assert renamed_conversation.status_code == 200
    assert renamed_conversation.json()["title"] == "我的新标题"

    deleted_conversation = client.delete(f"/api/conversations/{conversation_id}")
    assert deleted_conversation.status_code == 204
    assert client.get(f"/api/conversations/{conversation_id}/messages").status_code == 404

    deleted_kb = client.delete(f"/api/kbs/{kb_id}")
    assert deleted_kb.status_code == 204
    assert client.get(f"/api/kbs/{kb_id}").status_code == 404

    # The default knowledge base can never be deleted: the application always
    # needs at least one workspace to remain usable. Remove the knowledge bases
    # left by earlier tests so this check is deterministic.
    remaining = client.get("/api/kbs").json()
    assert remaining
    for item in remaining[1:]:
        assert client.delete(f"/api/kbs/{item['id']}").status_code == 204
    last = client.get("/api/kbs").json()
    assert len(last) == 1
    last_delete = client.delete(f"/api/kbs/{last[0]['id']}")
    assert last_delete.status_code == 409
    assert "至少" in last_delete.json()["detail"]

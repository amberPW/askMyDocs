"""Black-box smoke test for a running AskMyDocs instance.

Usage (against native dev backend):
    python scripts/smoke_test.py
    python scripts/smoke_test.py --base-url http://127.0.0.1:8080

The script creates a temporary knowledge base, uploads the sample handbook,
waits for indexing, asks a question over SSE, verifies the citation chain, and
then removes the temporary knowledge base (unless --keep is passed).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_FILE = ROOT / "sample-docs" / "员工手册-节选.md"


def iter_sse(response: httpx.Response) -> Iterator[tuple[str, Any]]:
    event_name = "message"
    data_lines: list[str] = []
    for line in response.iter_lines():
        if line == "":
            if data_lines:
                raw = "\n".join(data_lines)
                if raw.strip() != "[DONE]":
                    yield event_name, json.loads(raw)
            event_name = "message"
            data_lines = []
            continue
        if line.startswith(":"):
            continue
        if line.startswith("event:"):
            event_name = line[len("event:") :].strip()
        elif line.startswith("data:"):
            value = line[len("data:") :]
            data_lines.append(value[1:] if value.startswith(" ") else value)
    if data_lines:
        yield event_name, json.loads("\n".join(data_lines))


def require(response: httpx.Response, expected: int | tuple[int, ...]) -> httpx.Response:
    expected_codes = (expected,) if isinstance(expected, int) else expected
    if response.status_code not in expected_codes:
        raise RuntimeError(
            f"HTTP {response.status_code} for {response.request.method} "
            f"{response.request.url.path}: {response.text[:400]}"
        )
    return response


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--file", type=Path, default=DEFAULT_FILE)
    parser.add_argument("--question", default="员工每年有几天带薪年假？可以结转吗？")
    parser.add_argument("--keep", action="store_true", help="do not delete the temporary KB")
    args = parser.parse_args()
    base_url = args.base_url.rstrip("/")
    file_path: Path = args.file.resolve()
    if not file_path.is_file():
        print(f"Sample file not found: {file_path}", file=sys.stderr)
        return 2

    kb_id: str | None = None
    with httpx.Client(base_url=base_url, timeout=httpx.Timeout(60.0, connect=10.0)) as client:
        health = require(client.get("/api/health"), 200).json()
        print(f"[1/6] health: {health}")

        kb = require(
            client.post(
                "/api/kbs",
                json={"name": f"smoke-{uuid4().hex[:8]}", "description": "automated smoke test"},
            ),
            201,
        ).json()
        kb_id = kb["id"]
        print(f"[2/6] temporary KB: {kb['name']} ({kb_id})")

        with file_path.open("rb") as handle:
            upload = require(
                client.post(
                    f"/api/kbs/{kb_id}/documents",
                    files={"file": (file_path.name, handle, "application/octet-stream")},
                ),
                (202, 409),
            ).json()
        if "id" not in upload:
            # A 409 here is unexpected on a fresh KB, but keep the message clear.
            raise RuntimeError(f"Upload failed: {upload}")
        doc_id = upload["id"]
        print(f"[3/6] uploaded: {file_path.name} ({doc_id})")

        document: dict[str, Any] | None = None
        for _ in range(240):
            docs = require(client.get(f"/api/kbs/{kb_id}/documents"), 200).json()
            document = next((item for item in docs if item["id"] == doc_id), None)
            if document and document["status"] in {"ready", "failed"}:
                break
            time.sleep(0.25)
        if not document or document["status"] != "ready":
            raise RuntimeError(f"Document was not indexed: {document}")
        print(f"      indexed: {document['chunk_count']} chunks, title={document['title']!r}")

        conversation = require(client.post(f"/api/kbs/{kb_id}/conversations", json={}), 201).json()
        conversation_id = conversation["id"]
        print(f"[4/6] streaming question: {args.question}")

        event_counts: Counter[str] = Counter()
        deltas: list[str] = []
        final_citations: list[dict[str, Any]] = []
        run_completed = False
        run_error: str | None = None
        with client.stream(
            "POST",
            f"/api/conversations/{conversation_id}/messages",
            json={"content": args.question},
        ) as response:
            require(response, 200)
            if not response.headers.get("content-type", "").startswith("text/event-stream"):
                raise RuntimeError("Response is not an SSE stream")
            for event_name, data in iter_sse(response):
                event_counts[event_name] += 1
                if event_name == "message.delta":
                    deltas.append(data["delta"])
                elif event_name == "citations":
                    final_citations = data["citations"]
                elif event_name == "run.completed":
                    run_completed = True
                elif event_name == "run.error":
                    run_error = data.get("message")

        answer = "".join(deltas).strip()
        if run_error:
            raise RuntimeError(f"Agent run failed: {run_error}")
        if not run_completed:
            raise RuntimeError("SSE stream ended without run.completed")
        if not final_citations:
            raise RuntimeError("No citations were produced")
        print(f"[5/6] SSE events: {dict(event_counts)}")
        print(f"      answer: {answer[:260]}{'…' if len(answer) > 260 else ''}")
        for citation in final_citations:
            print(
                f"      [{citation['citation_no']}] {citation['document_title']} · "
                f"{citation['locator']} · score={citation['score']}"
            )

        messages = require(client.get(f"/api/conversations/{conversation_id}/messages"), 200).json()
        assistant = messages[-1]
        if assistant["role"] != "assistant" or assistant["status"] != "completed":
            raise RuntimeError(f"Assistant message was not persisted correctly: {assistant}")
        if assistant["citations"] != final_citations:
            raise RuntimeError("Persisted citations differ from the SSE citations event")
        if not any(f"[{item['citation_no']}]" in answer for item in final_citations):
            raise RuntimeError("Answer does not contain any valid citation marker")
        print("[6/6] persistence + citation markers verified")

    if kb_id and not args.keep:
        with httpx.Client(base_url=base_url, timeout=20.0) as client:
            cleanup = client.delete(f"/api/kbs/{kb_id}")
            print(f"      cleanup: HTTP {cleanup.status_code}")
    print("SMOKE TEST PASSED")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001 - CLI entrypoint
        print(f"SMOKE TEST FAILED: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc

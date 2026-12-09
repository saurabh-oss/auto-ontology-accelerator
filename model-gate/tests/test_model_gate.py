"""Model gate tests against a fake provider; no network, no key."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import Settings, create_app  # noqa: E402


class FakeProvider:
    def __init__(self, refusals: int = 0, retry_after: str | None = None) -> None:
        self.refusals = refusals
        self.retry_after = retry_after
        self.seen: list[httpx.Request] = []

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        self.seen.append(request)
        if self.refusals > 0:
            self.refusals -= 1
            headers = {"retry-after": self.retry_after} if self.retry_after else {}
            return httpx.Response(429, json={"status": 429, "title": "Too Many Requests"}, headers=headers)
        sent = json.loads(request.content) if request.content else {}
        return httpx.Response(200, json={"host": request.url.host, "path": request.url.path,
                                         "max_tokens": sent.get("max_tokens")})


def gate(provider: FakeProvider, **overrides) -> TestClient:
    values = dict(integrate_url="https://integrate.example", retrieval_url="https://ai.example",
                  rpm=0.0, burst=3, max_retry_wait_s=5.0, max_backoff_s=0.05)
    values.update(overrides)
    client = TestClient(create_app(Settings(**values), httpx.MockTransport(provider)))
    client.__enter__()
    return client


CHAT = {"model": "nvidia/m", "messages": [{"role": "user", "content": "hi"}]}


def test_forwards_unchanged_and_routes_by_path():
    provider = FakeProvider()
    client = gate(provider)
    chat = client.post("/v1/chat/completions", json=CHAT, headers={"authorization": "Bearer nvapi-x"})
    rerank = client.post("/v1/retrieval/nvidia/r/reranking", json={"model": "nvidia/r"})
    assert chat.json() == {"host": "integrate.example", "path": "/v1/chat/completions", "max_tokens": None}
    assert rerank.json() == {"host": "ai.example", "path": "/v1/retrieval/nvidia/r/reranking", "max_tokens": None}
    assert provider.seen[0].headers["authorization"] == "Bearer nvapi-x"


def test_rate_limit_is_absorbed_by_retrying():
    provider = FakeProvider(refusals=2, retry_after="0.01")
    client = gate(provider)
    response = client.post("/v1/chat/completions", json=CHAT)
    assert response.status_code == 200
    assert len(provider.seen) == 3
    stats = client.get("/stats").json()["by_model"]["nvidia/m"]
    assert stats["retried_429"] == 2 and stats["failed_429"] == 0


def test_persistent_rate_limit_is_returned_after_the_retry_budget():
    provider = FakeProvider(refusals=1000)
    client = gate(provider, max_retry_wait_s=0.2, max_backoff_s=0.05)
    response = client.post("/v1/chat/completions", json=CHAT)
    assert response.status_code == 429
    assert client.get("/stats").json()["by_model"]["nvidia/m"]["failed_429"] == 1


def test_pacing_spaces_requests_after_the_burst():
    provider = FakeProvider()
    client = gate(provider, rpm=600.0, burst=2)  # 10 per second after 2 back to back
    started = time.monotonic()
    for _ in range(5):
        assert client.post("/v1/chat/completions", json=CHAT).status_code == 200
    elapsed = time.monotonic() - started
    assert 0.25 <= elapsed < 2.0, elapsed  # 3 paced requests at 0.1s each


def test_client_errors_pass_through_without_retry():
    class BadRequest(FakeProvider):
        async def __call__(self, request: httpx.Request) -> httpx.Response:
            self.seen.append(request)
            return httpx.Response(400, json={"message": "unknown field"})

    provider = BadRequest()
    client = gate(provider)
    assert client.post("/v1/chat/completions", json=CHAT).status_code == 400
    assert len(provider.seen) == 1


def test_small_token_budgets_are_raised_to_the_floor_and_never_lowered():
    provider = FakeProvider()
    client = gate(provider, min_max_tokens=2048)
    assert client.post("/v1/chat/completions", json={**CHAT, "max_tokens": 300}).json()["max_tokens"] == 2048
    assert client.post("/v1/chat/completions", json={**CHAT, "max_tokens": 8192}).json()["max_tokens"] == 8192
    # only chat completions are touched
    assert client.post("/v1/embeddings", json={"model": "e", "max_tokens": 5}).json()["max_tokens"] == 5
    assert client.get("/stats").json()["by_model"]["nvidia/m"]["max_tokens_raised"] == 1


def test_token_floor_can_be_disabled():
    client = gate(FakeProvider(), min_max_tokens=0)
    assert client.post("/v1/chat/completions", json={**CHAT, "max_tokens": 300}).json()["max_tokens"] == 300

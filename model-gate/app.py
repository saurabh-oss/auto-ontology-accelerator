"""Auto Ontology Accelerator - model gate.

A pacing proxy between NVIDIA Auto Ontology and its model endpoints.

Why it exists: the free build.nvidia.com tier allows roughly 40 requests per
minute per key and refuses everything above that with HTTP 429, for up to a few
minutes once the quota is exhausted. Upstream fans model calls out in parallel
(PII classification, semantic compilation) and its client library tries up to
three request formats per structured call, so an unpaced stack exhausts the
quota within seconds. Upstream's own retries back off for a few seconds, which
cannot outlast a per-minute window, and failed calls silently degrade the
compiled ontology.

What it does, for every request:
  1. waits for a slot in a shared token bucket (AOA_MODEL_RPM per minute), so
     the stack as a whole stays under the provider's quota
  2. forwards the request unchanged, streaming the response back
  3. if the provider still answers 429, waits (Retry-After, else exponential
     backoff) and retries, up to AOA_MODEL_MAX_RETRY_WAIT_S in total, so the
     caller sees a slower success instead of a failure

It also applies one request fix. The default model reasons before it answers,
and some upstream calls (PII classification) allow only 300 completion tokens,
so the model runs out mid-thought and returns no content at all. Chat requests
asking for fewer than AOA_MODEL_MIN_MAX_TOKENS (default 2048) are raised to that
floor; nothing is ever lowered. Measured: with the floor the classifier answers
in 500-930 tokens and gets the answer right; disabling reasoning instead also
parses, but marked an e-mail column as not personal data.

It holds no credentials: the caller's Authorization header is passed through.
Set AOA_MODEL_RPM=0 to disable pacing (for a paid or self-hosted endpoint); the
gate then only retries 429s and keeps statistics.

Token accounting: the provider's own ``usage`` figures are read from the end of
each reply (a JSON body, or the last event of a stream that carries them) and
added up per model in /stats, and exported as metrics when OpenTelemetry is on
(see telemetry.py). They cannot be attributed to the person or agent whose
question caused them: upstream sends no caller identity with its model calls.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from collections import defaultdict
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any, AsyncIterator

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from opentelemetry.trace import SpanKind, Status, StatusCode
from starlette.background import BackgroundTask

from telemetry import Telemetry

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("aoa.model-gate")

_HOP_BY_HOP = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers",
    "transfer-encoding", "upgrade", "content-length", "host",
}


@dataclass(frozen=True)
class Settings:
    integrate_url: str
    retrieval_url: str
    rpm: float
    burst: int
    max_retry_wait_s: float
    max_backoff_s: float
    min_max_tokens: int = 0

    @classmethod
    def from_env(cls) -> "Settings":
        env = os.environ.get
        return cls(
            integrate_url=(env("AOA_MODEL_UPSTREAM") or "https://integrate.api.nvidia.com").rstrip("/"),
            retrieval_url=(env("AOA_MODEL_UPSTREAM_RETRIEVAL") or "https://ai.api.nvidia.com").rstrip("/"),
            rpm=float(env("AOA_MODEL_RPM") or 35),
            burst=max(1, int(env("AOA_MODEL_BURST") or 3)),
            max_retry_wait_s=float(env("AOA_MODEL_MAX_RETRY_WAIT_S") or 240),
            max_backoff_s=float(env("AOA_MODEL_MAX_BACKOFF_S") or 60),
            min_max_tokens=int(env("AOA_MODEL_MIN_MAX_TOKENS") or 2048),
        )


class TokenBucket:
    """Shared request budget: `rate` per minute, at most `burst` back to back."""

    def __init__(self, rate_per_minute: float, burst: int) -> None:
        self.enabled = rate_per_minute > 0
        self._per_second = rate_per_minute / 60.0
        self._burst = float(burst)
        self._tokens = float(burst)
        self._updated = time.monotonic()
        self._lock = asyncio.Lock()

    async def acquire(self) -> float:
        """Wait for one token. Returns the seconds spent waiting."""
        if not self.enabled:
            return 0.0
        waited = 0.0
        # The lock makes waiters queue in arrival order, so pacing is fair.
        async with self._lock:
            while True:
                now = time.monotonic()
                self._tokens = min(self._burst, self._tokens + (now - self._updated) * self._per_second)
                self._updated = now
                if self._tokens >= 1.0:
                    self._tokens -= 1.0
                    return waited
                delay = (1.0 - self._tokens) / self._per_second
                await asyncio.sleep(delay)
                waited += delay

    def drain(self) -> None:
        """The provider refused us: spend the remaining burst so others slow down too."""
        self._tokens = min(self._tokens, 0.0)
        self._updated = time.monotonic()


class Stats:
    def __init__(self) -> None:
        self.started = time.time()
        self.by_model: dict[str, dict[str, float]] = defaultdict(
            lambda: {"requests": 0, "attempts": 0, "retried_429": 0, "failed_429": 0, "max_tokens_raised": 0,
                     "errors_4xx": 0, "errors_5xx": 0, "queue_wait_s": 0.0, "backoff_wait_s": 0.0,
                     "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "replies_without_usage": 0}
        )

    def snapshot(self) -> dict[str, Any]:
        totals: dict[str, float] = defaultdict(float)
        for row in self.by_model.values():
            for key, value in row.items():
                totals[key] += value
        rounded = {m: {k: round(v, 1) for k, v in row.items()} for m, row in self.by_model.items()}
        return {
            "uptime_s": round(time.time() - self.started),
            "totals": {k: round(v, 1) for k, v in totals.items()},
            "by_model": rounded,
        }


def retry_after_seconds(response: httpx.Response) -> float | None:
    value = response.headers.get("retry-after")
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        return None


def parse_json(body: bytes) -> dict[str, Any] | None:
    try:
        payload = json.loads(body)
    except (ValueError, UnicodeDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


# The `usage` key of an OpenAI-style reply, not one quoted inside a string (\"usage\").
_USAGE_KEY = re.compile(rb'(?<!\\)"usage"\s*:\s*')
USAGE_FIELDS = ("prompt_tokens", "completion_tokens", "total_tokens")
# Bytes kept from the end of a reply to find its usage in: it comes last in a JSON
# body, and in the final event of a stream.
USAGE_TAIL_BYTES = 64 * 1024


def usage_from(tail: bytes) -> dict[str, int] | None:
    """The last usage object in the end of a reply, or None. A stream's earlier
    events may carry ``"usage": null``; the last object with counts wins."""
    decoder = json.JSONDecoder()
    for match in reversed(list(_USAGE_KEY.finditer(tail))):
        try:
            value, _ = decoder.raw_decode(tail[match.end():].decode("utf-8", "replace"))
        except ValueError:
            continue
        if isinstance(value, dict):
            counts = {k: value[k] for k in USAGE_FIELDS
                      if isinstance(value.get(k), int) and not isinstance(value.get(k), bool) and value[k] >= 0}
            if counts:
                return counts
    return None


def raise_token_floor(payload: dict[str, Any], floor: int) -> bool:
    """Raise max_tokens / max_completion_tokens below `floor` to it. True if changed."""
    changed = False
    for field in ("max_tokens", "max_completion_tokens"):
        value = payload.get(field)
        if isinstance(value, int) and not isinstance(value, bool) and 0 < value < floor:
            payload[field] = floor
            changed = True
    return changed


def create_app(
    settings: Settings | None = None, transport: httpx.AsyncBaseTransport | None = None,
    telemetry: Telemetry | None = None,
) -> FastAPI:
    cfg = settings or Settings.from_env()
    telemetry = telemetry or Telemetry.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.client = httpx.AsyncClient(
            transport=transport,
            timeout=httpx.Timeout(connect=15.0, read=900.0, write=60.0, pool=None),
            limits=httpx.Limits(max_connections=64, max_keepalive_connections=16),
        )
        app.state.bucket = TokenBucket(cfg.rpm, cfg.burst)
        app.state.stats = Stats()
        logger.info("model gate up: rpm=%s burst=%s integrate=%s retrieval=%s",
                    cfg.rpm or "unpaced", cfg.burst, cfg.integrate_url, cfg.retrieval_url)
        try:
            yield
        finally:
            await app.state.client.aclose()
            telemetry.shutdown()

    app = FastAPI(title="Auto Ontology Accelerator - model gate", version="0.1.0", lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {"status": "ok", "rpm": cfg.rpm, "burst": cfg.burst}

    @app.get("/stats")
    async def stats() -> dict[str, Any]:
        return {"rpm": cfg.rpm, **app.state.stats.snapshot()}

    @app.api_route("/{path:path}", methods=["GET", "POST", "PUT", "DELETE"])
    async def forward(request: Request, path: str) -> Response:
        target = (cfg.retrieval_url if path.startswith("v1/retrieval/") else cfg.integrate_url) + "/" + path
        body = await request.body()
        payload = parse_json(body) if body else None
        model = str(payload.get("model") or "-") if payload else "-"
        row = app.state.stats.by_model[model]
        row["requests"] += 1
        labels = {"gen_ai.request.model": model}
        span = telemetry.tracer.start_span(
            f"{request.method} /{path}", context=telemetry.extract(request.headers), kind=SpanKind.SERVER,
            attributes={"gen_ai.request.model": model, "url.path": "/" + path, "http.request.method": request.method},
        )
        headers = {k: v for k, v in request.headers.items() if k.lower() not in _HOP_BY_HOP}
        if (payload is not None and cfg.min_max_tokens > 0 and path.endswith("chat/completions")
                and raise_token_floor(payload, cfg.min_max_tokens)):
            body = json.dumps(payload).encode()
            row["max_tokens_raised"] += 1

        waited_backoff = 0.0
        waited_queue = 0.0
        attempt = 0
        while True:
            attempt += 1
            row["attempts"] += 1
            queued = await app.state.bucket.acquire()
            row["queue_wait_s"] += queued
            waited_queue += queued
            telemetry.queue_wait.record(queued, labels)
            upstream_request = app.state.client.build_request(
                request.method, target, params=request.query_params, headers=headers, content=body,
            )
            try:
                upstream = await app.state.client.send(upstream_request, stream=True)
            except httpx.RequestError as exc:
                row["errors_5xx"] += 1
                logger.warning("model endpoint unreachable for %s: %s", model, type(exc).__name__)
                telemetry.calls.add(1, {**labels, "http.response.status_code": 502})
                span.set_status(Status(StatusCode.ERROR, "model endpoint unreachable"))
                span.end()
                return JSONResponse({"error": "model_endpoint_unreachable", "detail": type(exc).__name__}, status_code=502)

            if upstream.status_code == 429:
                app.state.bucket.drain()
                delay = retry_after_seconds(upstream) or min(cfg.max_backoff_s, 5.0 * 2 ** (attempt - 1))
                if waited_backoff + delay <= cfg.max_retry_wait_s:
                    await upstream.aclose()
                    row["retried_429"] += 1
                    telemetry.rate_limited.add(1, {**labels, "aoa.outcome": "retried"})
                    logger.info("429 from provider for %s; retry %d in %.0fs", model, attempt, delay)
                    await asyncio.sleep(delay)
                    waited_backoff += delay
                    row["backoff_wait_s"] += delay
                    continue
                row["failed_429"] += 1
                telemetry.rate_limited.add(1, {**labels, "aoa.outcome": "returned"})
                logger.warning("429 for %s persisted past %.0fs of retries; returning it", model, waited_backoff)
            elif 400 <= upstream.status_code < 500:
                row["errors_4xx"] += 1
            elif upstream.status_code >= 500:
                row["errors_5xx"] += 1
            break

        status = upstream.status_code
        span.set_attribute("http.response.status_code", status)
        span.set_attribute("aoa.attempts", attempt)
        span.set_attribute("aoa.queue_wait_s", round(waited_queue, 3))
        span.set_attribute("aoa.backoff_wait_s", round(waited_backoff, 3))
        if status >= 400:
            span.set_status(Status(StatusCode.ERROR, f"HTTP {status}"))
        telemetry.calls.add(1, {**labels, "http.response.status_code": status})
        metered = request.method == "POST" and 200 <= status < 300

        async def body() -> AsyncIterator[bytes]:
            tail = b""
            try:
                async for chunk in upstream.aiter_bytes():
                    tail = (tail + chunk)[-USAGE_TAIL_BYTES:]
                    yield chunk
            finally:
                # Counted once the reply has been passed on, or the caller went away.
                if metered:
                    used = usage_from(tail)
                    if used is None:
                        row["replies_without_usage"] += 1
                        telemetry.unmetered.add(1, labels)
                    else:
                        for key, value in used.items():
                            row[key] += value
                            span.set_attribute(f"gen_ai.usage.{key}", value)
                        for key, kind in (("prompt_tokens", "input"), ("completion_tokens", "output")):
                            if key in used:
                                telemetry.tokens.add(used[key], {**labels, "gen_ai.token.type": kind})
                span.end()

        response_headers = {k: v for k, v in upstream.headers.items()
                            if k.lower() not in _HOP_BY_HOP and k.lower() != "content-encoding"}
        return StreamingResponse(
            body(), status_code=status, headers=response_headers,
            background=BackgroundTask(upstream.aclose),
        )

    return app


app = create_app()

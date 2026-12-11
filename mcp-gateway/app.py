"""Auto Ontology Accelerator - guardrail gateway.

The single door agents use to reach NVIDIA Auto Ontology. It sits in front of
upstream's MCP server and a small read-only slice of its REST API and adds what
upstream leaves to the deployer:

  identity   every request carries a credential upstream has verified, plus an
             ``x-auto-ontology-user-id`` declaration that must match it;
             anonymous, mismatched and administrative callers are refused
  budget     per-identity sliding-window caps on tool calls and on questions
  surface    optional MCP tool allow-list; REST limited to read operations
  redaction  e-mail addresses masked in everything that leaves
  policy     deterministic approve / escalate / deny for autonomous actions
  answers    every answer passed to an agent is kept, so a proposal can rest on
             an answer the gateway saw, compared with the certified metric
  ledger     every proposal, the human ruling on each escalation and what the
             agent then did, so autonomy can be widened on evidence
  approvals  a page at /approvals where approvers who sign in rule on escalations
  connectors an action a policy gives a connector is carried out by the
             gateway, once, and escalations can be announced to people
  audit      one JSON line per decision

Upstream is never modified; this process only proxies to it.
"""

from __future__ import annotations

import dataclasses
import json
import logging
import re
import time
import uuid
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response, StreamingResponse
from opentelemetry.trace import SpanKind
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from guardrails import (
    CREDENTIAL_HEADERS,
    IDENTITY_HEADER,
    AgentRegistry,
    AuditLog,
    BudgetLedger,
    Caller,
    GuardrailError,
    IdentityResolver,
    LineRedactor,
    Settings,
    SignInRoles,
    redact,
)
import approvals
import connectors
from ledger import DecisionLedger, LedgerError
from ledger_store import SharedBudgets, open_store
from policy import ESCALATE, RESERVED_FIELDS, Certify, Lookup, PolicyEngine
from telemetry import Telemetry
from warehouse import WarehouseLookup

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("aoa.gateway")

# Largest body accepted by the gateway's own routes (proposals, rulings, outcomes).
MAX_BODY_BYTES = 256 * 1024

# MCP tool / REST route that runs upstream's full multi-call LLM agent.
QUESTION_TOOLS = {"ask_question"}

# The only REST operations reachable through the gateway. All read; writes to the
# ontology are an administrative act done in the upstream UI, not by agents.
REST_ROUTES: list[tuple[str, re.Pattern[str], str]] = [
    ("POST", re.compile(r"^/api/chat/completions$"), "question"),
    ("POST", re.compile(r"^/api/question-entity-coverage$"), "call"),
    ("GET", re.compile(r"^/api/semantic-compilation/status$"), "free"),
    ("GET", re.compile(r"^/api/terms(/[\w-]+(/(sql-attributes|column-attributes))?)?$"), "call"),
    ("GET", re.compile(r"^/api/sql-attributes/[\w-]+$"), "call"),
]

_HOP_BY_HOP = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers",
    "transfer-encoding", "upgrade", "content-length", "content-encoding",
}
# Never forwarded: transport headers, plus anything a client could use to assert
# an identity or role that upstream might believe. Credentials are dropped too:
# the one credential the gateway verified is put back explicitly, so upstream
# never sees a second one (a session cookie, a duplicate token) it might prefer.
_DROP_REQUEST = {
    "host", "content-length", "connection", "accept-encoding", IDENTITY_HEADER,
    "authorization", "x-api-key", "cookie", "proxy-authorization", "forwarded", "x-real-ip",
}
_DROP_PREFIXES = ("x-agent-", "x-aoa-", "x-forwarded-")

# An answer is kept for proposals to cite up to this size; a larger one is kept as "truncated".
MAX_ANSWER_ROWS = 2_000
MAX_ANSWER_BYTES = 2 * 1024 * 1024
ANSWER_ROUTE = "/api/chat/completions"


def answer_rows(raw: Any) -> list[dict[str, Any]]:
    """Rows as upstream returns them (a list holding JSON text per result set), as dicts."""
    if isinstance(raw, str):
        raw = json.loads(raw) if raw.strip() else []
    rows: list[dict[str, Any]] = []
    for item in raw if isinstance(raw, list) else []:
        if isinstance(item, str):
            decoded = json.loads(item) if item.strip() else []
            rows.extend(decoded if isinstance(decoded, list) else [decoded])
        else:
            rows.append(item)
    return [{str(k).lower(): v for k, v in row.items()} for row in rows if isinstance(row, dict)]


class AnswerCapture:
    """Finds the answer in a streamed reply to a question, as the caller receives it.

    Upstream streams server-sent events and ends with one ``result`` event that
    holds the SQL it ran and the rows it got. ``feed`` takes the bytes leaving
    the gateway and returns the answer once its line is complete, so it can be
    recorded before the caller has read it.
    """

    def __init__(self) -> None:
        self._buffer = b""
        self._overflow = False
        self.found: dict[str, Any] | None = None

    def feed(self, data: bytes) -> dict[str, Any] | None:
        if self.found is not None:
            return None
        self._buffer += data
        if len(self._buffer) > MAX_ANSWER_BYTES:
            self._buffer, self._overflow = self._buffer[-1024:], True
        *lines, self._buffer = self._buffer.split(b"\n")
        for line in lines:
            text = line.strip()
            if not text.startswith(b"data:"):
                continue
            try:
                event = json.loads(text[5:].strip())
            except ValueError:
                continue
            if not isinstance(event, dict) or event.get("type") != "result":
                continue
            answer = event.get("answer") if isinstance(event.get("answer"), dict) else {}
            try:
                rows = answer_rows(answer.get("sql_response_from_db"))
            except ValueError:
                rows = []
            truncated = self._overflow or len(rows) > MAX_ANSWER_ROWS
            self.found = {"sql": str(answer.get("sql_code") or ""), "rows": [] if truncated else rows,
                          "truncated": truncated}
            return self.found if self.found["sql"] else None
        return None


_FROM_ENV: Any = object()


def create_app(
    settings: Settings | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    lookup: Lookup | None = _FROM_ENV,
    telemetry: Telemetry | None = None,
    certify: Certify | None = _FROM_ENV,
) -> FastAPI:
    """Build the gateway. ``transport``, ``lookup`` (the warehouse, for verified
    policy fields; read from AOA_DW_* settings by default), ``certify`` (runs a
    certified metric's SQL; the same warehouse by default) and ``telemetry`` (from
    OTEL_* settings by default) are seams for tests."""
    cfg = settings or Settings.from_env()
    telemetry = telemetry or Telemetry.from_env()
    from_env = WarehouseLookup.from_env() if _FROM_ENV in (lookup, certify) else None
    warehouse = from_env if lookup is _FROM_ENV else lookup
    certified_rows = (from_env.rows if from_env else None) if certify is _FROM_ENV else certify

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        client = httpx.AsyncClient(
            transport=transport,
            timeout=httpx.Timeout(connect=10.0, read=900.0, write=60.0, pool=10.0),
            follow_redirects=False,
        )
        app.state.client = client
        app.state.policy = PolicyEngine(cfg.policy_dir, cfg.packs_dir, warehouse, certified_rows)
        app.state.identity = IdentityResolver(
            client, cfg.upstream_api_url, AgentRegistry(cfg.agent_registry),
            cfg.blocked_identities, cfg.enforce_identity_header,
            # Signed-in people named as approvers get their role, if it only approves.
            people=SignInRoles(cfg.sign_in_roles), approver_only=app.state.policy.approver_only,
        )
        # With the Postgres ledger, budgets live beside it, so every gateway counts the same calls.
        shared = SharedBudgets.from_env() if (cfg.ledger_store or "").lower() == "postgres" else None
        app.state.budget = BudgetLedger(cfg.budget_window_s, cfg.max_tool_calls, cfg.max_questions, shared, "calls")
        # Proposals are metered apart from tool calls: each one is written to the ledger.
        app.state.proposals = BudgetLedger(cfg.budget_window_s, cfg.max_proposals, cfg.max_proposals, shared, "proposals")
        app.state.audit = AuditLog(cfg.audit_log)
        # The approval page signs people in to upstream as an OAuth client of its own.
        app.state.sign_in = approvals.SignIn(client, cfg.upstream_api_url, cfg.public_app_url, cfg.public_gateway_url)
        # A ledger that cannot be opened stops the gateway: deciding without a record is not an option.
        app.state.ledger = DecisionLedger(cfg.decision_ledger, open_store(cfg.ledger_store, cfg.decision_ledger))
        logger.info(
            "gateway up: mcp=%s api=%s enforce_identity_header=%s redact_pii=%s ledger=%s",
            cfg.upstream_mcp_url, cfg.upstream_api_url, cfg.enforce_identity_header, cfg.redact_pii,
            app.state.ledger.store,
        )
        try:
            yield
        finally:
            await client.aclose()
            telemetry.shutdown()

    app = FastAPI(
        title="Auto Ontology Accelerator - Guardrail Gateway",
        version="0.3.0",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    # -- helpers -------------------------------------------------------------
    def challenge_header() -> str:
        return f'Bearer resource_metadata="{cfg.public_gateway_url}/.well-known/oauth-protected-resource/mcp"'

    def audit(request: Request, **event: Any) -> None:
        """One audit line, which also annotates the request's span and counts it."""
        if request.state.trace_id:
            event["trace_id"] = request.state.trace_id
        app.state.audit.write(request_id=request.state.request_id, **event)
        telemetry.record(request.state.span, event)

    def refuse(request: Request, err: GuardrailError, route: str, caller: Caller | None = None) -> JSONResponse:
        audit(
            request, route=route, method=request.method,
            identity=caller.identity if caller else None, decision="deny", reason=err.code, status=err.status,
        )
        headers = {"x-aoa-request-id": request.state.request_id}
        if err.challenge:
            headers["www-authenticate"] = challenge_header()
        return JSONResponse({"error": err.code, "detail": err.message}, status_code=err.status, headers=headers)

    def forward_headers(request: Request, caller: Caller) -> dict[str, str]:
        headers = {
            k: v for k, v in request.headers.items()
            if k.lower() not in _DROP_REQUEST and not k.lower().startswith(_DROP_PREFIXES)
        }
        # Exactly the credential that was verified, in the form it was verified in.
        if caller.credential == "api_token":
            headers["x-api-key"] = caller.token
        else:
            headers["authorization"] = f"Bearer {caller.token}"
        # Ask for an uncompressed body so redaction can read it.
        headers["accept-encoding"] = "identity"
        headers["x-aoa-request-id"] = request.state.request_id
        headers["x-aoa-verified-identity"] = caller.identity
        if telemetry.enabled:
            # Upstream sees the gateway's span as the parent, not the caller's.
            telemetry.inject(headers)
        return headers

    async def proxy(
        request: Request, caller: Caller, url: str, body: bytes, route: str, extra_audit: dict[str, Any]
    ) -> Response:
        started = time.monotonic()
        try:
            with telemetry.tracer.start_as_current_span("upstream", kind=SpanKind.CLIENT) as span:
                upstream_request = app.state.client.build_request(
                    request.method, url, params=request.query_params,
                    headers=forward_headers(request, caller), content=body,
                )
                span.set_attribute("server.address", upstream_request.url.host)
                upstream = await app.state.client.send(upstream_request, stream=True)
                span.set_attribute("http.response.status_code", upstream.status_code)
        except httpx.RequestError as exc:
            return refuse(
                request, GuardrailError(502, "upstream_unreachable", f"Upstream is unreachable: {type(exc).__name__}."),
                route, caller,
            )

        headers = {k: v for k, v in upstream.headers.items() if k.lower() not in _HOP_BY_HOP}
        headers["x-aoa-request-id"] = request.state.request_id
        # A question's answer is kept under the request id, which the caller cites to rest a proposal on it.
        capture = AnswerCapture() if route == ANSWER_ROUTE and upstream.status_code == 200 else None
        if capture is not None:
            headers["x-aoa-answer-id"] = request.state.request_id
        audit(
            request, route=route, method=request.method, identity=caller.identity,
            credential=caller.credential, decision="allow", status=upstream.status_code,
            latency_ms=round((time.monotonic() - started) * 1000), **extra_audit,
        )

        async def keep(out: bytes) -> None:
            # Before the bytes leave: the answer is on record by the time the caller has read it.
            answer = capture.feed(out) if capture is not None and out else None
            if answer is None:
                return
            try:
                await run_in_threadpool(
                    app.state.ledger.answered, request.state.request_id, caller.identity, "question",
                    answer["sql"], answer["rows"], answer["truncated"],
                )
            except LedgerError:
                logger.error("answer %s could not be recorded; a proposal cannot rest on it", request.state.request_id)

        async def body_stream() -> AsyncIterator[bytes]:
            redactor = LineRedactor() if cfg.redact_pii else None
            async for chunk in upstream.aiter_raw():
                out = chunk if redactor is None else redactor.feed(chunk)
                await keep(out)
                if out:
                    yield out
            if redactor is not None:
                tail = redactor.flush()
                await keep(tail + (b"\n" if tail and not tail.endswith(b"\n") else b""))
                if tail:
                    yield tail

        return StreamingResponse(
            body_stream(), status_code=upstream.status_code, headers=headers,
            background=BackgroundTask(upstream.aclose),
        )

    @app.middleware("http")
    async def request_id(request: Request, call_next):  # type: ignore[no-untyped-def]
        request.state.request_id = uuid.uuid4().hex[:16]
        started = time.monotonic()
        # A caller's W3C traceparent (agents send one per run) is the parent: with
        # export off the span is a no-op that still carries the caller's trace id.
        with telemetry.server_span(request.method, telemetry.extract(request.headers)) as span:
            request.state.span = span
            request.state.trace_id = telemetry.trace_id(span)
            span.set_attribute("aoa.request_id", request.state.request_id)
            response = await call_next(request)
            matched = request.scope.get("route")
            template = getattr(matched, "path", None) or "unmatched"
            span.update_name(f"{request.method} {template}")
            span.set_attribute("http.request.method", request.method)
            span.set_attribute("http.route", template)
            span.set_attribute("http.response.status_code", response.status_code)
            labels = {"http.route": template, "http.request.method": request.method,
                      "http.response.status_code": response.status_code}
            telemetry.requests.add(1, labels)
            telemetry.duration.record(time.monotonic() - started, labels)
            if request.state.trace_id:
                response.headers["x-aoa-trace-id"] = request.state.trace_id
            return response

    # -- unauthenticated: liveness and OAuth discovery ------------------------
    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "enforce_identity_header": cfg.enforce_identity_header,
            "redact_pii": cfg.redact_pii,
            "budget": {
                "window_seconds": cfg.budget_window_s,
                "max_tool_calls": cfg.max_tool_calls,
                "max_questions": cfg.max_questions,
                "max_proposals": cfg.max_proposals,
            },
            "policy_version": app.state.policy.version,
            "ledger": app.state.ledger.store,
        }

    @app.get("/ready")
    async def ready() -> JSONResponse:
        checks: dict[str, str] = {}
        for name, url in (("auto_ontology", cfg.upstream_api_url + "/api/health"), ("mcp", cfg.upstream_mcp_url + "/mcp")):
            try:
                response = await app.state.client.get(url, timeout=5.0)
                # The MCP endpoint answers 401 to an anonymous probe: that is "up".
                checks[name] = "up" if response.status_code < 500 else f"error {response.status_code}"
            except httpx.RequestError as exc:
                checks[name] = f"unreachable ({type(exc).__name__})"
        ok = all(v == "up" for v in checks.values())
        return JSONResponse({"ready": ok, "upstreams": checks}, status_code=200 if ok else 503)

    @app.get("/.well-known/oauth-protected-resource")
    @app.get("/.well-known/oauth-protected-resource/{rest:path}")
    async def protected_resource_metadata(request: Request) -> Response:
        """Relay upstream MCP's resource metadata, naming the authorization server
        by the address a browser can reach rather than the in-network one."""
        try:
            upstream = await app.state.client.get(cfg.upstream_mcp_url + request.url.path, timeout=10.0)
            document = upstream.json()
        except (httpx.RequestError, ValueError):
            return JSONResponse({"error": "upstream_unreachable"}, status_code=502)
        if upstream.status_code != 200 or not isinstance(document, dict):
            return JSONResponse(document, status_code=upstream.status_code)
        servers = document.get("authorization_servers")
        if isinstance(servers, list):
            document["authorization_servers"] = [
                cfg.public_app_url + str(s).rstrip("/")[len(cfg.upstream_api_url):]
                if str(s).rstrip("/").startswith(cfg.upstream_api_url) else s
                for s in servers
            ]
        return JSONResponse(document)

    # -- MCP ------------------------------------------------------------------
    @app.api_route("/mcp", methods=["GET", "POST", "DELETE"])
    @app.api_route("/mcp/", methods=["GET", "POST", "DELETE"])
    async def mcp(request: Request) -> Response:
        try:
            caller = await app.state.identity.resolve(request.headers)
        except GuardrailError as err:
            return refuse(request, err, "mcp")
        if caller.credential != "oauth":
            return refuse(
                request,
                GuardrailError(403, "mcp_requires_sign_in", "MCP sessions require a signed-in user. Agents with API tokens use the REST routes."),
                "mcp", caller,
            )

        body = await request.body()
        tools: list[str] = []
        request_ids: list[Any] = []
        if request.method == "POST" and body:
            try:
                payload = json.loads(body)
            except ValueError:
                payload = None
            for message in payload if isinstance(payload, list) else [payload]:
                if isinstance(message, dict) and message.get("method") == "tools/call":
                    tools.append(str((message.get("params") or {}).get("name") or ""))
                    request_ids.append(message.get("id"))

        if tools:
            try:
                blocked = [t for t in tools if cfg.allowed_tools and t.lower() not in cfg.allowed_tools]
                if blocked:
                    raise GuardrailError(403, "tool_not_allowed", f"Tool not permitted through this gateway: {', '.join(blocked)}.")
                await run_in_threadpool(app.state.budget.charge, caller.identity, len(tools),
                                        sum(t in QUESTION_TOOLS for t in tools))
            except GuardrailError as err:
                audit(
                    request, route="mcp", method="POST", identity=caller.identity,
                    decision="deny", reason=err.code, tools=tools,
                )
                # Answer in-protocol so the calling model reads the reason as a tool
                # error instead of seeing a transport failure.
                errors = [
                    {"jsonrpc": "2.0", "id": rid, "error": {"code": -32000, "message": f"Gateway guardrail: {err.message}"}}
                    for rid in request_ids
                ]
                return JSONResponse(
                    errors if len(errors) > 1 else errors[0],
                    headers={"x-aoa-guardrail": err.code, "x-aoa-request-id": request.state.request_id},
                )

        return await proxy(request, caller, cfg.upstream_mcp_url + "/mcp", body, "mcp", {"tools": tools} if tools else {})

    # -- REST (headless agents) -------------------------------------------------
    @app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
    async def rest(request: Request, path: str) -> Response:
        route = "/api/" + path
        caller: Caller | None = None
        try:
            caller = await app.state.identity.resolve(request.headers)
            cost = next((c for m, rx, c in REST_ROUTES if m == request.method and rx.match(route)), None)
            if cost is None:
                raise GuardrailError(403, "route_not_exposed", f"{request.method} {route} is not exposed through the gateway.")
            if cost != "free":
                await run_in_threadpool(app.state.budget.charge, caller.identity, 1, 1 if cost == "question" else 0)
        except GuardrailError as err:
            return refuse(request, err, route, caller)
        return await proxy(request, caller, cfg.upstream_api_url + route, await request.body(), route, {})

    # -- gateway-native: usage and policy ---------------------------------------
    async def bounded_body(request: Request) -> bytes:
        """The body of a request to a gateway-native route, refused past MAX_BODY_BYTES."""
        declared = request.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > MAX_BODY_BYTES:
            raise GuardrailError(413, "too_large", f"Request bodies here are limited to {MAX_BODY_BYTES} bytes.")
        body = b""
        async for chunk in request.stream():
            body += chunk
            if len(body) > MAX_BODY_BYTES:
                raise GuardrailError(413, "too_large", f"Request bodies here are limited to {MAX_BODY_BYTES} bytes.")
        return body

    @app.get("/usage")
    async def usage(request: Request) -> Response:
        caller: Caller | None = None
        try:
            caller = await app.state.identity.resolve(request.headers)
            used = await run_in_threadpool(app.state.budget.usage, caller.identity)
        except GuardrailError as err:
            return refuse(request, err, "/usage", caller)
        return JSONResponse({"identity": caller.identity, **used})

    @app.get("/policy")
    async def policy_describe(request: Request) -> Response:
        """The actions a caller has a part in. Limits are shown to those who rule on
        exceptions, not to those who propose: an agent that knows a threshold is
        the one tempted to stay just under it."""
        try:
            caller = await app.state.identity.resolve(request.headers)
        except GuardrailError as err:
            return refuse(request, err, "/policy")
        described = app.state.policy.describe()
        shown: dict[str, Any] = {}
        for name, spec in described["actions"].items():
            if app.state.policy.may_approve(caller.role, name):
                shown[name] = spec
            elif caller.role in [str(r) for r in spec.get("allowed_roles") or []]:
                shown[name] = {k: spec[k] for k in ("description", "fields", "mode", "escalate_to") if k in spec}
        return JSONResponse({
            "policy_version": described["policy_version"], "actions": shown,
            "problems": {k: v for k, v in described["problems"].items() if k in shown},
        })

    @app.post("/policy/evaluate")
    async def policy_evaluate(request: Request) -> Response:
        try:
            caller = await app.state.identity.resolve(request.headers)
        except GuardrailError as err:
            return refuse(request, err, "/policy/evaluate")
        try:
            body = await bounded_body(request)
            try:
                await run_in_threadpool(app.state.proposals.charge, caller.identity, 1, 0)
            except GuardrailError as err:
                if err.status != 429:
                    raise
                raise GuardrailError(
                    429, "proposal_budget_exceeded",
                    f"Proposal budget exhausted: {cfg.max_proposals} per {cfg.budget_window_s}s for this identity.",
                ) from None
        except GuardrailError as err:
            return refuse(request, err, "/policy/evaluate", caller)
        try:
            payload = json.loads(body or b"{}")
        except ValueError:
            payload = None
        if not isinstance(payload, dict) or not isinstance(payload.get("action"), str):
            return refuse(
                request, GuardrailError(400, "bad_request", 'Body must be JSON: {"action": "...", "params": {...}}.'),
                "/policy/evaluate", caller,
            )
        params = payload.get("params") if isinstance(payload.get("params"), dict) else {}
        action = payload["action"][:200]
        ledger = app.state.ledger

        def decide() -> tuple[Any, dict[str, Any], Any]:
            # One read-decide-write: no other proposal (in this gateway, or in another
            # sharing the ledger) is decided between reading the record and writing to it.
            with ledger.deciding():
                # What this identity has proposed before, so a repeat is recognised and
                # daily limits count. The ledger is the memory: it survives a restart
                # and an agent cannot edit it.
                earlier = ledger.earlier(caller.identity, action)
                # Only declared fields are kept: the engine refuses a proposal carrying
                # others, and nothing undeclared reaches the ledger or the audit log.
                declared = set((app.state.policy.action(action) or {}).get("fields") or {}) | set(RESERVED_FIELDS)
                kept = {k: v for k, v in params.items() if k in declared}
                keys = ledger.keys(kept)
                made = app.state.policy.evaluate(
                    caller.identity, caller.role, action, params, earlier=earlier, keys=keys,
                    # The answers this identity was given, as the gateway saw them.
                    answers=ledger.answers_for(caller.identity),
                )
                # Recorded so an approver can see what was proposed; evidence SQL may
                # quote literals, so it goes through the same redaction as responses.
                # So do the reasons kept on record, which may quote a target. The caller
                # is answered with its own values.
                shown = json.loads(redact(json.dumps(kept, default=str).encode()).decode())
                kept_on_record = dataclasses.replace(made, reasons=[redact(r.encode()).decode() for r in made.reasons])
                if made.repeat_of and made.decision == ESCALATE:
                    # The first request is still open: answer with it instead of queueing a second one.
                    made.decision_id = made.repeat_of
                    ledger.repeated(made.repeat_of)
                else:
                    ledger.propose(kept_on_record, caller.identity, caller.role, shown, keys)
                return made, shown, kept_on_record

        try:
            # In a worker thread: a verified field means a warehouse query, and the ledger may be a database.
            with telemetry.tracer.start_as_current_span("policy.decide") as span:
                span.set_attribute("aoa.action", action)
                decision, recorded, on_record = await run_in_threadpool(decide)
        except LedgerError as err:
            return refuse(request, as_guardrail(err), "/policy/evaluate", caller)
        except Exception:   # noqa: BLE001 - a proposal the engine cannot decide is refused, and audited
            logger.exception("policy evaluation failed (request %s)", request.state.request_id)
            return refuse(
                request, GuardrailError(500, "policy_error", "The proposal could not be decided; nothing was authorised."),
                "/policy/evaluate", caller,
            )
        audit(
            request, route="/policy/evaluate", method="POST", identity=caller.identity,
            role=caller.role, decision=decision.decision, action=decision.action, decision_id=decision.decision_id,
            reasons=on_record.reasons, policy_version=decision.policy_version, mode=decision.mode,
            would_have=decision.would_have, repeat_of=decision.repeat_of, params=recorded,
        )
        notify = ((app.state.policy.action(action) or {}).get("escalation") or {}).get("notify")
        announce = None
        if notify and decision.decision == ESCALATE and not decision.repeat_of:
            announce = BackgroundTask(announce_escalation, notify, on_record, caller.identity)
        return JSONResponse(decision.as_dict(), headers={"x-aoa-request-id": request.state.request_id},
                            background=announce)

    async def announce_escalation(notify: dict[str, Any], decision: Any, proposed_by: str) -> None:
        """Tell the approvers an escalation is waiting. Best effort: the ledger, not the message, is the record."""
        approvers = f"{decision.approvals_required} approvers" if decision.approvals_required > 1 else "an approver"
        text = (f"{decision.action} by {proposed_by} is waiting for {approvers} ({decision.escalate_to}): "
                f"{decision.reasons[0]} Rule on it with: approve {decision.decision_id[:8]}")
        payload = {
            "text": text, "decision_id": decision.decision_id, "action": decision.action, "proposed_by": proposed_by,
            "escalate_to": decision.escalate_to, "reasons": decision.reasons,
            "approvals_required": decision.approvals_required, "expires": decision.expires,
        }
        delivered = await connectors.deliver(app.state.client, notify, payload, f"notify-{decision.decision_id}")
        app.state.audit.write(route="notify", decision="notified" if delivered.ok else "notify_failed",
                              action=decision.action, decision_id=decision.decision_id, detail=delivered.detail)

    @app.post("/certified")
    async def certified(request: Request) -> Response:
        """Run a certified metric from semantic-packs/ as the warehouse's read-only role.

        The result is an answer like any other: kept under the request id, so a
        proposal can rest on it. Agents use it in place of reading the warehouse.
        """
        route = "/certified"
        caller: Caller | None = None
        try:
            caller = await app.state.identity.resolve(request.headers)
            body = await json_body(request)
            name = str(body.get("metric") or "")[:200]
            definition = app.state.policy.metric(name)
            if definition is None:
                raise GuardrailError(404, "unknown_metric", f"No pack in semantic-packs defines a metric named '{name}'.")
            if certified_rows is None:
                raise GuardrailError(503, "no_warehouse", "The gateway has no warehouse connection to run certified metrics with.")
            await run_in_threadpool(app.state.budget.charge, caller.identity, 1, 0)
            try:
                rows = await run_in_threadpool(certified_rows, name, str(definition["sql"]))
            except Exception as exc:  # noqa: BLE001 - reported to the caller as a failed read, nothing more
                logger.warning("certified metric %s failed: %s", name, type(exc).__name__)
                raise GuardrailError(502, "warehouse_error", f"{name} could not be read from the warehouse ({type(exc).__name__}).") from None
            rows = json.loads(redact(json.dumps(rows, default=str).encode()).decode()) if cfg.redact_pii else rows
            sql = " ".join(str(definition["sql"]).split())
            await run_in_threadpool(app.state.ledger.answered, request.state.request_id, caller.identity,
                                    "certified", sql, rows, False, name)
        except (GuardrailError, LedgerError) as err:
            return refuse(request, as_guardrail(err), route, caller)
        audit(request, route=route, method="POST", identity=caller.identity, credential=caller.credential,
              decision="allow", status=200, metric=name, rows=len(rows))
        return JSONResponse({"answer_id": request.state.request_id, "metric": name, "sql": sql, "rows": rows},
                            headers={"x-aoa-request-id": request.state.request_id, "x-aoa-answer-id": request.state.request_id})

    # -- gateway-native: the decision ledger --------------------------------------
    def as_guardrail(err: GuardrailError | LedgerError) -> GuardrailError:
        return err if isinstance(err, GuardrailError) else GuardrailError(err.status, err.code, err.message)

    def may_see(caller: Caller, record: dict[str, Any]) -> bool:
        return record["proposed_by"].lower() == caller.identity.lower() or app.state.policy.may_approve(
            caller.role, record["action"]
        )

    async def json_body(request: Request) -> dict[str, Any]:
        try:
            payload = json.loads(await bounded_body(request) or b"{}")
        except ValueError:
            payload = None
        return payload if isinstance(payload, dict) else {}

    @app.get("/decisions")
    async def decisions_list(request: Request) -> Response:
        """An agent sees its own proposals; an approver sees those it may rule on."""
        try:
            caller = await app.state.identity.resolve(request.headers)
        except GuardrailError as err:
            return refuse(request, err, "/decisions")
        try:
            found = await run_in_threadpool(
                app.state.ledger.records, lambda r: may_see(caller, r), request.query_params.get("status"),
            )
        except LedgerError as err:
            return refuse(request, as_guardrail(err), "/decisions", caller)
        return JSONResponse({"decisions": found})

    @app.get("/decisions/{decision_id}")
    async def decisions_get(request: Request, decision_id: str) -> Response:
        caller: Caller | None = None
        try:
            caller = await app.state.identity.resolve(request.headers)
            record = await run_in_threadpool(app.state.ledger.get, decision_id)
            if not may_see(caller, record):
                raise GuardrailError(403, "not_your_decision", "You neither proposed this action nor may approve it.")
        except (GuardrailError, LedgerError) as err:
            return refuse(request, as_guardrail(err), "/decisions/{id}", caller)
        return JSONResponse(record)

    @app.post("/decisions/{decision_id}/resolve")
    async def decisions_resolve(request: Request, decision_id: str) -> Response:
        """A human approver rules on an escalation. Never the proposer, never a proposing role."""
        try:
            caller = await app.state.identity.resolve(request.headers)
        except GuardrailError as err:
            return refuse(request, err, "/decisions/{id}/resolve")
        return await rule(request, caller, decision_id, "/decisions/{id}/resolve")

    async def rule(request: Request, caller: Caller, decision_id: str, route: str) -> Response:
        """A ruling, from the REST route or the approval page: the same checks either way."""
        try:
            body = await json_body(request)
            verdict = {"approve": "approved", "reject": "rejected"}.get(str(body.get("verdict")))
            if verdict is None:
                raise GuardrailError(400, "bad_request", 'Body must be JSON: {"verdict": "approve" | "reject", "note": "..."}.')
            record = await run_in_threadpool(app.state.ledger.get, decision_id)
            if not app.state.policy.may_approve(caller.role, record["action"]):
                raise GuardrailError(403, "not_an_approver", f"Role '{caller.role}' may not rule on '{record['action']}'.")
            if record["proposed_by"].lower() == caller.identity.lower():
                raise GuardrailError(403, "self_approval", "The identity that proposed an action may not approve it.")
            note = json.loads(redact(json.dumps(str(body.get("note") or "")).encode()).decode())
            record = await run_in_threadpool(app.state.ledger.resolve, decision_id, caller.identity, verdict, note)
        except (GuardrailError, LedgerError) as err:
            return refuse(request, as_guardrail(err), route, caller)
        audit(
            request, route=route, method="POST", identity=caller.identity, role=caller.role,
            decision=verdict, action=record["action"], decision_id=decision_id,
        )
        return JSONResponse(record, headers={"x-aoa-request-id": request.state.request_id})

    @app.post("/decisions/{decision_id}/outcome")
    async def decisions_outcome(request: Request, decision_id: str) -> Response:
        """The proposing agent reports what it did. Refused unless the action was auto-executed or approved."""
        route = "/decisions/{id}/outcome"
        caller: Caller | None = None
        try:
            caller = await app.state.identity.resolve(request.headers)
            body = await json_body(request)
            status = str(body.get("status"))
            if status not in ("executed", "failed"):
                raise GuardrailError(400, "bad_request", 'Body must be JSON: {"status": "executed" | "failed", "detail": "..."}.')
            record = await run_in_threadpool(app.state.ledger.get, decision_id)
            if record["proposed_by"].lower() != caller.identity.lower():
                raise GuardrailError(403, "not_your_decision", "Only the identity that proposed an action may report its outcome.")
            detail = json.loads(redact(json.dumps(str(body.get("detail") or "")).encode()).decode())
            record = await run_in_threadpool(app.state.ledger.outcome, decision_id, caller.identity, status, detail)
        except (GuardrailError, LedgerError) as err:
            return refuse(request, as_guardrail(err), route, caller)
        audit(
            request, route=route, method="POST", identity=caller.identity, role=caller.role,
            decision=status, action=record["action"], decision_id=decision_id,
        )
        return JSONResponse(record, headers={"x-aoa-request-id": request.state.request_id})

    @app.post("/decisions/{decision_id}/execute")
    async def decisions_execute(request: Request, decision_id: str) -> Response:
        """Carry out an auto-executed or approved action through its policy's connector, once.

        The proposing agent asks; the gateway sends the request and records the
        outcome itself, so the record of what happened does not rest on the agent's word.
        """
        route = "/decisions/{id}/execute"
        caller: Caller | None = None
        try:
            caller = await app.state.identity.resolve(request.headers)
            record = await run_in_threadpool(app.state.ledger.get, decision_id)
            if record["proposed_by"].lower() != caller.identity.lower():
                raise GuardrailError(403, "not_your_decision", "Only the identity that proposed an action may have it carried out.")
            connector = (app.state.policy.action(record["action"]) or {}).get("execute")
            if not connector:
                raise GuardrailError(409, "agent_executes", f"'{record['action']}' has no connector: the agent carries it "
                                                            "out and reports the outcome to /decisions/{id}/outcome.")
            if not connectors.configured(connector):
                raise GuardrailError(503, "connector_not_configured", f"The connector for '{record['action']}' has no "
                                                                      "address; nothing was sent and the action may be retried.")
            record = await run_in_threadpool(app.state.ledger.dispatch, decision_id, caller.identity)
        except (GuardrailError, LedgerError) as err:
            return refuse(request, as_guardrail(err), route, caller)
        payload = {
            "decision_id": decision_id, "action": record["action"], "proposed_by": record["proposed_by"],
            "params": {k: v for k, v in (record.get("params") or {}).items() if k not in RESERVED_FIELDS},
            "decision": record["decision"], "approved_by": [a.get("by") for a in record.get("approvals") or []],
            "policy_version": record.get("policy_version"),
        }
        delivered = await connectors.deliver(app.state.client, connector, payload, decision_id)
        try:
            record = await run_in_threadpool(app.state.ledger.outcome, decision_id, "aoa-gateway",
                                             "executed" if delivered.ok else "failed", delivered.detail, True)
        except LedgerError as err:
            return refuse(request, as_guardrail(err), route, caller)
        audit(
            request, route=route, method="POST", identity=caller.identity, role=caller.role,
            decision=record["status"], action=record["action"], decision_id=decision_id,
            connector=connector.get("connector"), dry_run=delivered.dry_run,
        )
        return JSONResponse(record, headers={"x-aoa-request-id": request.state.request_id})

    # -- the approval page ----------------------------------------------------------
    def page_response(body: bytes, media_type: str, status: int = 200) -> Response:
        return Response(body, status_code=status, media_type=media_type, headers=approvals.PAGE_HEADERS)

    def back_to_page(error: str | None = None) -> RedirectResponse:
        target = approvals.COOKIE_PATH + (f"?error={error}" if error else "")
        return RedirectResponse(target, status_code=303, headers={"referrer-policy": "no-referrer", "cache-control": "no-store"})

    def forget_session(response: Response) -> None:
        for name in (approvals.SESSION_COOKIE, approvals.IDENTITY_COOKIE):
            response.delete_cookie(name, path=approvals.COOKIE_PATH, secure=app.state.sign_in.secure,
                                   httponly=name == approvals.SESSION_COOKIE, samesite="strict")

    async def page_caller(request: Request) -> Caller:
        """The person behind the approval page's session cookie, verified like any caller.

        The cookie is a credential on these routes only. A request must still declare
        its identity, carry no other credential, and (to change anything) come from
        the page itself as JSON.
        """
        if any(request.headers.get(name) for name in CREDENTIAL_HEADERS):
            raise GuardrailError(400, "ambiguous_credential", "The approval page uses its own session; send no other credential.")
        token = request.cookies.get(approvals.SESSION_COOKIE)
        if not token:
            raise GuardrailError(401, "signed_out", "Sign in to rule on escalations.")
        if request.method != "GET":
            origin = request.headers.get("origin")
            if origin and origin.rstrip("/").lower() != app.state.sign_in.origin:
                raise GuardrailError(403, "cross_origin", "Rulings are accepted from the approval page only.")
            if not request.headers.get("content-type", "").lower().startswith("application/json"):
                raise GuardrailError(415, "json_required", "The approval page sends JSON.")
        caller = await app.state.identity.resolve(
            {"authorization": f"Bearer {token}", IDENTITY_HEADER: request.headers.get(IDENTITY_HEADER, "")}
        )
        if caller.credential != "oauth":
            raise GuardrailError(403, "sign_in_required", "The approval page is for people who sign in.")
        return caller

    def approvable(caller: Caller) -> list[str]:
        return sorted(name for name in app.state.policy.describe()["actions"]
                      if app.state.policy.may_approve(caller.role, name))

    @app.get("/approvals")
    async def approvals_page() -> Response:
        return page_response(approvals.page(), "text/html; charset=utf-8")

    @app.get("/approvals/assets/{name}")
    async def approvals_asset(name: str) -> Response:
        found = approvals.asset(name)
        if found is None:
            return page_response(b"Not found", "text/plain; charset=utf-8", 404)
        return page_response(*found)

    @app.get("/approvals/login")
    async def approvals_login(request: Request) -> Response:
        """Start a sign-in: to Auto Ontology's authorization endpoint, with PKCE."""
        try:
            target, flow = await app.state.sign_in.start()
        except approvals.SignInError as err:
            audit(request, route="/approvals/login", method="GET", decision="deny", reason=err.code)
            return back_to_page(err.code)
        response = RedirectResponse(target, status_code=303, headers={"cache-control": "no-store"})
        # Lax: it must come back on the redirect from the sign-in, which may be another site.
        response.set_cookie(**app.state.sign_in.cookie(approvals.FLOW_COOKIE, flow, approvals.FLOW_TTL_S, same_site="lax"))
        return response

    @app.get("/approvals/callback")
    async def approvals_callback(request: Request) -> Response:
        """Finish a sign-in: check it is this browser's, exchange the code, verify the person."""
        route = "/approvals/callback"
        fetch_mode = request.headers.get("sec-fetch-mode")
        if fetch_mode and fetch_mode != "navigate":
            # Upstream's sign-in pages also fetch this address in the background (meant for
            # desktop MCP clients). Only the browser's own navigation completes a sign-in.
            return Response(status_code=204, headers={"cache-control": "no-store"})
        try:
            token, lifetime = await app.state.sign_in.finish(request.query_params, request.cookies.get(approvals.FLOW_COOKIE))
            caller = await app.state.identity.verify(token)
            if caller.credential != "oauth":
                raise GuardrailError(403, "sign_in_required", "The approval page is for people who sign in.")
        except (approvals.SignInError, GuardrailError) as err:
            audit(request, route=route, method="GET", decision="deny", reason=err.code)
            response = back_to_page(err.code)
        else:
            audit(request, route=route, method="GET", identity=caller.identity, role=caller.role,
                  credential=caller.credential, decision="signed_in")
            response = back_to_page()
            response.set_cookie(**app.state.sign_in.cookie(approvals.SESSION_COOKIE, token, lifetime))
            response.set_cookie(**app.state.sign_in.cookie(
                approvals.IDENTITY_COOKIE, approvals.identity_cookie_value(caller.identity), lifetime, script_may_read=True,
            ))
        response.delete_cookie(approvals.FLOW_COOKIE, path=approvals.COOKIE_PATH, secure=app.state.sign_in.secure,
                               httponly=True, samesite="lax")
        return response

    @app.post("/approvals/logout")
    async def approvals_logout(request: Request) -> Response:
        """Forget the session in this browser. Upstream's token lapses on its own (an hour by default)."""
        identity = None
        try:
            identity = (await page_caller(request)).identity
        except GuardrailError:
            pass
        audit(request, route="/approvals/logout", method="POST", identity=identity, decision="signed_out")
        response = JSONResponse({"signed_out": True}, headers={"cache-control": "no-store"})
        forget_session(response)
        return response

    @app.get("/approvals/api/me")
    async def approvals_me(request: Request) -> Response:
        try:
            caller = await page_caller(request)
        except GuardrailError as err:
            return refuse(request, err, "/approvals/api/me")
        return JSONResponse({"identity": caller.identity, "role": caller.role, "approves": approvable(caller)},
                            headers={"cache-control": "no-store"})

    @app.get("/approvals/api/decisions")
    async def approvals_decisions(request: Request) -> Response:
        """``view=waiting``: escalations this person may rule on, oldest first.
        ``view=ruled``: escalations already ruled on or expired, newest first."""
        route = "/approvals/api/decisions"
        caller: Caller | None = None
        try:
            caller = await page_caller(request)
            waiting = request.query_params.get("view", "waiting") != "ruled"
            mine = set(approvable(caller))
            found = await run_in_threadpool(
                app.state.ledger.records, lambda r: r["action"] in mine and r["decision"] == ESCALATE,
            )
        except (GuardrailError, LedgerError) as err:
            return refuse(request, as_guardrail(err), route, caller)
        if waiting:
            shown = sorted((r for r in found if r["status"] == "pending"), key=lambda r: r["ts"])
        else:
            def latest(r: dict[str, Any]) -> str:
                expired = [str(r["expires"])] if r["status"] == "expired" and r.get("expires") else []
                return max([r["ts"], *expired] + [str((r.get(k) or {}).get("ts") or "") for k in ("resolution", "outcome")])
            shown = sorted((r for r in found if r["status"] != "pending"), key=latest, reverse=True)[:50]
        return JSONResponse({"decisions": shown}, headers={"cache-control": "no-store"})

    @app.post("/approvals/api/decisions/{decision_id}/resolve")
    async def approvals_resolve(request: Request, decision_id: str) -> Response:
        try:
            caller = await page_caller(request)
        except GuardrailError as err:
            return refuse(request, err, "/approvals/api/decisions/{id}/resolve")
        return await rule(request, caller, decision_id, "/approvals/api/decisions/{id}/resolve")

    return app


app = create_app()

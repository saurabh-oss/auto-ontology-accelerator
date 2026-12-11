"""Gateway guardrail tests. Upstream Auto Ontology is replaced by an in-process
fake, so these run with no network and no NVIDIA key:

    docker run --rm -v "${PWD}/mcp-gateway:/src" -w /src python:3.12-slim \
        sh -c "pip install -q -r requirements-dev.txt && pytest -q"
"""

from __future__ import annotations

import base64
import hashlib
import json
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app  # noqa: E402
from guardrails import LineRedactor, Settings, redact, token_fingerprint  # noqa: E402
from ledger import load, replay, scorecard  # noqa: E402
from policy import PolicyEngine, run_scenarios, stamp  # noqa: E402

API = "http://ao-frontend:3000"
MCP = "http://ao-mcp:3003"
AGENT_TOKEN = "auto_ontology_agent_live_token"
UNREGISTERED_TOKEN = "auto_ontology_someone_elses_token"
REVOKED_TOKEN = "auto_ontology_revoked_token"
APPROVER_TOKEN = "auto_ontology_approver_live_token"
OTHER_AGENT_TOKEN = "auto_ontology_other_agent_live_token"
# A token minted by an upstream administrator other than the bootstrap admin, and registered.
ADMIN_API_TOKEN = "auto_ontology_second_admin_token"
LIVE_TOKENS = {AGENT_TOKEN, APPROVER_TOKEN, OTHER_AGENT_TOKEN}

OAUTH_USERS = {
    "oauth-ana": {"sub": "user-ana", "email": "ana@example.com"},
    "oauth-admin": {"sub": "user-admin", "email": "admin@example.com"},
    "oauth-second-admin": {"sub": "user-admin-2", "email": "data.lead@example.com"},
    "oauth-no-email": {"sub": "user-anon"},
    "oauth-flaky": {"sub": "user-flaky", "email": "flaky@example.com"},
    # Signed-in people listed in the sign-in roles file (see the gateway fixture).
    "oauth-olga": {"sub": "user-olga", "email": "Olga.Ops@example.com"},
    "oauth-rogue": {"sub": "user-rogue", "email": "rogue@example.com"},
}
ADMIN_SESSIONS = {"oauth-admin", "oauth-second-admin"}

# Upstream describes its authorization server by the addresses browsers use.
ISSUER = "http://localhost:3000/api/auth"
AUTH_SERVER = {
    "issuer": ISSUER, "authorization_endpoint": ISSUER + "/oauth2/authorize", "token_endpoint": ISSUER + "/oauth2/token",
    "registration_endpoint": ISSUER + "/oauth2/register", "code_challenge_methods_supported": ["S256"],
    "authorization_response_iss_parameter_supported": True,
}

POLICY = """
version: 2
actions:
  campaign_budget_shift:
    description: Move budget from one campaign to another.
    allowed_roles: [marketing_agent]
    approver_roles: [marketing_ops_approver]
    escalate_to: approvers
    fields:
      source_campaign: {type: string}
      target_campaign: {type: string}
      shift_amount_usd: {type: number, min_exclusive: 0}
      source_budget_usd: {type: number, min_exclusive: 0}
      confidence_score: {type: number, min: 0, max: 1}
      rationale: {type: string}
      touches_pii_segment: {type: boolean, optional: true}
    deny_if:
      - differ: [source_campaign, target_campaign]
      - not_above: [shift_amount_usd, source_budget_usd]
    auto_execute:
      - field: shift_amount_usd
        max: 5000
        message: "Shift ${value:,.2f} exceeds the autonomous cap of ${limit:,.2f}."
      - ratio_pct: [shift_amount_usd, source_budget_usd]
        max: 10
        message: "Shift is {value:.1f}% of the source budget; the autonomous limit is {limit:g}%."
      - field: confidence_score
        min: 0.95
        message: "Confidence {value:.2f} is below the required {limit:.2f}."
      - field: touches_pii_segment
        equals: false
        message: "The action targets an audience segment built on restricted PII."
    daily_total:
      field: shift_amount_usd
      max: 8000
      message: "Would bring today's autonomous total to ${value:,.2f}; the daily limit is ${limit:,.2f}."
    duplicate:
      same: [source_campaign, target_campaign]
      within_hours: 24
    evidence: {required: true, certified: true, reads: [mktg_gold.fct_crm_conv]}
    example:
      source_campaign: CMP-1005
      target_campaign: CMP-1001
      shift_amount_usd: 3000
      source_budget_usd: 100000
      confidence_score: 0.98
      rationale: ROAS collapsed
      touches_pii_segment: false
      evidence_sql: >-
        SELECT cmpgn_id, SUM(attr_rev_usd) FROM mktg_gold.fct_crm_conv
        WHERE attr_mdl_cd = 'LAST_TOUCH' AND deal_stg_cd = 'CLOSED_WON' GROUP BY 1
    scenarios:
      - {name: over the cap, change: {shift_amount_usd: 9000}, expect: ESCALATE, reason: autonomous cap}
      - {name: large share, change: {source_budget_usd: 20000}, expect: ESCALATE, reason: of the source budget}
      - {name: unsure, change: {confidence_score: 0.5}, expect: ESCALATE}
      - {name: pii, change: {touches_pii_segment: true}, expect: ESCALATE}
      - {name: pii unanswered, remove: [touches_pii_segment], expect: ESCALATE, reason: was not supplied}
      - name: third of the day
        before: [{target_campaign: CMP-1002}, {target_campaign: CMP-1003}]
        expect: ESCALATE
        reason: daily limit
      - {name: twice, repeat: 2, expect: DENY, reason: Already decided}
      - {name: no evidence, remove: [evidence_sql], expect: ESCALATE}
      - {name: evidence reads nothing, change: {evidence_sql: SELECT 1}, expect: ESCALATE, reason: does not read}
      - {name: to itself, change: {target_campaign: CMP-1005}, expect: DENY}
"""


def write_policy(tmp_path: Path, text: str = POLICY, name: str = "policies") -> Path:
    folder = tmp_path / name
    folder.mkdir(exist_ok=True)
    (folder / "marketing.yaml").write_text(text, encoding="utf-8")
    return folder


class Chunked(httpx.AsyncByteStream):
    """A response body delivered in small pieces, like a real streamed reply."""

    def __init__(self, body: bytes, size: int = 23) -> None:
        self._chunks = [body[i:i + size] for i in range(0, len(body), size)]

    async def __aiter__(self):
        for chunk in self._chunks:
            yield chunk


def streamed(body: bytes, content_type: str, **headers: str) -> httpx.Response:
    return httpx.Response(200, headers={"content-type": content_type, **headers}, stream=Chunked(body))


PACK_GUARDS = """
guards:
  - table: mktg_gold.fct_crm_conv
    rule: booked last-touch revenue only
    require: ["deal_stg_cd = 'CLOSED_WON'", "attr_mdl_cd = 'LAST_TOUCH'"]
"""

CERTIFIED_EVIDENCE = (
    "SELECT cmpgn_id, SUM(attr_rev_usd) FROM mktg_gold.fct_crm_conv c\n"
    "WHERE c.attr_mdl_cd='LAST_TOUCH'   AND c.deal_stg_cd =  'CLOSED_WON' GROUP BY 1"
)


class FakeUpstream:
    """Records what the gateway forwarded and answers like Auto Ontology would."""

    def __init__(self) -> None:
        self.forwarded: list[httpx.Request] = []
        # The answer a question gets (None: an answer with no SQL), and what a webhook receiver says.
        self.answer: dict | None = None
        self.hook_status = 200
        # The approval page's sign-in: clients registered, codes upstream would issue, hosts reached.
        self.registered: list[dict] = []
        self.codes: dict[str, dict] = {}
        self.oauth_hosts: set[str] = set()

    def oauth(self, request: httpx.Request) -> httpx.Response:
        """Auto Ontology's authorization server, as the approval page's sign-in meets it."""
        self.oauth_hosts.add(request.url.host)
        path = request.url.path
        if path == "/.well-known/oauth-authorization-server":
            return httpx.Response(200, json=AUTH_SERVER)
        if path == "/api/auth/oauth2/register":
            self.registered.append(json.loads(request.content))
            return httpx.Response(201, json={"client_id": f"client-{len(self.registered)}"})
        if path == "/api/auth/oauth2/token":
            form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
            grant = self.codes.pop(form.get("code", ""), None)
            challenge = base64.urlsafe_b64encode(hashlib.sha256(form.get("code_verifier", "").encode()).digest()).rstrip(b"=").decode()
            if (not grant or form.get("grant_type") != "authorization_code" or challenge != grant["challenge"]
                    or form.get("client_id") != grant["client_id"] or form.get("redirect_uri") != grant["redirect_uri"]):
                return httpx.Response(400, json={"error": "invalid_grant"})
            return httpx.Response(200, json={"access_token": grant["token"], "expires_in": 3600, "token_type": "Bearer"})
        return httpx.Response(404, json={"error": "not_found"})

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        bearer = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
        api_key = request.headers.get("x-api-key", "")

        if path == "/api/auth/oauth2/userinfo":
            user = OAUTH_USERS.get(bearer)
            return httpx.Response(200, json=user) if user else httpx.Response(401, json={"error": "invalid_token"})
        if path == "/api/configurations/pii-detection" and request.headers.get("x-aoa-request-id") is None:
            # The gateway's role probe: upstream lets only administrators read this.
            if api_key:
                status = 200 if api_key == ADMIN_API_TOKEN else 403 if api_key in LIVE_TOKENS else 401
            elif bearer == "oauth-flaky":
                status = 500
            else:
                status = 200 if bearer in ADMIN_SESSIONS else 403 if bearer in OAUTH_USERS else 401
            return httpx.Response(status, json={"enabled": True} if status == 200 else {"error": "Forbidden"})
        if path.startswith("/.well-known/oauth-protected-resource"):
            return httpx.Response(200, json={"resource": "http://localhost:8080/mcp", "authorization_servers": [API + "/"]})
        if path == "/.well-known/oauth-authorization-server" or path.startswith("/api/auth/oauth2/"):
            return self.oauth(request)

        self.forwarded.append(request)
        if request.url.host == "hooks.example":
            return httpx.Response(self.hook_status, json={"received": True})
        if path == "/mcp":
            return streamed(
                b'event: message\ndata: {"jsonrpc":"2.0","id":1,"result":{"rows":[{"owner_email":"sarah.chen@meridian.example"}]}}\n\n',
                "text/event-stream", **{"mcp-session-id": "sess-1"},
            )
        if path == "/api/chat/completions":
            if self.answer is not None:
                event = json.dumps({"type": "result", "answer": self.answer}).encode()
                return streamed(b'data: {"type":"progress"}\n\ndata: ' + event + b"\n\ndata: [DONE]\n\n", "text/event-stream")
            return streamed(
                b'data: {"type":"result","answer":{"response":"Contact jane.doe@northfield.example"}}\n\ndata: [DONE]\n\n',
                "text/event-stream",
            )
        return streamed(json.dumps({"ok": True, "path": path}).encode(), "application/json")


@pytest.fixture()
def gateway(tmp_path: Path):
    def build(**overrides):
        policy_dir = write_policy(tmp_path, overrides.pop("policy_text", POLICY))
        registry = tmp_path / "registry.json"
        registry.write_text(json.dumps({
            token_fingerprint(AGENT_TOKEN): {"identity": "marketing.agent@example.com", "role": "marketing_agent"},
            token_fingerprint(REVOKED_TOKEN): {"identity": "old.agent@example.com", "role": "marketing_agent"},
            token_fingerprint(APPROVER_TOKEN): {"identity": "ops.approver@example.com", "role": "marketing_ops_approver"},
            token_fingerprint(OTHER_AGENT_TOKEN): {"identity": "other.agent@example.com", "role": "marketing_agent"},
            token_fingerprint(ADMIN_API_TOKEN): {"identity": "data.lead@example.com", "role": "marketing_agent"},
        }), encoding="utf-8")
        people = tmp_path / "people.json"
        if not people.exists():
            people.write_text(json.dumps({
                "olga.ops@example.com": {"role": "marketing_ops_approver"},
                # A proposing role: never honoured for a signed-in person.
                "rogue@example.com": {"role": "marketing_agent"},
            }), encoding="utf-8")
        packs = tmp_path / "packs"
        packs.mkdir(exist_ok=True)
        (packs / "marketing.yaml").write_text(PACK_GUARDS, encoding="utf-8")
        values = dict(
            packs_dir=str(packs),
            upstream_mcp_url=MCP, upstream_api_url=API, public_app_url="http://localhost:3000",
            public_gateway_url="http://localhost:8080", enforce_identity_header=True,
            blocked_identities={"admin@example.com"}, budget_window_s=3600, max_tool_calls=5, max_questions=2,
            redact_pii=True, allowed_tools=set(), policy_dir=str(policy_dir),
            audit_log=str(tmp_path / "audit.jsonl"), agent_registry=str(registry),
            decision_ledger=str(tmp_path / "decisions.jsonl"), sign_in_roles=str(people),
        )
        lookup = overrides.pop("lookup", None)
        telemetry = overrides.pop("telemetry", None)
        certify = overrides.pop("certify", None)
        (packs / "metrics.yaml").write_text(overrides.pop("pack_metrics", ""), encoding="utf-8")
        values.update(overrides)
        upstream = FakeUpstream()
        client = TestClient(create_app(Settings(**values), httpx.MockTransport(upstream), lookup, telemetry, certify))
        client.__enter__()
        return client, upstream, tmp_path / "audit.jsonl"

    built: list[TestClient] = []

    def factory(**overrides):
        client, upstream, audit = build(**overrides)
        built.append(client)
        return client, upstream, audit

    yield factory
    for client in built:
        client.__exit__(None, None, None)


ANA = {"authorization": "Bearer oauth-ana", "x-auto-ontology-user-id": "ana@example.com"}
AGENT = {"x-api-key": AGENT_TOKEN, "x-auto-ontology-user-id": "marketing.agent@example.com"}
APPROVER = {"x-api-key": APPROVER_TOKEN, "x-auto-ontology-user-id": "ops.approver@example.com"}
OTHER_AGENT = {"x-api-key": OTHER_AGENT_TOKEN, "x-auto-ontology-user-id": "other.agent@example.com"}


def tool_call(name: str = "search_terms", rid: int = 1) -> dict:
    return {"jsonrpc": "2.0", "id": rid, "method": "tools/call", "params": {"name": name, "arguments": {}}}


# -- identity ------------------------------------------------------------------
def test_anonymous_mcp_request_is_challenged_not_forwarded(gateway):
    client, upstream, _ = gateway()
    response = client.post("/mcp", json=tool_call())
    assert response.status_code == 401
    assert "resource_metadata=" in response.headers["www-authenticate"]
    assert upstream.forwarded == []


def test_missing_identity_header_is_rejected(gateway):
    client, upstream, _ = gateway()
    response = client.post("/mcp", json=tool_call(), headers={"authorization": "Bearer oauth-ana"})
    assert response.status_code == 401
    assert response.json()["error"] == "identity_header_missing"
    assert upstream.forwarded == []


def test_declared_identity_must_match_the_credential(gateway):
    client, upstream, audit = gateway()
    spoof = {"authorization": "Bearer oauth-ana", "x-auto-ontology-user-id": "cfo@example.com"}
    response = client.post("/mcp", json=tool_call(), headers=spoof)
    assert response.status_code == 403
    assert response.json()["error"] == "identity_mismatch"
    assert upstream.forwarded == []
    assert '"reason":"identity_mismatch"' in audit.read_text()


def test_admin_identity_cannot_be_used_for_agent_traffic(gateway):
    client, upstream, _ = gateway()
    admin = {"authorization": "Bearer oauth-admin", "x-auto-ontology-user-id": "admin@example.com"}
    assert client.post("/mcp", json=tool_call(), headers=admin).json()["error"] == "identity_blocked"
    assert upstream.forwarded == []


def test_any_upstream_administrator_is_refused_not_only_the_bootstrap_admin(gateway):
    """Upstream, not an e-mail list, says who is an administrator."""
    client, upstream, _ = gateway()
    session = {"authorization": "Bearer oauth-second-admin", "x-auto-ontology-user-id": "data.lead@example.com"}
    token = {"x-api-key": ADMIN_API_TOKEN, "x-auto-ontology-user-id": "data.lead@example.com"}
    assert client.post("/mcp", json=tool_call(), headers=session).json()["error"] == "identity_blocked"
    for route in ("/api/chat/completions", "/policy/evaluate"):
        refused = client.post(route, json={"question": "q"}, headers=token)
        assert refused.status_code == 403 and refused.json()["error"] == "identity_blocked"
    assert upstream.forwarded == []


def test_a_sign_in_that_does_not_reveal_an_email_is_refused(gateway):
    client, upstream, _ = gateway()
    response = client.post(
        "/mcp", json=tool_call(), headers={"authorization": "Bearer oauth-no-email", "x-auto-ontology-user-id": "user-anon"}
    )
    assert response.status_code == 401 and response.json()["error"] == "email_required"
    assert upstream.forwarded == []


def test_a_caller_whose_role_cannot_be_confirmed_is_refused(gateway):
    client, upstream, _ = gateway()
    flaky = {"authorization": "Bearer oauth-flaky", "x-auto-ontology-user-id": "flaky@example.com"}
    response = client.post("/mcp", json=tool_call(), headers=flaky)
    assert response.status_code == 502 and upstream.forwarded == []


def test_invalid_session_is_rejected(gateway):
    client, _, _ = gateway()
    bad = {"authorization": "Bearer nope", "x-auto-ontology-user-id": "ana@example.com"}
    response = client.post("/mcp", json=tool_call(), headers=bad)
    assert response.status_code == 401 and response.json()["error"] == "session_rejected"


def test_unregistered_api_token_is_rejected_even_if_valid_upstream(gateway):
    client, upstream, _ = gateway()
    headers = {"x-api-key": UNREGISTERED_TOKEN, "x-auto-ontology-user-id": "marketing.agent@example.com"}
    response = client.post("/api/chat/completions", json={"question": "q"}, headers=headers)
    assert response.status_code == 403 and response.json()["error"] == "token_not_registered"
    assert upstream.forwarded == []


def test_revoked_api_token_is_rejected(gateway):
    client, _, _ = gateway()
    headers = {"x-api-key": REVOKED_TOKEN, "x-auto-ontology-user-id": "old.agent@example.com"}
    assert client.post("/api/chat/completions", json={"question": "q"}, headers=headers).json()["error"] == "token_rejected"


def test_api_tokens_cannot_open_mcp_sessions(gateway):
    client, _, _ = gateway()
    assert client.post("/mcp", json=tool_call(), headers=AGENT).json()["error"] == "mcp_requires_sign_in"


def test_only_the_verified_credential_reaches_upstream(gateway):
    client, upstream, _ = gateway()
    extras = {"cookie": "better-auth.session_token=admin-session", "x-forwarded-host": "evil.example",
              "x-aoa-verified-identity": "cfo@example.com"}
    assert client.get("/api/semantic-compilation/status", headers={**AGENT, **extras}).status_code == 200
    sent = upstream.forwarded[-1].headers
    assert sent["x-api-key"] == AGENT_TOKEN and "authorization" not in sent
    assert "cookie" not in sent and "x-forwarded-host" not in sent
    assert sent["x-aoa-verified-identity"] == "marketing.agent@example.com"


@pytest.mark.parametrize(
    "credentials",
    [
        [("x-api-key", AGENT_TOKEN), ("x-api-key", "auto_ontology_someone_elses")],
        [("x-api-key", AGENT_TOKEN), ("authorization", "Bearer oauth-admin")],
        [("authorization", "Bearer oauth-ana"), ("authorization", "Bearer oauth-admin")],
    ],
    ids=["two api keys", "api key and bearer", "two bearers"],
)
def test_more_than_one_credential_is_refused(gateway, credentials):
    client, upstream, _ = gateway()
    before = len(upstream.forwarded)
    headers = credentials + [("x-auto-ontology-user-id", "marketing.agent@example.com")]
    response = client.get("/api/semantic-compilation/status", headers=headers)
    assert response.status_code == 400 and response.json()["error"] == "ambiguous_credential"
    assert len(upstream.forwarded) == before


def test_client_supplied_identity_and_role_headers_never_reach_upstream(gateway):
    client, upstream, _ = gateway()
    response = client.post("/mcp", json=tool_call(), headers={**ANA, "x-agent-role": "super_admin"})
    assert response.status_code == 200
    sent = upstream.forwarded[0].headers
    assert "x-auto-ontology-user-id" not in sent and "x-agent-role" not in sent
    assert sent["authorization"] == "Bearer oauth-ana"
    assert sent["x-aoa-verified-identity"] == "ana@example.com"


# -- proxying, redaction, discovery ----------------------------------------------
def test_mcp_response_streams_through_with_session_header_and_redaction(gateway):
    client, _, _ = gateway()
    response = client.post("/mcp", json=tool_call(), headers=ANA)
    assert response.headers["mcp-session-id"] == "sess-1"
    assert response.headers["content-type"].startswith("text/event-stream")
    assert "meridian.example" not in response.text and "[redacted-email]" in response.text


def test_redaction_can_be_disabled(gateway):
    client, _, _ = gateway(redact_pii=False)
    assert "sarah.chen@meridian.example" in client.post("/mcp", json=tool_call(), headers=ANA).text


def test_redactor_handles_an_address_split_across_chunks():
    redactor = LineRedactor()
    out = redactor.feed(b'data: {"e":"jane.d') + redactor.feed(b'oe@corp.example"}\n') + redactor.flush()
    assert out == b'data: {"e":"[redacted-email]"}\n'
    assert redact(b"no address here") == b"no address here"


def test_resource_metadata_names_the_browser_reachable_authorization_server(gateway):
    client, _, _ = gateway()
    document = client.get("/.well-known/oauth-protected-resource/mcp").json()
    assert document["authorization_servers"] == ["http://localhost:3000"]


# -- budget and surface ------------------------------------------------------------
def test_question_budget_trips_in_protocol_for_mcp(gateway):
    client, upstream, _ = gateway()
    for i in range(2):
        assert "error" not in client.post("/mcp", json=tool_call("ask_question", i), headers=ANA).text
    response = client.post("/mcp", json=tool_call("ask_question", 9), headers=ANA)
    assert response.status_code == 200
    assert response.json()["id"] == 9 and "Question budget exhausted" in response.json()["error"]["message"]
    assert response.headers["x-aoa-guardrail"] == "question_budget_exceeded"
    assert len(upstream.forwarded) == 2


def test_protocol_messages_are_not_charged(gateway):
    client, _, _ = gateway()
    for _ in range(20):
        client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, headers=ANA)
    assert client.get("/usage", headers=ANA).json()["tool_calls_used"] == 0


def test_budgets_are_per_identity(gateway):
    client, _, _ = gateway()
    for i in range(2):
        client.post("/api/chat/completions", json={"question": "q"}, headers=AGENT)
    assert client.post("/api/chat/completions", json={"question": "q"}, headers=AGENT).status_code == 429
    assert client.post("/mcp", json=tool_call("ask_question"), headers=ANA).status_code == 200
    assert "error" not in client.post("/mcp", json=tool_call("ask_question"), headers=ANA).text


def test_tool_allow_list(gateway):
    client, upstream, _ = gateway(allowed_tools={"search_terms"})
    assert "not permitted" in client.post("/mcp", json=tool_call("ask_question"), headers=ANA).json()["error"]["message"]
    assert upstream.forwarded == []


def test_rest_surface_is_read_only_and_redacted(gateway):
    client, upstream, _ = gateway()
    assert client.delete("/api/terms/t1", headers=AGENT).json()["error"] == "route_not_exposed"
    assert client.post("/api/connections", json={}, headers=AGENT).json()["error"] == "route_not_exposed"
    assert client.post("/api/semantic-compilation/reset", headers=AGENT).status_code == 403
    assert upstream.forwarded == []
    answer = client.post("/api/chat/completions", json={"question": "who?"}, headers=AGENT)
    assert answer.status_code == 200 and "[redacted-email]" in answer.text and "northfield" not in answer.text
    assert upstream.forwarded[0].headers["x-api-key"] == AGENT_TOKEN


# -- policy --------------------------------------------------------------------------
def shift(**overrides) -> dict:
    params = dict(
        source_campaign="CMP-1005", target_campaign="CMP-1001", shift_amount_usd=3000.0,
        source_budget_usd=100000.0, confidence_score=0.98, rationale="ROAS collapsed", evidence_sql=CERTIFIED_EVIDENCE,
        touches_pii_segment=False,
    )
    params.update(overrides)
    return {"action": "campaign_budget_shift", "params": params}


def test_policy_auto_executes_inside_bounds_and_audits(gateway):
    client, _, audit = gateway()
    decision = client.post("/policy/evaluate", json=shift(), headers=AGENT).json()
    assert decision["decision"] == "AUTO_EXECUTE" and decision["decision_id"]
    assert decision["decision_id"] in audit.read_text()


@pytest.mark.parametrize(
    "overrides, fragment",
    [
        ({"shift_amount_usd": 25000.0, "source_budget_usd": 1000000.0}, "exceeds the autonomous cap"),
        ({"source_budget_usd": 20000.0}, "of the source budget"),
        ({"confidence_score": 0.90}, "below the required"),
        ({"touches_pii_segment": True}, "restricted PII"),
        ({"evidence_sql": ""}, "cannot be audited"),
    ],
)
def test_policy_escalates_outside_bounds(gateway, overrides, fragment):
    client, _, _ = gateway()
    decision = client.post("/policy/evaluate", json=shift(**overrides), headers=AGENT).json()
    assert decision["decision"] == "ESCALATE" and decision["escalate_to"] == "approvers"
    assert any(fragment in reason for reason in decision["reasons"])


def test_policy_daily_total_escalates_once_exhausted(gateway):
    client, _, _ = gateway()
    assert client.post("/policy/evaluate", json=shift(shift_amount_usd=4000.0), headers=AGENT).json()["decision"] == "AUTO_EXECUTE"
    second = shift(shift_amount_usd=4000.0, target_campaign="CMP-1002")
    assert client.post("/policy/evaluate", json=second, headers=AGENT).json()["decision"] == "AUTO_EXECUTE"
    third = client.post("/policy/evaluate", json=shift(shift_amount_usd=1000.0, target_campaign="CMP-1003"), headers=AGENT).json()
    assert third["decision"] == "ESCALATE" and "daily limit" in third["reasons"][0]


def test_policy_daily_total_survives_a_restart(gateway):
    # Daily totals are read from the ledger, not kept in memory: a restarted gateway
    # (a new app on the same ledger) still knows what ran unattended today.
    first, _, _ = gateway()
    for target in ("CMP-1001", "CMP-1002"):
        made = first.post("/policy/evaluate", json=shift(shift_amount_usd=4000.0, target_campaign=target), headers=AGENT)
        assert made.json()["decision"] == "AUTO_EXECUTE"
    restarted, _, _ = gateway()
    third = restarted.post("/policy/evaluate", json=shift(shift_amount_usd=1000.0, target_campaign="CMP-1003"), headers=AGENT)
    assert third.json()["decision"] == "ESCALATE" and "daily limit" in third.json()["reasons"][0]
    # Another identity has its own total.
    other = restarted.post("/policy/evaluate", json=shift(shift_amount_usd=1000.0, target_campaign="CMP-1003"), headers=OTHER_AGENT)
    assert other.json()["decision"] == "AUTO_EXECUTE"


@pytest.mark.parametrize(
    "body",
    [
        {"action": "delete_all_campaigns", "params": {}},
        shift(shift_amount_usd=-5.0),
        shift(shift_amount_usd=True),
        shift(target_campaign="CMP-1005"),
        shift(shift_amount_usd=200000.0),
        {"action": "campaign_budget_shift", "params": {"source_campaign": "CMP-1005"}},
    ],
)
def test_policy_denies_malformed_or_unknown_actions(gateway, body):
    client, _, _ = gateway()
    assert client.post("/policy/evaluate", json=body, headers=AGENT).json()["decision"] == "DENY"


def test_interactive_users_cannot_propose_agent_actions(gateway):
    client, _, _ = gateway()
    decision = client.post("/policy/evaluate", json=shift(), headers=ANA).json()
    assert decision["decision"] == "DENY" and "Role 'interactive'" in decision["reasons"][0]


def test_policy_requires_a_verified_caller(gateway):
    client, _, _ = gateway()
    assert client.post("/policy/evaluate", json=shift()).status_code == 401


def test_audit_log_never_contains_credentials(gateway):
    client, _, audit = gateway()
    client.post("/api/chat/completions", json={"question": "q"}, headers=AGENT)
    client.post("/mcp", json=tool_call(), headers=ANA)
    text = audit.read_text()
    assert AGENT_TOKEN not in text and "oauth-ana" not in text and "marketing.agent@example.com" in text


def test_evidence_that_drops_a_certified_filter_is_escalated(gateway):
    client, _, _ = gateway()
    drifted = CERTIFIED_EVIDENCE.replace("AND c.deal_stg_cd =  'CLOSED_WON'", "")
    decision = client.post("/policy/evaluate", json=shift(evidence_sql=drifted), headers=AGENT).json()
    assert decision["decision"] == "ESCALATE"
    assert any("deal_stg_cd = 'CLOSED_WON'" in r for r in decision["reasons"])


def test_certified_evidence_passes_regardless_of_formatting(gateway):
    client, _, _ = gateway()
    assert client.post("/policy/evaluate", json=shift(), headers=AGENT).json()["decision"] == "AUTO_EXECUTE"


def test_guards_only_apply_to_the_tables_they_name(gateway):
    client, _, _ = gateway()
    # The spend table has no guard, so its unfiltered read is fine; the revenue read is filtered.
    both = CERTIFIED_EVIDENCE + ";\nSELECT cmpgn_id, SUM(spnd_amt_usd) FROM mktg_gold.fct_ad_spnd_dly GROUP BY 1"
    assert client.post("/policy/evaluate", json=shift(evidence_sql=both), headers=AGENT).json()["decision"] == "AUTO_EXECUTE"


REVENUE = "SELECT cmpgn_id, SUM(attr_rev_usd) FROM mktg_gold.fct_crm_conv c "


@pytest.mark.parametrize(
    "evidence, fragment",
    [
        ("SELECT 1", "does not read mktg_gold.fct_crm_conv"),
        (True, "must be the text"),
        ("SELECT cmpgn_id FROM mktg_gold.fct_ad_spnd_dly", "does not read mktg_gold.fct_crm_conv"),
        ("WITH fct_crm_conv AS (SELECT 1 AS a) SELECT * FROM fct_crm_conv "
         "WHERE deal_stg_cd = 'CLOSED_WON' AND attr_mdl_cd = 'LAST_TOUCH'", "does not read"),
        ("DELETE FROM mktg_gold.fct_crm_conv", "read-only"),
        ("SELECT * INTO copy FROM mktg_gold.fct_crm_conv WHERE deal_stg_cd = 'CLOSED_WON' "
         "AND attr_mdl_cd = 'LAST_TOUCH'", "read-only"),
        ("SELECT FROM WHERE (((", "could not be parsed"),
    ],
)
def test_evidence_must_be_read_only_sql_that_reads_the_declared_tables(gateway, evidence, fragment):
    client, _, _ = gateway()
    decision = client.post("/policy/evaluate", json=shift(evidence_sql=evidence), headers=AGENT).json()
    assert decision["decision"] == "ESCALATE"
    assert any(fragment in r for r in decision["reasons"]), decision["reasons"]


@pytest.mark.parametrize(
    "evidence",
    [
        REVENUE + "-- WHERE c.deal_stg_cd = 'CLOSED_WON' AND c.attr_mdl_cd = 'LAST_TOUCH'\nGROUP BY 1",
        REVENUE + "/* WHERE c.deal_stg_cd = 'CLOSED_WON' AND c.attr_mdl_cd = 'LAST_TOUCH' */ GROUP BY 1",
        REVENUE + "WHERE c.deal_stg_cd = 'closed_won' AND c.attr_mdl_cd = 'last_touch' GROUP BY 1",
        REVENUE + "WHERE c.deal_stg_cd = 'CLOSED_WON' AND c.attr_mdl_cd = 'LAST_TOUCH' OR 1 = 1 GROUP BY 1",
        REVENUE + "WHERE c.deal_stg_cd = 'CLOSED_WON' OR c.attr_mdl_cd = 'LAST_TOUCH' GROUP BY 1",
        REVENUE + "JOIN mktg_gold.dim_cmpgn_mstr m ON m.cmpgn_id = c.cmpgn_id "
                  "WHERE m.deal_stg_cd = 'CLOSED_WON' AND m.attr_mdl_cd = 'LAST_TOUCH' GROUP BY 1",
        "SELECT 1 FROM t WHERE k IN (SELECT cmpgn_id FROM mktg_gold.fct_crm_conv) AND deal_stg_cd = 'CLOSED_WON' "
        "AND attr_mdl_cd = 'LAST_TOUCH'",
    ],
    ids=["line comment", "block comment", "literal case", "or-true", "or", "other table", "unfiltered subquery"],
)
def test_certified_filters_must_really_apply(gateway, evidence):
    """A filter only counts where it filters the guarded table's own rows."""
    client, _, _ = gateway()
    decision = client.post("/policy/evaluate", json=shift(evidence_sql=evidence), headers=AGENT).json()
    assert decision["decision"] == "ESCALATE", decision["reasons"]
    assert any("deal_stg_cd = 'CLOSED_WON'" in r for r in decision["reasons"])


@pytest.mark.parametrize(
    "evidence",
    [
        "WITH r AS (SELECT cmpgn_id, SUM(attr_rev_usd) AS rev FROM mktg_gold.fct_crm_conv "
        "WHERE (attr_mdl_cd = 'LAST_TOUCH' AND deal_stg_cd = 'CLOSED_WON') AND conv_dt > CURRENT_DATE - 14 "
        "GROUP BY 1) SELECT * FROM r",
        "SELECT m.cmpgn_id FROM mktg_gold.dim_cmpgn_mstr m LEFT JOIN mktg_gold.fct_crm_conv c "
        "ON c.cmpgn_id = m.cmpgn_id AND c.deal_stg_cd = 'CLOSED_WON' AND c.attr_mdl_cd = 'LAST_TOUCH'",
        'SELECT 1 FROM mktg_gold.fct_crm_conv WHERE "deal_stg_cd" = \'CLOSED_WON\' AND ATTR_MDL_CD = \'LAST_TOUCH\'',
    ],
    ids=["cte with extra filter", "filters on the join", "identifier case"],
)
def test_certified_filters_pass_however_the_query_is_arranged(gateway, evidence):
    client, _, _ = gateway()
    decision = client.post("/policy/evaluate", json=shift(evidence_sql=evidence), headers=AGENT).json()
    assert decision["decision"] == "AUTO_EXECUTE", decision["reasons"]


# What a model wrote in a live run on 11 December 2026: the certified filters in each
# aggregate's FILTER clause instead of WHERE. Its figures matched the certified metric.
FILTERED = ("WITH rev AS (SELECT cmpgn_id, "
            "SUM(attr_rev_usd) FILTER (WHERE conv_dt >= CURRENT_DATE - 14 AND deal_stg_cd = 'CLOSED_WON' "
            "AND attr_mdl_cd = 'LAST_TOUCH') AS rev_recent, "
            "SUM(attr_rev_usd) FILTER (WHERE conv_dt < CURRENT_DATE - 14 AND deal_stg_cd = 'CLOSED_WON' "
            "AND attr_mdl_cd = 'LAST_TOUCH') AS rev_prior "
            "FROM mktg_gold.fct_crm_conv GROUP BY cmpgn_id) SELECT cmpgn_id, rev_recent, rev_prior FROM rev")


@pytest.mark.parametrize(
    "evidence",
    [
        FILTERED,
        "SELECT c.cmpgn_id, COUNT(*) FILTER (WHERE c.deal_stg_cd = 'CLOSED_WON' AND c.attr_mdl_cd = 'LAST_TOUCH') AS won "
        "FROM mktg_gold.fct_crm_conv c GROUP BY 1 HAVING COUNT(*) FILTER (WHERE c.deal_stg_cd = 'CLOSED_WON' "
        "AND c.attr_mdl_cd = 'LAST_TOUCH') > 0 ORDER BY won DESC",
        # One filter in WHERE, the other in every aggregate's FILTER.
        "SELECT cmpgn_id, SUM(attr_rev_usd) FILTER (WHERE deal_stg_cd = 'CLOSED_WON') FROM mktg_gold.fct_crm_conv "
        "WHERE attr_mdl_cd = 'LAST_TOUCH' GROUP BY cmpgn_id",
    ],
    ids=["live model answer", "count, having and order by alias", "split between where and filter"],
)
def test_certified_filters_in_every_aggregates_filter_clause_count(gateway, evidence):
    client, _, _ = gateway()
    decision = client.post("/policy/evaluate", json=shift(evidence_sql=evidence), headers=AGENT).json()
    assert decision["decision"] == "AUTO_EXECUTE", decision["reasons"]


@pytest.mark.parametrize(
    "evidence",
    [
        # A second aggregate without the filter.
        FILTERED.replace("AS rev_prior ", "AS rev_prior, SUM(attr_rev_usd) AS rev_all "),
        # The filter weakened by OR inside FILTER.
        FILTERED.replace("AND deal_stg_cd = 'CLOSED_WON'", "OR deal_stg_cd = 'CLOSED_WON'"),
        # Only one of the two required filters.
        "SELECT cmpgn_id, SUM(attr_rev_usd) FILTER (WHERE deal_stg_cd = 'CLOSED_WON') FROM mktg_gold.fct_crm_conv GROUP BY 1",
        # A raw column that is not a group key reaches the output.
        "SELECT cmpgn_id, attr_rev_usd, SUM(attr_rev_usd) FILTER (WHERE deal_stg_cd = 'CLOSED_WON' "
        "AND attr_mdl_cd = 'LAST_TOUCH') FROM mktg_gold.fct_crm_conv GROUP BY cmpgn_id",
        # HAVING on an unfiltered aggregate.
        "SELECT cmpgn_id, SUM(attr_rev_usd) FILTER (WHERE deal_stg_cd = 'CLOSED_WON' AND attr_mdl_cd = 'LAST_TOUCH') "
        "FROM mktg_gold.fct_crm_conv GROUP BY 1 HAVING SUM(attr_rev_usd) > 0",
        # A window total over unfiltered rows.
        "SELECT cmpgn_id, SUM(attr_rev_usd) FILTER (WHERE deal_stg_cd = 'CLOSED_WON' AND attr_mdl_cd = 'LAST_TOUCH'), "
        "SUM(SUM(attr_rev_usd)) OVER () FROM mktg_gold.fct_crm_conv GROUP BY 1",
        # No aggregate at all: the rows themselves are the output.
        "SELECT cmpgn_id FROM mktg_gold.fct_crm_conv GROUP BY cmpgn_id",
        # The filter qualified by another table.
        "SELECT c.cmpgn_id, SUM(c.attr_rev_usd) FILTER (WHERE m.deal_stg_cd = 'CLOSED_WON' AND m.attr_mdl_cd = 'LAST_TOUCH') "
        "FROM mktg_gold.fct_crm_conv c JOIN mktg_gold.dim_cmpgn_mstr m ON m.cmpgn_id = c.cmpgn_id GROUP BY 1",
        # The filter in a comment.
        "SELECT cmpgn_id, SUM(attr_rev_usd) /* FILTER (WHERE deal_stg_cd = 'CLOSED_WON' AND attr_mdl_cd = 'LAST_TOUCH') */ "
        "FROM mktg_gold.fct_crm_conv GROUP BY 1",
    ],
    ids=["unfiltered aggregate", "or inside filter", "one filter of two", "raw column", "having unfiltered",
         "window over unfiltered", "no aggregate", "other table's columns", "filter in a comment"],
)
def test_a_filter_clause_counts_only_when_no_unfiltered_row_reaches_the_output(gateway, evidence):
    client, _, _ = gateway()
    decision = client.post("/policy/evaluate", json=shift(evidence_sql=evidence), headers=AGENT).json()
    assert decision["decision"] == "ESCALATE", decision["reasons"]
    assert any("deal_stg_cd = 'CLOSED_WON'" in r or "attr_mdl_cd = 'LAST_TOUCH'" in r for r in decision["reasons"])


def test_a_certified_action_must_say_what_its_evidence_reads(gateway):
    client, _, _ = gateway(policy_text=POLICY.replace(", reads: [mktg_gold.fct_crm_conv]", ""))
    decision = client.post("/policy/evaluate", json=shift(), headers=AGENT).json()
    assert decision["decision"] == "DENY" and "evidence.reads" in decision["reasons"][0]


# -- what a proposal may carry ------------------------------------------------------------
@pytest.mark.parametrize(
    "target", ["cmp-1005", "\uff23\uff2d\uff30-1005", "CMP-1005\u200b", " CMP-1005 "],
    ids=["other case", "full-width letters", "zero-width space", "padded"],
)
def test_a_shift_to_the_same_campaign_written_differently_is_denied(gateway, target):
    client, _, _ = gateway()
    assert propose(client, target_campaign=target)["decision"] == "DENY"


@pytest.mark.parametrize(
    "again, fragment",
    [("cmp-1001", "Already decided"), ("\uff23\uff2d\uff30-1001", "Already decided"),
     ("CMP-1001\u200b", "no invisible characters"), ("CMP\u200d-1001", "no invisible characters")],
    ids=["other case", "full-width letters", "zero-width space", "zero-width joiner"],
)
def test_a_repeat_is_recognised_however_the_target_is_written(gateway, again, fragment):
    client, _, _ = gateway()
    first = propose(client)
    client.post(f"/decisions/{first['decision_id']}/outcome", json={"status": "executed"}, headers=AGENT)
    second = propose(client, target_campaign=again)
    assert second["decision"] == "DENY" and fragment in second["reasons"][0], second["reasons"]


def test_a_repeat_is_recognised_when_the_target_is_an_email_address(gateway, tmp_path):
    """The ledger stores addresses redacted, so repeats are matched on keyed fingerprints."""
    policy = POLICY + """
  nudge_owner:
    allowed_roles: [marketing_agent]
    approver_roles: [marketing_ops_approver]
    fields: {owner: {type: string}}
    duplicate: {same: [owner], within_hours: 24}
    evidence: {required: false, certified: false}
"""
    client, _, _ = gateway(policy_text=policy)
    nudge = lambda c, who: c.post(  # noqa: E731
        "/policy/evaluate", json={"action": "nudge_owner", "params": {"owner": who}}, headers=AGENT).json()
    assert nudge(client, "jane.doe@northfield.example")["decision"] == "AUTO_EXECUTE"
    assert nudge(client, "Jane.Doe@northfield.example")["decision"] == "DENY"
    assert nudge(client, "sam.lee@northfield.example")["decision"] == "AUTO_EXECUTE"
    assert "northfield" not in (tmp_path / "decisions.jsonl").read_text()
    assert all("keys" not in d for d in client.get("/decisions", headers=AGENT).json()["decisions"])
    restarted, _, _ = gateway(policy_text=policy)
    assert nudge(restarted, "jane.doe@northfield.example")["decision"] == "DENY"


def test_undeclared_fields_are_refused_and_never_recorded(gateway, tmp_path):
    client, _, audit = gateway()
    decision = propose(client, execute_also="CMP-9999 entire budget")
    assert decision["decision"] == "DENY" and decision["reasons"][0].startswith("Undeclared field(s): execute_also.")
    assert "CMP-9999" not in (tmp_path / "decisions.jsonl").read_text() and "CMP-9999" not in audit.read_text()


def test_proposals_are_bounded_in_size_and_number(gateway):
    client, _, _ = gateway(max_proposals=3)
    assert propose(client, rationale="x" * 5000)["decision"] == "DENY"
    huge = b'{"action": "campaign_budget_shift", "params": {"rationale": "' + b"y" * 300_000 + b'"}}'
    too_big = client.post("/policy/evaluate", content=huge, headers={**AGENT, "content-type": "application/json"})
    assert too_big.status_code == 413 and too_big.json()["error"] == "too_large"
    assert propose(client)["decision"] == "AUTO_EXECUTE"
    propose(client, target_campaign="CMP-1002")
    refused = client.post("/policy/evaluate", json=shift(target_campaign="CMP-1003"), headers=AGENT)
    assert refused.status_code == 429 and refused.json()["error"] == "proposal_budget_exceeded"
    assert client.post("/policy/evaluate", json=shift(), headers=OTHER_AGENT).json()["decision"] == "AUTO_EXECUTE"


def test_a_number_too_large_for_a_float_is_denied_and_recorded(gateway, tmp_path):
    client, _, _ = gateway()
    decision = propose(client, shift_amount_usd=10**400)
    assert decision["decision"] == "DENY" and "shift_amount_usd must be a positive number" in decision["reasons"][0]
    assert decision["decision_id"] in (tmp_path / "decisions.jsonl").read_text()


def test_a_proposal_the_engine_cannot_decide_is_refused_and_audited(gateway, tmp_path):
    client, _, audit = gateway()

    def broken(*args, **kwargs):
        raise RuntimeError("bug")

    client.app.state.policy.evaluate = broken
    response = client.post("/policy/evaluate", json=shift(), headers=AGENT)
    assert response.status_code == 500 and response.json()["error"] == "policy_error"
    assert '"reason":"policy_error"' in audit.read_text()
    assert not (tmp_path / "decisions.jsonl").exists() or "AUTO_EXECUTE" not in (tmp_path / "decisions.jsonl").read_text()


# -- declared actions: shape, shadow mode, scenarios ------------------------------------
def test_a_new_action_needs_only_yaml(gateway):
    """An action the engine has never heard of is governed by declaring it."""
    policy = POLICY + """
  queue_nudge:
    allowed_roles: [marketing_agent]
    approver_roles: [marketing_ops_approver]
    fields:
      queue: {type: string}
      open_items: {type: number, min: 0}
    auto_execute:
      - {field: open_items, max: 5}
    daily_count: {max: 2}
    evidence: {required: false, certified: false}
"""
    client, _, _ = gateway(policy_text=policy)
    nudge = lambda n: client.post(  # noqa: E731
        "/policy/evaluate", json={"action": "queue_nudge", "params": {"queue": "IDP", "open_items": n}}, headers=AGENT
    ).json()
    assert nudge(3)["decision"] == "AUTO_EXECUTE"
    big = nudge(11)
    assert big["decision"] == "ESCALATE" and "open_items is 11; the autonomous limit is 5." in big["reasons"]
    assert nudge(1)["decision"] == "AUTO_EXECUTE"
    third = nudge(1)
    assert third["decision"] == "ESCALATE" and "daily limit is 2" in third["reasons"][0]
    assert nudge("many")["reasons"] == ["open_items must be a non-negative number."]


def test_shadow_mode_sends_everything_to_a_human_and_records_what_would_have_run(gateway):
    client, _, _ = gateway(policy_text=POLICY.replace("    escalate_to: approvers", "    escalate_to: approvers\n    mode: shadow"))
    inside = client.post("/policy/evaluate", json=shift(), headers=AGENT).json()
    assert inside["decision"] == "ESCALATE" and inside["would_have"] == "AUTO_EXECUTE" and inside["mode"] == "shadow"
    assert "Shadow mode" in inside["reasons"][0]
    outside = client.post("/policy/evaluate", json=shift(confidence_score=0.5, target_campaign="CMP-1002"), headers=AGENT).json()
    assert outside["decision"] == "ESCALATE" and outside["would_have"] == "ESCALATE"
    # Nothing in shadow mode may be carried out without a human.
    assert client.post(f"/decisions/{inside['decision_id']}/outcome", json={"status": "executed"}, headers=AGENT).status_code == 409


@pytest.mark.parametrize(
    "broken, complaint",
    [
        ("    approver_roles: [marketing_ops_approver]", "approver_roles"),
        ("    approver_roles: [marketing_ops_approver]|    approver_roles: [marketing_agent]", "both propose and approve"),
        ("      - field: shift_amount_usd\n        max: 5000|      - field: no_such_field\n        max: 5000", "undeclared field"),
        ("      shift_amount_usd: {type: number, min_exclusive: 0}|      shift_amount_usd: {type: money}", "needs a type"),
        ("      within_hours: 24|      within_hours: 0", "'duplicate' needs"),
        ("      same: [source_campaign, target_campaign]|      same: [source_campaign, touches_pii_segment]", "not a declared required field"),
        ("      rationale: {type: string}|      rationale: {type: string, max_length: -1}", "max_length"),
        ("      rationale: {type: string}|      rationale: {type: string}\n      evidence_sql: {type: string}", "is not a field"),
    ],
)
def test_a_malformed_policy_denies_instead_of_guessing(gateway, broken, complaint):
    old, _, new = broken.partition("|")
    assert old in POLICY
    client, _, _ = gateway(policy_text=POLICY.replace(old, new))
    decision = client.post("/policy/evaluate", json=shift(), headers=AGENT).json()
    assert decision["decision"] == "DENY" and "malformed" in decision["reasons"][0] and complaint in decision["reasons"][0]


def test_policy_scenarios_pass_and_cover_every_bound(tmp_path):
    results = run_scenarios(str(write_policy(tmp_path)))
    assert results and all(r["ok"] for r in results), [r for r in results if not r["ok"]]


def test_a_bound_no_scenario_trips_fails_verification(tmp_path):
    untested = POLICY.replace("      - {name: unsure, change: {confidence_score: 0.5}, expect: ESCALATE}\n", "")
    failed = [r for r in run_scenarios(str(write_policy(tmp_path, untested))) if not r["ok"]]
    assert [r["name"] for r in failed] == ["coverage: auto_execute[2] confidence_score min"]


def test_a_scenario_with_the_wrong_expectation_fails_verification(tmp_path):
    wrong = POLICY.replace("expect: ESCALATE, reason: autonomous cap", "expect: AUTO_EXECUTE")
    failed = [r for r in run_scenarios(str(write_policy(tmp_path, wrong))) if not r["ok"]]
    assert len(failed) == 1 and failed[0]["name"] == "over the cap" and "expected AUTO_EXECUTE" in failed[0]["detail"]


# -- decision ledger: approvals and outcomes --------------------------------------------
def propose(client, **overrides) -> dict:
    return client.post("/policy/evaluate", json=shift(**overrides), headers=AGENT).json()


def test_an_escalation_waits_for_an_approver_then_may_be_carried_out(gateway):
    client, _, audit = gateway()
    escalated = propose(client, shift_amount_usd=9000.0)
    did = escalated["decision_id"]
    assert client.get(f"/decisions/{did}", headers=AGENT).json()["status"] == "pending"
    # Not yet approved: the agent may not report it as done.
    assert client.post(f"/decisions/{did}/outcome", json={"status": "executed"}, headers=AGENT).status_code == 409

    queue = client.get("/decisions?status=pending", headers=APPROVER).json()["decisions"]
    assert [d["decision_id"] for d in queue] == [did] and queue[0]["params"]["shift_amount_usd"] == 9000.0
    approved = client.post(f"/decisions/{did}/resolve", json={"verdict": "approve", "note": "ok for Q4"}, headers=APPROVER)
    assert approved.status_code == 200 and approved.json()["status"] == "approved" and approved.json()["executable"] is True
    assert approved.json()["resolution"]["by"] == "ops.approver@example.com"

    done = client.post(f"/decisions/{did}/outcome", json={"status": "executed", "detail": "moved"}, headers=AGENT)
    assert done.status_code == 200 and done.json()["status"] == "executed" and done.json()["executable"] is False
    # Once only.
    assert client.post(f"/decisions/{did}/outcome", json={"status": "executed"}, headers=AGENT).status_code == 409
    assert client.post(f"/decisions/{did}/resolve", json={"verdict": "reject"}, headers=APPROVER).status_code == 409
    assert audit.read_text().count(did) == 3


def test_a_rejected_escalation_can_never_be_carried_out(gateway):
    client, _, _ = gateway()
    did = propose(client, shift_amount_usd=9000.0)["decision_id"]
    assert client.post(f"/decisions/{did}/resolve", json={"verdict": "reject", "note": "no"}, headers=APPROVER).json()["status"] == "rejected"
    refused = client.post(f"/decisions/{did}/outcome", json={"status": "executed"}, headers=AGENT)
    assert refused.status_code == 409 and refused.json()["error"] == "not_executable"


def test_an_auto_executed_action_reports_its_outcome_without_approval(gateway):
    client, _, _ = gateway()
    did = propose(client)["decision_id"]
    assert client.get(f"/decisions/{did}", headers=AGENT).json()["status"] == "authorised"
    assert client.post(f"/decisions/{did}/resolve", json={"verdict": "approve"}, headers=APPROVER).json()["error"] == "not_escalated"
    assert client.post(f"/decisions/{did}/outcome", json={"status": "failed", "detail": "api down"}, headers=AGENT).json()["status"] == "failed"


def test_agents_cannot_approve_and_nobody_approves_their_own_proposal(gateway):
    client, _, _ = gateway()
    did = propose(client, shift_amount_usd=9000.0)["decision_id"]
    for headers, error in ((AGENT, "not_an_approver"), (OTHER_AGENT, "not_an_approver"), (ANA, "not_an_approver")):
        refused = client.post(f"/decisions/{did}/resolve", json={"verdict": "approve"}, headers=headers)
        assert refused.status_code == 403 and refused.json()["error"] == error
    assert client.post(f"/decisions/{did}/resolve", json={"verdict": "approve"}).status_code == 401
    assert client.post(f"/decisions/{did}/resolve", json={"verdict": "maybe"}, headers=APPROVER).status_code == 400
    assert client.get(f"/decisions/{did}", headers=AGENT).json()["status"] == "pending"


def test_one_identity_holding_both_roles_still_cannot_approve_its_own_proposal(gateway, tmp_path):
    client, _, _ = gateway()
    did = propose(client, shift_amount_usd=9000.0)["decision_id"]
    # The same person is later given the approver role: the proposal is still theirs.
    (tmp_path / "registry.json").write_text(json.dumps({
        token_fingerprint(APPROVER_TOKEN): {"identity": "marketing.agent@example.com", "role": "marketing_ops_approver"},
    }), encoding="utf-8")
    both = {"x-api-key": APPROVER_TOKEN, "x-auto-ontology-user-id": "marketing.agent@example.com"}
    refused = client.post(f"/decisions/{did}/resolve", json={"verdict": "approve"}, headers=both)
    assert refused.status_code == 403 and refused.json()["error"] == "self_approval"


OLGA = {"authorization": "Bearer oauth-olga", "x-auto-ontology-user-id": "olga.ops@example.com"}
ROGUE = {"authorization": "Bearer oauth-rogue", "x-auto-ontology-user-id": "rogue@example.com"}


def test_a_signed_in_approver_named_in_the_contracts_rules_without_an_api_token(gateway, tmp_path):
    client, _, audit = gateway()
    did = propose(client, shift_amount_usd=9000.0)["decision_id"]
    # Signed in (OAuth or single sign-on through Auto Ontology), listed by e-mail as an approver.
    queue = client.get("/decisions?status=pending", headers=OLGA).json()["decisions"]
    assert [d["decision_id"] for d in queue] == [did]
    assert "auto_execute" in client.get("/policy", headers=OLGA).json()["actions"]["campaign_budget_shift"]
    ruled = client.post(f"/decisions/{did}/resolve", json={"verdict": "approve", "note": "fine"}, headers=OLGA)
    assert ruled.status_code == 200 and ruled.json()["resolution"]["by"] == "Olga.Ops@example.com"
    assert '"role":"marketing_ops_approver"' in audit.read_text() and "Olga.Ops@example.com" in audit.read_text()
    assert client.post(f"/decisions/{did}/outcome", json={"status": "executed"}, headers=AGENT).status_code == 200


def test_signing_in_never_grants_a_role_that_proposes(gateway):
    client, _, _ = gateway()
    did = propose(client, shift_amount_usd=9000.0)["decision_id"]
    # Listed with an agent's role: ignored, so neither an agent nor an approver.
    made = client.post("/policy/evaluate", json=shift(), headers=ROGUE).json()
    assert made["decision"] == "DENY" and "Role 'interactive' may not propose" in made["reasons"][0]
    refused = client.post(f"/decisions/{did}/resolve", json={"verdict": "approve"}, headers=ROGUE)
    assert refused.status_code == 403 and refused.json()["error"] == "not_an_approver"
    # Not listed at all: an ordinary signed-in user.
    assert client.post(f"/decisions/{did}/resolve", json={"verdict": "approve"}, headers=ANA).json()["error"] == "not_an_approver"


def test_an_unreadable_sign_in_roles_file_grants_nothing(gateway, tmp_path):
    (tmp_path / "people.json").write_text("{not json", encoding="utf-8")
    client, _, _ = gateway()
    did = propose(client, shift_amount_usd=9000.0)["decision_id"]
    refused = client.post(f"/decisions/{did}/resolve", json={"verdict": "approve"}, headers=OLGA)
    assert refused.status_code == 403 and refused.json()["error"] == "not_an_approver"


def test_decisions_are_visible_only_to_their_proposer_and_approvers(gateway):
    client, _, _ = gateway()
    did = propose(client, shift_amount_usd=9000.0)["decision_id"]
    assert client.get("/decisions", headers=OTHER_AGENT).json()["decisions"] == []
    assert client.get(f"/decisions/{did}", headers=OTHER_AGENT).status_code == 403
    assert client.get(f"/decisions/{did}", headers=ANA).status_code == 403
    assert client.post(f"/decisions/{did}/outcome", json={"status": "executed"}, headers=OTHER_AGENT).status_code == 403
    assert client.get("/decisions/no-such-id", headers=AGENT).status_code == 404
    assert client.get("/decisions").status_code == 401


def test_the_ledger_survives_a_restart_and_masks_addresses(gateway, tmp_path):
    client, _, _ = gateway()
    did = propose(client, shift_amount_usd=9000.0, rationale="asked by jane.doe@northfield.example")["decision_id"]
    client.post(f"/decisions/{did}/resolve", json={"verdict": "approve", "note": "cc sam@meridian.example"}, headers=APPROVER)
    text = (tmp_path / "decisions.jsonl").read_text()
    assert "northfield.example" not in text and "meridian.example" not in text and AGENT_TOKEN not in text
    restarted, _, _ = gateway()
    assert restarted.get(f"/decisions/{did}", headers=AGENT).json()["status"] == "approved"


# -- earned autonomy: scorecard and replay ----------------------------------------------
def test_scorecard_and_replay_show_what_a_wider_bound_would_have_done(gateway, tmp_path):
    client, _, _ = gateway()
    propose(client)                                                          # runs alone
    approved = propose(client, shift_amount_usd=7000.0, target_campaign="CMP-1002")["decision_id"]   # over the cap; a human approves
    rejected = propose(client, shift_amount_usd=7500.0, target_campaign="CMP-1003")["decision_id"]   # over the cap; a human rejects
    unsure = propose(client, confidence_score=0.5, target_campaign="CMP-1004")["decision_id"]        # stays escalated under any cap
    propose(client, shift_amount_usd=-1.0, target_campaign="CMP-1006")       # denied
    client.post(f"/decisions/{approved}/resolve", json={"verdict": "approve"}, headers=APPROVER)
    client.post(f"/decisions/{rejected}/resolve", json={"verdict": "reject"}, headers=APPROVER)
    client.post(f"/decisions/{approved}/outcome", json={"status": "executed"}, headers=AGENT)

    records = list(load(tmp_path / "decisions.jsonl").values())
    card = scorecard(records)["campaign_budget_shift"]
    assert (card["proposed"], card["auto_executed"], card["escalated"], card["denied"]) == (5, 1, 3, 1)
    assert (card["approved"], card["rejected"], card["pending"], card["executed"]) == (1, 1, 1, 1)
    assert card["approval_rate"] == 0.5

    # Candidate: raise the per-action cap to $8,000 and the daily total to $50,000.
    candidate = write_policy(tmp_path, POLICY.replace("max: 5000", "max: 8000").replace("max: 8000\n      message: \"Would", "max: 50000\n      message: \"Would"), "candidate")
    result = replay(records, str(candidate))["campaign_budget_shift"]
    widened = result["newly_autonomous"]
    assert (result["replayed"], result["unchanged"], widened["count"]) == (5, 3, 2)
    assert (widened["approved"], widened["rejected"], widened["rejected_ids"]) == (1, 1, [rejected])
    assert unsure not in widened["rejected_ids"] and result["newly_escalated"] == 0

    # Replaying the policy that produced the record changes nothing.
    same = replay(records, str(tmp_path / "policies"))["campaign_budget_shift"]
    assert same["unchanged"] == 5


# -- repeats: the same action on the same thing is decided once ----------------------------
def test_an_action_already_carried_out_is_not_carried_out_again(gateway, tmp_path):
    client, _, audit = gateway()
    first = propose(client)
    assert first["decision"] == "AUTO_EXECUTE" and first["repeat_of"] is None
    client.post(f"/decisions/{first['decision_id']}/outcome", json={"status": "executed"}, headers=AGENT)
    # The next run sees a slightly different number and proposes the same shift again.
    again = propose(client, shift_amount_usd=2999.97)
    assert again["decision"] == "DENY" and again["repeat_of"] == first["decision_id"]
    assert "Already decided" in again["reasons"][0] and "was carried out at" in again["reasons"][0]
    assert again["decision_id"] != first["decision_id"]
    assert client.post(f"/decisions/{again['decision_id']}/outcome", json={"status": "executed"}, headers=AGENT).status_code == 409
    assert f'"repeat_of":"{first["decision_id"]}"' in audit.read_text().replace(" ", "")
    # A different pair of campaigns is a different action; so is another agent's proposal.
    assert propose(client, target_campaign="CMP-1002")["decision"] == "AUTO_EXECUTE"
    assert client.post("/policy/evaluate", json=shift(), headers=OTHER_AGENT).json()["decision"] == "AUTO_EXECUTE"
    # The ledger is the memory, so a restarted gateway still knows.
    restarted, _, _ = gateway()
    assert propose(restarted)["decision"] == "DENY"
    card = scorecard(load(tmp_path / "decisions.jsonl").values())["campaign_budget_shift"]
    assert (card["proposed"], card["auto_executed"], card["denied"], card["repeats_refused"]) == (5, 3, 2, 2)


def test_a_proposal_still_waiting_for_a_human_is_not_queued_twice(gateway):
    client, _, _ = gateway()
    first = propose(client, shift_amount_usd=9000.0)
    again = propose(client, shift_amount_usd=9100.0)
    assert again["decision"] == "ESCALATE" and again["decision_id"] == first["decision_id"] == again["repeat_of"]
    assert "No new request was raised" in again["reasons"][0]
    queue = client.get("/decisions?status=pending", headers=APPROVER).json()["decisions"]
    assert len(queue) == 1 and queue[0]["repeats"] == 1 and queue[0]["params"]["shift_amount_usd"] == 9000.0

    client.post(f"/decisions/{first['decision_id']}/resolve", json={"verdict": "approve"}, headers=APPROVER)
    waiting = propose(client, shift_amount_usd=9000.0)
    assert waiting["decision_id"] == first["decision_id"] and "waiting to be carried out" in waiting["reasons"][0]
    client.post(f"/decisions/{first['decision_id']}/outcome", json={"status": "executed"}, headers=AGENT)
    done = propose(client, shift_amount_usd=9000.0)
    assert done["decision"] == "DENY" and done["repeat_of"] == first["decision_id"]
    assert len(client.get("/decisions", headers=AGENT).json()["decisions"]) == 2


def test_a_rejected_proposal_cannot_be_asked_for_again_the_same_day(gateway):
    client, _, _ = gateway()
    first = propose(client, shift_amount_usd=9000.0)["decision_id"]
    client.post(f"/decisions/{first}/resolve", json={"verdict": "reject", "note": "not this quarter"}, headers=APPROVER)
    again = propose(client, shift_amount_usd=3000.0)     # now small enough to run alone, were it new
    assert again["decision"] == "DENY" and "was rejected by ops.approver@example.com" in again["reasons"][0]


def test_a_failed_action_may_be_retried_but_a_human_decides(gateway):
    """Only the agent says it failed, so "failed" must not buy a second unattended run."""
    client, _, _ = gateway()
    first = propose(client)["decision_id"]
    client.post(f"/decisions/{first}/outcome", json={"status": "failed", "detail": "api down"}, headers=AGENT)
    retry = propose(client)
    assert retry["decision"] == "ESCALATE" and retry["decision_id"] != first and retry["repeat_of"] is None
    assert any(r.startswith(f"Retry: decision {first[:8]}") and "was reported failed" in r for r in retry["reasons"])
    # The retry is a request of its own, which an approver can allow.
    approved = client.post(f"/decisions/{retry['decision_id']}/resolve", json={"verdict": "approve"}, headers=APPROVER)
    assert approved.json()["executable"] is True


def test_an_unanswered_restricted_data_flag_is_not_taken_as_no(gateway):
    client, _, _ = gateway()
    body = shift()
    del body["params"]["touches_pii_segment"]
    decision = client.post("/policy/evaluate", json=body, headers=AGENT).json()
    assert decision["decision"] == "ESCALATE" and "touches_pii_segment was not supplied" in decision["reasons"][0]


def test_an_action_defined_in_two_files_is_refused(gateway, tmp_path):
    client, _, _ = gateway()
    (tmp_path / "policies" / "zz-other.yaml").write_text(POLICY.replace("max: 5000", "max: 500000"), encoding="utf-8")
    decision = propose(client)
    assert decision["decision"] == "DENY" and "defined in both marketing.yaml and zz-other.yaml" in decision["reasons"][0]


VERIFIED = POLICY.replace(
    "      source_budget_usd: {type: number, min_exclusive: 0}",
    "      source_budget_usd:\n        type: number\n        min_exclusive: 0\n        verify:\n"
    "          sql: SELECT bdgt_cap_usd FROM mktg_gold.dim_cmpgn_mstr WHERE cmpgn_id = %(source_campaign)s\n"
    "          tolerance_pct: 0.5",
)


@pytest.mark.parametrize(
    "warehouse, decision, fragment",
    [
        ({"CMP-1005": 100000.0}, "AUTO_EXECUTE", None),
        ({"CMP-1005": 100400.0}, "AUTO_EXECUTE", None),            # inside 0.5%
        ({"CMP-1005": 20000.0}, "ESCALATE", "but the warehouse has 20000.0 for source_campaign CMP-1005"),
        ({}, "ESCALATE", "The warehouse has no source_budget_usd for source_campaign CMP-1005"),
        (None, "ESCALATE", "could not be checked against the warehouse (ConnectionError)"),
    ],
    ids=["agrees", "within tolerance", "inflated by the agent", "no such campaign", "warehouse down"],
)
def test_a_verified_field_is_read_from_the_warehouse(gateway, warehouse, decision, fragment):
    asked: list[tuple] = []

    def lookup(field, sql, args):
        asked.append((field, args))
        if warehouse is None:
            raise ConnectionError("down")
        return warehouse.get(args["source_campaign"])

    client, _, _ = gateway(policy_text=VERIFIED, lookup=lookup)
    result = propose(client)
    assert result["decision"] == decision, result["reasons"]
    assert asked == [("source_budget_usd", {"source_campaign": "CMP-1005"})]
    if fragment:
        assert any(fragment in r for r in result["reasons"]), result["reasons"]


def test_a_verified_field_without_a_warehouse_goes_to_a_human(gateway):
    client, _, _ = gateway(policy_text=VERIFIED)
    result = propose(client)
    assert result["decision"] == "ESCALATE" and "no warehouse connection" in result["reasons"][0]


@pytest.mark.parametrize(
    "verify, complaint",
    [
        ("sql: SELECT 1", "must name the proposal fields"),
        ("sql: DELETE FROM t WHERE c = %(source_campaign)s", "one read-only query"),
        ("sql: SELECT 1 WHERE %(rationale_x)s = 1", "not another declared required field"),
        ("{sql: 'SELECT 1 WHERE %(source_campaign)s = 1', tolerance_pct: -1}", "tolerance_pct"),
    ],
)
def test_a_malformed_verify_rule_denies(gateway, verify, complaint):
    text = POLICY.replace("      rationale: {type: string}",
                          "      rationale: {type: string}\n      region: {type: string, verify: " + (
                              verify if verify.startswith("{") else "{" + verify.replace("sql: ", "sql: '") + "'}") + "}")
    client, _, _ = gateway(policy_text=text)
    decision = propose(client, region="NA")
    assert decision["decision"] == "DENY" and complaint in decision["reasons"][0], decision["reasons"]


def test_policy_limits_are_shown_only_to_those_who_rule_on_exceptions(gateway):
    client, _, _ = gateway()
    approver = client.get("/policy", headers=APPROVER).json()["actions"]["campaign_budget_shift"]
    assert approver["auto_execute"][0]["max"] == 5000
    agent = client.get("/policy", headers=AGENT).json()["actions"]["campaign_budget_shift"]
    assert "fields" in agent and "auto_execute" not in agent and "daily_total" not in agent and "scenarios" not in agent
    assert client.get("/policy", headers=ANA).json()["actions"] == {}


def test_replay_keeps_what_the_warehouse_said(gateway, tmp_path):
    client, _, _ = gateway(policy_text=VERIFIED, lookup=lambda f, s, a: 20000.0)
    assert propose(client)["decision"] == "ESCALATE"
    records = list(load(tmp_path / "decisions.jsonl").values())
    again = replay(records, str(write_policy(tmp_path, VERIFIED, "same")))["campaign_budget_shift"]
    assert again["unchanged"] == 1


def test_a_repeat_stops_counting_once_its_window_has_passed(tmp_path):
    engine = PolicyEngine(str(write_policy(tmp_path)))
    who, params, start = "a@example.com", shift()["params"], 1_800_000_000.0
    record = {"decision_id": "first", "ts": stamp(start), "proposed_by": who, "action": "campaign_budget_shift",
              "params": params, "decision": "AUTO_EXECUTE"}
    decide = lambda hours, earlier: engine.evaluate(  # noqa: E731
        who, "marketing_agent", "campaign_budget_shift", params, start + hours * 3600, earlier)
    assert decide(23, [record]).decision == "DENY"
    assert decide(25, [record]).decision == "AUTO_EXECUTE"
    # A request nobody has ruled on stays open however long it waits.
    waiting = {**record, "decision": "ESCALATE"}
    assert decide(72, [waiting]).repeat_of == "first"
    # A ruling counts from when it was made, not from when the proposal was.
    rejected = {**waiting, "resolution": {"verdict": "rejected", "by": "b@example.com", "ts": stamp(start + 20 * 3600)}}
    assert decide(40, [rejected]).decision == "DENY" and decide(45, [rejected]).decision == "AUTO_EXECUTE"
    # Without the earlier decisions nothing can be recognised.
    assert decide(1, []).decision == "AUTO_EXECUTE"


def test_an_action_without_a_duplicate_rule_fails_verification(tmp_path):
    bare = POLICY.replace("    duplicate:\n      same: [source_campaign, target_campaign]\n      within_hours: 24\n", "")
    bare = bare.replace("      - {name: twice, repeat: 2, expect: DENY, reason: Already decided}\n", "")
    assert bare.count("duplicate") == 0 and "twice" not in bare
    failed = [r for r in run_scenarios(str(write_policy(tmp_path, bare))) if not r["ok"]]
    assert [r["name"] for r in failed] == ["duplicate"]


def test_replay_shows_what_recognising_repeats_would_have_refused(gateway, tmp_path):
    """A record made before the rule existed: the same shift ran twice. Replay the rule against it."""
    before = POLICY.replace("    duplicate:\n      same: [source_campaign, target_campaign]\n      within_hours: 24\n", "")
    client, _, _ = gateway(policy_text=before)
    assert propose(client)["decision"] == "AUTO_EXECUTE" and propose(client)["decision"] == "AUTO_EXECUTE"
    records = list(load(tmp_path / "decisions.jsonl").values())
    with_rule = replay(records, str(write_policy(tmp_path, POLICY, "with-rule")))["campaign_budget_shift"]
    assert (with_rule["replayed"], with_rule["unchanged"], with_rule["newly_refused"]) == (2, 1, 1)


def test_replay_reports_a_tightened_bound(tmp_path):
    engine = PolicyEngine(str(write_policy(tmp_path)))
    decision = engine.evaluate("a@example.com", "marketing_agent", "campaign_budget_shift", shift()["params"])
    record = {"decision_id": decision.decision_id, "ts": "2026-01-05T10:00:00Z", "proposed_by": "a@example.com",
              "role": "marketing_agent", "action": decision.action, "params": shift()["params"],
              "decision": decision.decision, "would_have": decision.would_have}
    tighter = write_policy(tmp_path, POLICY.replace("max: 5000", "max: 1000"), "tighter")
    assert replay([record], str(tighter))["campaign_budget_shift"]["newly_escalated"] == 1


# -- tracing and metrics ---------------------------------------------------------
TRACE_ID = "4bf92f3577b34da6a3ce929d0e0e4736"
TRACEPARENT = {"traceparent": f"00-{TRACE_ID}-00f067aa0ba902b7-01"}


def recorded_telemetry():
    from opentelemetry.sdk.metrics import MeterProvider
    from opentelemetry.sdk.metrics.export import InMemoryMetricReader
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    from telemetry import Telemetry

    spans, reader = InMemorySpanExporter(), InMemoryMetricReader()
    tracer_provider = TracerProvider()
    tracer_provider.add_span_processor(SimpleSpanProcessor(spans))
    return Telemetry(tracer_provider, MeterProvider(metric_readers=[reader])), spans, reader


def counted(reader, name: str) -> dict[tuple, int]:
    totals: dict[tuple, int] = {}
    for resource in reader.get_metrics_data().resource_metrics:
        for scope in resource.scope_metrics:
            for metric in scope.metrics:
                if metric.name == name:
                    for point in metric.data.data_points:
                        totals[tuple(sorted(point.attributes.items()))] = point.value
    return totals


def test_telemetry_is_off_unless_an_endpoint_is_configured():
    from telemetry import configured

    assert not configured({})
    assert configured({"OTEL_EXPORTER_OTLP_ENDPOINT": "http://collector:4318"})
    assert configured({"OTEL_EXPORTER_OTLP_TRACES_ENDPOINT": "http://collector:4318/v1/traces"})
    assert not configured({"OTEL_EXPORTER_OTLP_ENDPOINT": "http://collector:4318", "OTEL_SDK_DISABLED": "true"})


def test_a_callers_trace_id_reaches_the_audit_line_with_export_off(gateway):
    client, _, audit = gateway()
    response = client.post("/policy/evaluate", json=shift(), headers={**AGENT, **TRACEPARENT})
    assert response.headers["x-aoa-trace-id"] == TRACE_ID
    line = json.loads(audit.read_text().splitlines()[-1])
    assert line["trace_id"] == TRACE_ID and line["decision_id"] == response.json()["decision_id"]
    # Without a traceparent, or with a malformed one, no trace id is invented.
    plain = client.post("/policy/evaluate", json=shift(target_campaign="CMP-1002"),
                        headers={**AGENT, "traceparent": "00-not-a-trace-01"})
    assert "x-aoa-trace-id" not in plain.headers
    assert "trace_id" not in json.loads(audit.read_text().splitlines()[-1])


def test_a_proposal_is_traced_and_counted_without_its_parameters(gateway):
    telemetry, spans, reader = recorded_telemetry()
    client, _, _ = gateway(telemetry=telemetry)
    decision = client.post("/policy/evaluate", json=shift(), headers={**AGENT, **TRACEPARENT}).json()
    finished = {s.name: s for s in spans.get_finished_spans()}
    server = finished["POST /policy/evaluate"]
    assert format(server.context.trace_id, "032x") == TRACE_ID
    assert server.attributes["enduser.id"] == "marketing.agent@example.com"
    assert server.attributes["enduser.role"] == "marketing_agent"
    assert server.attributes["aoa.decision"] == "AUTO_EXECUTE"
    assert server.attributes["aoa.decision_id"] == decision["decision_id"]
    assert finished["policy.decide"].parent.span_id == server.context.span_id
    # Nothing the agent proposed, and no credential, is exported.
    exported = json.dumps({k: list(v) if isinstance(v, tuple) else v for s in finished.values() for k, v in s.attributes.items()})
    assert "CMP-1005" not in exported and "fct_crm_conv" not in exported and AGENT_TOKEN not in exported
    proposals = counted(reader, "aoa.gateway.proposals")
    assert proposals == {(("aoa.action", "campaign_budget_shift"), ("aoa.decision", "AUTO_EXECUTE"), ("aoa.mode", "enforce")): 1}


def test_refusals_are_counted_by_reason(gateway):
    telemetry, spans, reader = recorded_telemetry()
    client, _, _ = gateway(telemetry=telemetry)
    assert client.post("/policy/evaluate", json=shift()).status_code == 401
    refusals = counted(reader, "aoa.gateway.refusals")
    assert sum(refusals.values()) == 1 and all(dict(k)["aoa.route"] == "/policy/evaluate" for k in refusals)
    requests = counted(reader, "aoa.gateway.requests")
    assert any(dict(k)["http.response.status_code"] == 401 for k in requests)


def test_upstream_sees_the_gateways_span_as_parent(gateway):
    telemetry, spans, _ = recorded_telemetry()
    client, upstream, _ = gateway(telemetry=telemetry)
    assert client.post("/api/chat/completions", json={"question": "q"}, headers={**AGENT, **TRACEPARENT}).status_code == 200
    sent = upstream.forwarded[-1].headers["traceparent"]
    outgoing = next(s for s in spans.get_finished_spans() if s.name == "upstream")
    assert sent == f"00-{TRACE_ID}-{outgoing.context.span_id:016x}-01"


# -- answers compared with certified results ---------------------------------------
RAMP_PACK = """
metrics:
  - name: Spend Ramp
    sql: SELECT cmpgn_id, roas_prior FROM mktg_gold.fct_ad_spnd_dly
"""
POLICY_ANSWERS = POLICY.replace(
    "    evidence: {required: true, certified: true, reads: [mktg_gold.fct_crm_conv]}\n",
    """    evidence:
      required: true
      certified: true
      reads: [mktg_gold.fct_crm_conv]
      answers:
        metrics:
          Spend Ramp: {cmpgn_id: source_campaign}
    escalation:
      expires_after_hours: 48
      approvals:
        - {field: shift_amount_usd, above: 20000, required: 2}
""",
)
TRUE_RAMP = [{"cmpgn_id": "CMP-1005", "roas_prior": 4.05}, {"cmpgn_id": "CMP-1016", "roas_prior": 2.5}]


def ramp_answer(rows: list[dict]) -> dict:
    """An answer as upstream streams it: SQL, and rows as one JSON text per result set."""
    return {"sql_code": CERTIFIED_EVIDENCE, "sql_response_from_db": [json.dumps(rows)]}


def answered(client, upstream, rows: list[dict], headers: dict = AGENT) -> str:
    upstream.answer = ramp_answer(rows)
    response = client.post("/api/chat/completions", json={"question": "which campaigns ramped?"}, headers=headers)
    assert response.status_code == 200
    response.read()
    return response.headers["x-aoa-answer-id"]


def answers_gateway(gateway, certified_rows=TRUE_RAMP, **overrides):
    seen: list[str] = []

    def certify(metric: str, sql: str):
        seen.append(metric)
        return certified_rows

    client, upstream, audit = gateway(policy_text=overrides.pop("policy_text", POLICY_ANSWERS), pack_metrics=RAMP_PACK,
                                      certify=certify, **overrides)
    return client, upstream, audit, seen


def test_a_proposal_resting_on_an_answer_that_agrees_with_the_certified_metric_runs(gateway):
    client, upstream, _, compared = answers_gateway(gateway)
    answer = answered(client, upstream, [{"CMPGN_ID": "CMP-1005", "ROAS_PRIOR": 4.05}, {"cmpgn_id": "CMP-1016", "roas_prior": "2.5"}])
    decision = client.post("/policy/evaluate", json=shift(evidence_answers={"Spend Ramp": answer}), headers=AGENT).json()
    assert decision["decision"] == "AUTO_EXECUTE", decision["reasons"]
    assert compared == ["Spend Ramp"]
    # The citation is kept on record with the proposal.
    record = client.get(f"/decisions/{decision['decision_id']}", headers=AGENT).json()
    assert record["params"]["evidence_answers"] == {"Spend Ramp": answer}


def test_an_answer_whose_figures_differ_from_the_certified_metric_goes_to_a_human(gateway):
    client, upstream, _, _ = answers_gateway(gateway)
    # The model redefined the prior period: another ROAS, and a campaign left out.
    answer = answered(client, upstream, [{"cmpgn_id": "CMP-1005", "roas_prior": 2.26}])
    decision = client.post("/policy/evaluate", json=shift(evidence_answers={"Spend Ramp": answer}), headers=AGENT).json()
    assert decision["decision"] == "ESCALATE"
    reason = next(r for r in decision["reasons"] if "certified metric" in r)
    assert "roas_prior for CMP-1005 is 2.26, certified 4.05" in reason and "it leaves out CMP-1016" in reason


def test_a_proposal_must_rest_on_an_answer_the_gateway_gave_this_agent(gateway):
    client, upstream, _, _ = answers_gateway(gateway)
    theirs = answered(client, upstream, TRUE_RAMP, headers=OTHER_AGENT)
    for target, cited, fragment in (
        ("CMP-1001", {"Spend Ramp": theirs}, "was not given to this agent"),        # another agent's answer
        ("CMP-1002", {"Spend Ramp": "0123456789abcdef"}, "was not given to this agent"),  # an answer nobody gave
        ("CMP-1003", {}, "cites no answer to a certified metric"),
        ("CMP-1004", {"Some Other Metric": theirs}, "cites no answer to a certified metric"),
    ):
        proposal = shift(target_campaign=target, evidence_answers=cited)
        decision = client.post("/policy/evaluate", json=proposal, headers=AGENT).json()
        assert decision["decision"] == "ESCALATE" and any(fragment in r for r in decision["reasons"]), (cited, decision)
    malformed = client.post("/policy/evaluate", json=shift(evidence_answers=["not", "a", "mapping"]), headers=AGENT).json()
    assert malformed["decision"] == "DENY" and "evidence_answers" in malformed["reasons"][0]


def test_an_answer_without_a_row_for_the_target_does_not_support_the_proposal(gateway):
    client, upstream, _, _ = answers_gateway(gateway)
    answer = answered(client, upstream, TRUE_RAMP)
    decision = client.post("/policy/evaluate", json=shift(source_campaign="CMP-1009", evidence_answers={"Spend Ramp": answer}),
                           headers=AGENT).json()
    assert decision["decision"] == "ESCALATE"
    assert any("has no row for cmpgn_id CMP-1009" in r for r in decision["reasons"])


def test_the_answers_sql_is_checked_against_the_certified_filters_too(gateway):
    client, upstream, _, _ = answers_gateway(gateway)
    upstream.answer = {"sql_code": "SELECT cmpgn_id, SUM(attr_rev_usd) FROM mktg_gold.fct_crm_conv GROUP BY 1",
                       "sql_response_from_db": [json.dumps(TRUE_RAMP)]}
    response = client.post("/api/chat/completions", json={"question": "q"}, headers=AGENT)
    response.read()
    decision = client.post("/policy/evaluate", json=shift(evidence_answers={"Spend Ramp": response.headers["x-aoa-answer-id"]}),
                           headers=AGENT).json()
    assert decision["decision"] == "ESCALATE" and any("CLOSED_WON" in r for r in decision["reasons"])
    # The agent attaching the same SQL as evidence does not repeat the reason.
    again = client.post("/policy/evaluate", json=shift(
        target_campaign="CMP-2002", evidence_sql=upstream.answer["sql_code"] + ";",
        evidence_answers={"Spend Ramp": response.headers["x-aoa-answer-id"]}), headers=AGENT).json()
    assert sum("CLOSED_WON" in r for r in again["reasons"]) == 1


def test_without_a_warehouse_an_answer_cannot_be_compared_so_a_human_decides(gateway):
    client, upstream, _ = gateway(policy_text=POLICY_ANSWERS, pack_metrics=RAMP_PACK)
    answer = answered(client, upstream, TRUE_RAMP)
    decision = client.post("/policy/evaluate", json=shift(evidence_answers={"Spend Ramp": answer}), headers=AGENT).json()
    assert decision["decision"] == "ESCALATE"
    assert any("no warehouse connection" in r for r in decision["reasons"])


def test_answers_are_kept_redacted_as_the_agent_received_them(gateway, tmp_path):
    client, upstream, _, _ = answers_gateway(gateway)
    answered(client, upstream, [{"cmpgn_id": "CMP-1005", "roas_prior": 4.05, "owner": "sarah.chen@meridian.example"}])
    ledger = (tmp_path / "decisions.jsonl").read_text()
    assert '"event":"answered"' in ledger and "sarah.chen" not in ledger and "[redacted-email]" in ledger


def test_the_certified_route_runs_a_pack_metric_and_keeps_it_as_an_answer(gateway):
    client, _, audit, compared = answers_gateway(gateway)
    got = client.post("/certified", json={"metric": "Spend Ramp"}, headers=AGENT)
    assert got.status_code == 200
    body = got.json()
    assert body["rows"] == TRUE_RAMP and body["answer_id"] == got.headers["x-aoa-answer-id"]
    decision = client.post("/policy/evaluate", json=shift(evidence_answers={"Spend Ramp": body["answer_id"]}), headers=AGENT).json()
    assert decision["decision"] == "AUTO_EXECUTE", decision["reasons"]
    assert client.post("/certified", json={"metric": "Nope"}, headers=AGENT).status_code == 404
    assert client.post("/certified", json={"metric": "Spend Ramp"}).status_code == 401
    assert '"metric":"Spend Ramp"' in audit.read_text()


def test_the_certified_route_needs_a_warehouse(gateway):
    client, _, _ = gateway(pack_metrics=RAMP_PACK)
    refused = client.post("/certified", json={"metric": "Spend Ramp"}, headers=AGENT)
    assert refused.status_code == 503 and refused.json()["error"] == "no_warehouse"


def test_compare_rows_matches_on_keys_and_allows_rounding():
    from policy import compare_rows

    truth = [{"cmpgn_id": "CMP-1", "roas": 4.05, "spend": 1407.76}, {"cmpgn_id": "CMP-2", "roas": 1.0, "spend": 10.0}]
    assert compare_rows([{"CMPGN_ID": "cmp-1 ", "roas": "4.0523", "spend": 1407.7612}, {"cmpgn_id": "CMP-2", "roas": 1, "spend": 10}],
                        truth, ["cmpgn_id"], 1) == []
    found = compare_rows([{"cmpgn_id": "CMP-1", "roas": 2.26, "spend": None}, {"cmpgn_id": "CMP-9", "roas": 1.0}], truth, ["cmpgn_id"], 1)
    assert found == ["roas for CMP-1 is 2.26, certified 4.05", "spend for CMP-1 is None, certified 1407.76",
                     "it leaves out CMP-2", "it lists CMP-9, which the certified metric does not"]
    # Keys alone agree with nothing: an answer must carry at least one certified figure.
    assert compare_rows([{"cmpgn_id": "CMP-1"}, {"cmpgn_id": "CMP-2"}], truth, ["cmpgn_id"], 1) == [
        "it has none of the certified figures (roas, spend)"]


# -- approvals: several approvers, expiry, notification -------------------------------
def test_a_large_escalation_needs_two_different_approvers(gateway):
    client, upstream, _, _ = answers_gateway(gateway)
    answer = answered(client, upstream, TRUE_RAMP)
    decision = client.post("/policy/evaluate", json=shift(shift_amount_usd=25000.0, evidence_answers={"Spend Ramp": answer}),
                           headers=AGENT).json()
    assert decision["decision"] == "ESCALATE" and decision["approvals_required"] == 2 and decision["expires"]
    url = f"/decisions/{decision['decision_id']}/resolve"
    first = client.post(url, json={"verdict": "approve"}, headers=APPROVER).json()
    assert first["status"] == "pending" and len(first["approvals"]) == 1 and not first["executable"]
    again = client.post(url, json={"verdict": "approve"}, headers=APPROVER)
    assert again.status_code == 409 and again.json()["error"] == "already_approved"
    second = client.post(url, json={"verdict": "approve", "note": "agreed"}, headers=OLGA).json()
    assert second["status"] == "approved" and second["executable"]
    assert [a["by"].lower() for a in second["approvals"]] == ["ops.approver@example.com", "olga.ops@example.com"]


def test_one_rejection_closes_an_escalation_that_needs_two_approvals(gateway):
    client, upstream, _, _ = answers_gateway(gateway)
    answer = answered(client, upstream, TRUE_RAMP)
    decision = client.post("/policy/evaluate", json=shift(shift_amount_usd=25000.0, evidence_answers={"Spend Ramp": answer}),
                           headers=AGENT).json()
    url = f"/decisions/{decision['decision_id']}/resolve"
    client.post(url, json={"verdict": "approve"}, headers=APPROVER)
    assert client.post(url, json={"verdict": "reject"}, headers=OLGA).json()["status"] == "rejected"


def test_an_escalation_nobody_rules_on_expires_and_is_then_decided_afresh(gateway):
    import time as clock

    client, _, _ = gateway(policy_text=POLICY.replace(
        "    duplicate:\n", "    escalation: {expires_after_hours: 0.0003}\n    duplicate:\n", 1))
    first = client.post("/policy/evaluate", json=shift(shift_amount_usd=9000.0), headers=AGENT).json()
    assert first["decision"] == "ESCALATE" and first["expires"]
    clock.sleep(2.2)
    record = client.get(f"/decisions/{first['decision_id']}", headers=APPROVER).json()
    assert record["status"] == "expired"
    late = client.post(f"/decisions/{first['decision_id']}/resolve", json={"verdict": "approve"}, headers=APPROVER)
    assert late.status_code == 409 and late.json()["error"] == "expired"
    again = client.post("/policy/evaluate", json=shift(shift_amount_usd=9000.0), headers=AGENT).json()
    assert again["decision"] == "ESCALATE" and again["decision_id"] != first["decision_id"] and not again["repeat_of"]


def test_an_escalation_is_announced_to_the_approvers(gateway, monkeypatch):
    monkeypatch.setenv("AOA_ACTION_APPROVALS_URL", "https://hooks.example/approvals")
    client, upstream, audit = gateway(policy_text=POLICY.replace(
        "    duplicate:\n",
        "    escalation:\n      notify: {connector: webhook, url: '${AOA_ACTION_APPROVALS_URL}', dry_run: false}\n    duplicate:\n", 1))
    decision = client.post("/policy/evaluate", json=shift(shift_amount_usd=9000.0), headers=AGENT).json()
    sent = [r for r in upstream.forwarded if r.url.host == "hooks.example"]
    assert len(sent) == 1 and sent[0].url.path == "/approvals"
    body = json.loads(sent[0].content)
    assert body["decision_id"] == decision["decision_id"] and f"approve {decision['decision_id'][:8]}" in body["text"]
    assert "evidence_sql" not in body and '"decision":"notified"' in audit.read_text()
    # A repeat of the same open escalation is not announced again.
    client.post("/policy/evaluate", json=shift(shift_amount_usd=9000.0), headers=AGENT)
    assert len([r for r in upstream.forwarded if r.url.host == "hooks.example"]) == 1


# -- connectors: the gateway carries the action out --------------------------------
def connector_policy(dry_run: bool) -> str:
    return POLICY.replace("    duplicate:\n", (
        "    execute:\n      connector: webhook\n      url: '${AOA_ACTION_TICKETS_URL}'\n"
        f"      secret: '${{AOA_ACTION_TICKETS_SECRET}}'\n      dry_run: {str(dry_run).lower()}\n    duplicate:\n"), 1)


def test_an_action_with_a_connector_is_carried_out_by_the_gateway_once(gateway, monkeypatch):
    import hashlib
    import hmac

    monkeypatch.setenv("AOA_ACTION_TICKETS_URL", "https://hooks.example/tickets")
    monkeypatch.setenv("AOA_ACTION_TICKETS_SECRET", "s3cret")
    client, upstream, audit = gateway(policy_text=connector_policy(dry_run=False))
    decision = client.post("/policy/evaluate", json=shift(), headers=AGENT).json()
    assert decision["decision"] == "AUTO_EXECUTE" and decision["executed_by"] == "gateway"
    url = f"/decisions/{decision['decision_id']}/execute"
    assert client.post(url, json={}, headers=OTHER_AGENT).status_code == 403
    done = client.post(url, json={}, headers=AGENT).json()
    assert done["status"] == "executed" and done["outcome"]["detail"] == "HTTP 200 from hooks.example"
    sent = [r for r in upstream.forwarded if r.url.host == "hooks.example"]
    assert len(sent) == 1
    request = sent[0]
    assert request.headers["idempotency-key"] == decision["decision_id"]
    expected = "sha256=" + hmac.new(b"s3cret", request.content, hashlib.sha256).hexdigest()
    assert request.headers["x-aoa-signature"] == expected
    body = json.loads(request.content)
    assert body["params"]["target_campaign"] == "CMP-1001" and "evidence_sql" not in body["params"]
    assert "s3cret" not in audit.read_text()
    # Once: neither a second request nor the agent's own report changes it.
    assert client.post(url, json={}, headers=AGENT).status_code == 409
    reported = client.post(f"/decisions/{decision['decision_id']}/outcome", json={"status": "executed"}, headers=AGENT)
    assert reported.status_code == 409
    assert len([r for r in upstream.forwarded if r.url.host == "hooks.example"]) == 1


def test_a_connector_that_is_refused_records_a_failure(gateway, monkeypatch):
    monkeypatch.setenv("AOA_ACTION_TICKETS_URL", "https://hooks.example/tickets")
    client, upstream, _ = gateway(policy_text=connector_policy(dry_run=False))
    upstream.hook_status = 500
    decision = client.post("/policy/evaluate", json=shift(), headers=AGENT).json()
    done = client.post(f"/decisions/{decision['decision_id']}/execute", json={}, headers=AGENT).json()
    assert done["status"] == "failed" and done["outcome"]["detail"] == "HTTP 500 from hooks.example"


def test_a_dry_run_connector_records_what_it_would_send_and_sends_nothing(gateway, monkeypatch):
    monkeypatch.setenv("AOA_ACTION_TICKETS_URL", "https://hooks.example/tickets")
    client, upstream, _ = gateway(policy_text=connector_policy(dry_run=True))
    decision = client.post("/policy/evaluate", json=shift(), headers=AGENT).json()
    done = client.post(f"/decisions/{decision['decision_id']}/execute", json={}, headers=AGENT).json()
    assert done["status"] == "executed" and done["outcome"]["detail"] == "dry run: would POST to hooks.example"
    assert not [r for r in upstream.forwarded if r.url.host == "hooks.example"]


def test_a_connector_without_an_address_is_refused_before_anything_is_dispatched(gateway, monkeypatch):
    monkeypatch.delenv("AOA_ACTION_TICKETS_URL", raising=False)
    client, _, _ = gateway(policy_text=connector_policy(dry_run=False))
    decision = client.post("/policy/evaluate", json=shift(), headers=AGENT).json()
    refused = client.post(f"/decisions/{decision['decision_id']}/execute", json={}, headers=AGENT)
    assert refused.status_code == 503 and refused.json()["error"] == "connector_not_configured"
    assert client.get(f"/decisions/{decision['decision_id']}", headers=AGENT).json()["executable"]


def test_an_action_without_a_connector_is_carried_out_by_the_agent(gateway):
    client, _, _ = gateway()
    decision = client.post("/policy/evaluate", json=shift(), headers=AGENT).json()
    assert decision["executed_by"] == "agent"
    refused = client.post(f"/decisions/{decision['decision_id']}/execute", json={}, headers=AGENT)
    assert refused.status_code == 409 and refused.json()["error"] == "agent_executes"


@pytest.mark.parametrize("fragment, problem", [
    ("    evidence: {required: true, certified: true, reads: [mktg_gold.fct_crm_conv], answers: {metrics: {}}}\n",
     "evidence.answers needs 'metrics'"),
    ("    evidence: {required: true, certified: true, reads: [mktg_gold.fct_crm_conv], answers: {metrics: {R: {cmpgn_id: nope}}}}\n",
     "refers to 'nope'"),
    ("    evidence: {required: true, certified: true, reads: [mktg_gold.fct_crm_conv]}\n"
     "    execute: {connector: webhook, url: '${AOA_DW_READER_PASSWORD}'}\n", "may only name variables starting with AOA_ACTION_"),
    ("    evidence: {required: true, certified: true, reads: [mktg_gold.fct_crm_conv]}\n"
     "    execute: {connector: carrier-pigeon, url: 'https://x.example'}\n", "needs 'connector'"),
    ("    evidence: {required: true, certified: true, reads: [mktg_gold.fct_crm_conv]}\n"
     "    escalation: {approvals: [{field: shift_amount_usd, above: 10, required: 1}]}\n", "'required' must be a whole number from 2 to 5"),
    ("    evidence: {required: true, certified: true, reads: [mktg_gold.fct_crm_conv]}\n"
     "    escalation: {expires_after_hours: -1}\n", "'expires_after_hours' must be a positive number"),
])
def test_malformed_answers_escalation_or_connector_make_the_action_unusable(tmp_path, fragment, problem):
    text = POLICY.replace("    evidence: {required: true, certified: true, reads: [mktg_gold.fct_crm_conv]}\n", fragment)
    engine = PolicyEngine(str(write_policy(tmp_path, text)))
    assert any(problem in p for p in engine.problems().get("campaign_budget_shift", [])), engine.problems()


def test_replay_keeps_what_the_answers_check_found(gateway, tmp_path):
    client, upstream, _, _ = answers_gateway(gateway)
    answer = answered(client, upstream, [{"cmpgn_id": "CMP-1005", "roas_prior": 2.26}])
    client.post("/policy/evaluate", json=shift(evidence_answers={"Spend Ramp": answer}), headers=AGENT)
    records = list(load(tmp_path / "decisions.jsonl").values())
    replayed = replay(records, str(write_policy(tmp_path, POLICY_ANSWERS, "candidate")))
    assert replayed["campaign_budget_shift"]["unchanged"] == 1


# -- the approval page -------------------------------------------------------------
OLGA_PAGE = {"x-auto-ontology-user-id": "Olga.Ops@example.com"}


def sign_in(client, upstream, token: str = "oauth-olga", **callback):
    """Go through the page's sign-in as a browser does; upstream issues ``token`` for the code."""
    login = client.get("/approvals/login", follow_redirects=False)
    assert login.status_code == 303, login.text
    query = {k: v[0] for k, v in parse_qs(urlsplit(login.headers["location"]).query).items()}
    upstream.codes["code-1"] = {"token": token, "challenge": query["code_challenge"], "client_id": query["client_id"],
                                "redirect_uri": query["redirect_uri"]}
    params = {"code": "code-1", "state": query["state"], "iss": ISSUER, **callback}
    done = client.get("/approvals/callback", params={k: v for k, v in params.items() if v is not None}, follow_redirects=False)
    return done, query, login


def test_an_approver_signs_in_on_the_approval_page_and_rules(gateway):
    client, upstream, audit = gateway()
    did = propose(client, shift_amount_usd=9000.0)["decision_id"]
    done, query, login = sign_in(client, upstream)

    # To upstream's authorization endpoint as browsers know it, with PKCE and no MCP resource.
    assert login.headers["location"].startswith(ISSUER + "/oauth2/authorize?")
    assert query["code_challenge_method"] == "S256" and "resource" not in query
    # Consent every time: it is what brings the browser back (see approvals.SignIn.start).
    assert query["prompt"] == "consent"
    assert query["redirect_uri"] == "http://localhost:8080/approvals/callback" and query["scope"] == "openid profile email"
    # Registered once, as a public client; registration and the code exchange go in-network.
    assert upstream.registered[0]["token_endpoint_auth_method"] == "none"
    assert upstream.oauth_hosts == {"ao-frontend"}
    assert done.status_code == 303 and done.headers["location"] == "/approvals"
    session = next(c for c in done.headers.get_list("set-cookie") if c.startswith("aoa_approvals_session="))
    assert "HttpOnly" in session and "Path=/approvals" in session and "SameSite=strict" in session.replace("Strict", "strict")

    me = client.get("/approvals/api/me", headers=OLGA_PAGE).json()
    assert me == {"identity": "Olga.Ops@example.com", "role": "marketing_ops_approver", "approves": ["campaign_budget_shift"]}
    waiting = client.get("/approvals/api/decisions?view=waiting", headers=OLGA_PAGE).json()["decisions"]
    assert [d["decision_id"] for d in waiting] == [did]
    ruled = client.post(f"/approvals/api/decisions/{did}/resolve", json={"verdict": "approve", "note": "fine"}, headers=OLGA_PAGE)
    assert ruled.status_code == 200 and ruled.json()["resolution"]["by"] == "Olga.Ops@example.com"
    assert client.get("/approvals/api/decisions?view=waiting", headers=OLGA_PAGE).json()["decisions"] == []
    assert [d["status"] for d in client.get("/approvals/api/decisions?view=ruled", headers=OLGA_PAGE).json()["decisions"]] == ["approved"]
    lines = [json.loads(line) for line in audit.read_text().splitlines()]
    assert any(e["route"] == "/approvals/callback" and e["decision"] == "signed_in" and e["identity"] == "Olga.Ops@example.com" for e in lines)
    assert any(e["route"] == "/approvals/api/decisions/{id}/resolve" and e["decision"] == "approved" for e in lines)
    assert "oauth-olga" not in audit.read_text()
    # The agent may now carry it out, as after any ruling.
    assert client.post(f"/decisions/{did}/outcome", json={"status": "executed"}, headers=AGENT).status_code == 200


def test_the_page_session_is_accepted_by_the_page_alone_and_only_as_declared(gateway):
    client, upstream, _ = gateway()
    did = propose(client, shift_amount_usd=9000.0)["decision_id"]
    sign_in(client, upstream)
    # The cookie is no credential anywhere else.
    cookie = {"cookie": "aoa_approvals_session=oauth-olga"}
    assert client.get("/decisions", headers={**cookie, **OLGA_PAGE}).json()["error"] == "anonymous"
    assert client.post(f"/decisions/{did}/resolve", json={"verdict": "approve"}, headers={**cookie, **OLGA_PAGE}).status_code == 401
    # The page must still declare who it acts as, truthfully, and with no second credential.
    assert client.get("/approvals/api/me").json()["error"] == "identity_header_missing"
    assert client.get("/approvals/api/me", headers={"x-auto-ontology-user-id": "ops.approver@example.com"}).status_code == 403
    assert client.get("/approvals/api/me", headers={**OLGA_PAGE, **APPROVER}).json()["error"] == "ambiguous_credential"
    # A ruling must come from the page itself, as JSON.
    elsewhere = client.post(f"/approvals/api/decisions/{did}/resolve", json={"verdict": "approve"},
                            headers={**OLGA_PAGE, "origin": "https://attacker.example"})
    assert elsewhere.status_code == 403 and elsewhere.json()["error"] == "cross_origin"
    form = client.post(f"/approvals/api/decisions/{did}/resolve", content=b"verdict=approve",
                       headers={**OLGA_PAGE, "content-type": "application/x-www-form-urlencoded"})
    assert form.status_code == 415
    same = client.post(f"/approvals/api/decisions/{did}/resolve", json={"verdict": "reject"},
                       headers={**OLGA_PAGE, "origin": "http://localhost:8080"})
    assert same.status_code == 200 and same.json()["status"] == "rejected"


@pytest.mark.parametrize("callback, error", [
    ({"state": "not-this-browsers"}, "state_mismatch"),
    ({"error": "access_denied", "code": None}, "refused"),
    ({"iss": "http://elsewhere.example/api/auth"}, "refused"),
    ({"iss": None}, "refused"),
    ({"code": "never-issued"}, "refused"),
])
def test_a_sign_in_response_that_is_not_this_browsers_is_refused(gateway, callback, error):
    client, upstream, audit = gateway()
    done, _, _ = sign_in(client, upstream, **callback)
    assert done.status_code == 303 and done.headers["location"] == f"/approvals?error={error}"
    assert not any(c.startswith("aoa_approvals_session=") for c in done.headers.get_list("set-cookie"))
    assert client.get("/approvals/api/me", headers=OLGA_PAGE).json()["error"] == "signed_out"
    assert '"decision":"deny"' in audit.read_text()


def test_a_sign_in_this_browser_did_not_start_is_refused(gateway):
    client, _, _ = gateway()
    done = client.get("/approvals/callback?code=x&state=y", follow_redirects=False)
    assert done.headers["location"] == "/approvals?error=flow_expired"


@pytest.mark.parametrize("token, error", [("oauth-admin", "identity_blocked"), ("oauth-second-admin", "identity_blocked"),
                                          ("oauth-no-email", "email_required")])
def test_administrators_and_anonymous_sessions_cannot_sign_in_to_the_page(gateway, token, error):
    client, upstream, _ = gateway()
    done, _, _ = sign_in(client, upstream, token=token)
    assert done.headers["location"] == f"/approvals?error={error}"
    assert not any(c.startswith("aoa_approvals_session=") for c in done.headers.get_list("set-cookie"))


@pytest.mark.parametrize("token, identity", [("oauth-ana", "ana@example.com"), ("oauth-rogue", "rogue@example.com")])
def test_a_person_who_approves_nothing_sees_nothing_and_cannot_rule(gateway, token, identity):
    client, upstream, _ = gateway()
    did = propose(client, shift_amount_usd=9000.0)["decision_id"]
    sign_in(client, upstream, token=token)
    page = {"x-auto-ontology-user-id": identity}
    assert client.get("/approvals/api/me", headers=page).json() == {"identity": identity, "role": "interactive", "approves": []}
    assert client.get("/approvals/api/decisions", headers=page).json()["decisions"] == []
    refused = client.post(f"/approvals/api/decisions/{did}/resolve", json={"verdict": "approve"}, headers=page)
    assert refused.status_code == 403 and refused.json()["error"] == "not_an_approver"


def test_signing_out_forgets_the_session_and_a_lapsed_one_asks_to_sign_in_again(gateway):
    client, upstream, _ = gateway()
    sign_in(client, upstream)
    assert client.get("/approvals/api/me", headers=OLGA_PAGE).status_code == 200
    out = client.post("/approvals/logout", json={}, headers=OLGA_PAGE)
    assert out.status_code == 200 and all("Max-Age=0" in c or "expires=" in c.lower() for c in out.headers.get_list("set-cookie"))
    assert client.get("/approvals/api/me", headers=OLGA_PAGE).json()["error"] == "signed_out"
    # A session upstream no longer accepts.
    lapsed = {**OLGA_PAGE, "cookie": "aoa_approvals_session=oauth-lapsed"}
    assert client.get("/approvals/api/me", headers=lapsed).json()["error"] == "session_rejected"


def test_the_page_runs_only_its_own_script(gateway):
    client, _, _ = gateway()
    page = client.get("/approvals")
    assert page.status_code == 200 and page.headers["content-type"].startswith("text/html")
    policy = page.headers["content-security-policy"]
    assert "script-src 'self'" in policy and "frame-ancestors 'none'" in policy and "'unsafe-inline'" not in policy
    assert page.headers["x-content-type-options"] == "nosniff"
    # No inline script or style: every <script> names its source.
    html = page.text
    assert html.count("<script") == html.count('<script src="/approvals/assets/') == 1 and "<style" not in html
    assert " on" + "click=" not in html
    assert client.get("/approvals/assets/approvals.js").headers["content-type"].startswith("text/javascript")
    assert client.get("/approvals/assets/approvals.css").headers["content-type"].startswith("text/css")
    assert client.get("/approvals/assets/..%2Fapprovals.py").status_code == 404
    assert client.get("/approvals/assets/approvals.html").status_code == 404
    # The script builds the page from text, never from markup.
    script = client.get("/approvals/assets/approvals.js").text
    assert "innerHTML" not in script and "insertAdjacentHTML" not in script and "document.write" not in script


def test_only_the_browsers_own_navigation_completes_a_sign_in(gateway):
    client, upstream, audit = gateway()
    login = client.get("/approvals/login", follow_redirects=False)
    query = {k: v[0] for k, v in parse_qs(urlsplit(login.headers["location"]).query).items()}
    upstream.codes["code-1"] = {"token": "oauth-olga", "challenge": query["code_challenge"], "client_id": query["client_id"],
                                "redirect_uri": query["redirect_uri"]}
    params = {"code": "code-1", "state": query["state"], "iss": ISSUER}
    # Upstream's sign-in page fetching the callback in the background: ignored, the code left unspent.
    background = client.get("/approvals/callback", params=params, headers={"sec-fetch-mode": "cors"}, follow_redirects=False)
    assert background.status_code == 204 and not background.headers.get_list("set-cookie")
    assert "code-1" in upstream.codes and (not audit.exists() or "/approvals/callback" not in audit.read_text())
    done = client.get("/approvals/callback", params=params, headers={"sec-fetch-mode": "navigate"}, follow_redirects=False)
    assert done.headers["location"] == "/approvals" and client.get("/approvals/api/me", headers=OLGA_PAGE).status_code == 200

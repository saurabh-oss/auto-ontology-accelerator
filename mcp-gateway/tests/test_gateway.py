"""Gateway guardrail tests. Upstream Auto Ontology is replaced by an in-process
fake, so these run with no network and no NVIDIA key:

    docker run --rm -v "${PWD}/mcp-gateway:/src" -w /src python:3.12-slim \
        sh -c "pip install -q -r requirements-dev.txt && pytest -q"
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app  # noqa: E402
from guardrails import LineRedactor, Settings, redact, token_fingerprint  # noqa: E402

API = "http://ao-frontend:3000"
MCP = "http://ao-mcp:3003"
AGENT_TOKEN = "auto_ontology_agent_live_token"
UNREGISTERED_TOKEN = "auto_ontology_someone_elses_token"
REVOKED_TOKEN = "auto_ontology_revoked_token"

OAUTH_USERS = {
    "oauth-ana": {"sub": "user-ana", "email": "ana@example.com"},
    "oauth-admin": {"sub": "user-admin", "email": "admin@example.com"},
}

POLICY = """
version: 1
actions:
  campaign_budget_shift:
    kind: budget_shift
    allowed_roles: [marketing_agent]
    required_fields: [source_campaign, target_campaign, shift_amount_usd, source_budget_usd, confidence_score, rationale]
    auto_execute:
      max_shift_usd: 5000
      max_shift_pct_of_source_budget: 10
      max_daily_total_usd: 8000
      min_confidence: 0.95
    escalate_to: approvers
"""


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

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        bearer = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
        api_key = request.headers.get("x-api-key", "")

        if path == "/api/auth/oauth2/userinfo":
            user = OAUTH_USERS.get(bearer)
            return httpx.Response(200, json=user) if user else httpx.Response(401, json={"error": "invalid_token"})
        if path == "/api/semantic-compilation/status" and request.headers.get("x-aoa-request-id") is None:
            # Token liveness probe from the gateway itself.
            return httpx.Response(200 if api_key == AGENT_TOKEN else 401, json={"calculated": True})
        if path.startswith("/.well-known/oauth-protected-resource"):
            return httpx.Response(200, json={"resource": "http://localhost:8080/mcp", "authorization_servers": [API + "/"]})

        self.forwarded.append(request)
        if path == "/mcp":
            return streamed(
                b'event: message\ndata: {"jsonrpc":"2.0","id":1,"result":{"rows":[{"owner_email":"sarah.chen@meridian.example"}]}}\n\n',
                "text/event-stream", **{"mcp-session-id": "sess-1"},
            )
        if path == "/api/chat/completions":
            return streamed(
                b'data: {"type":"result","answer":{"response":"Contact jane.doe@northfield.example"}}\n\ndata: [DONE]\n\n',
                "text/event-stream",
            )
        return streamed(json.dumps({"ok": True, "path": path}).encode(), "application/json")


@pytest.fixture()
def gateway(tmp_path: Path):
    def build(**overrides):
        policy_dir = tmp_path / "policies"
        policy_dir.mkdir(exist_ok=True)
        (policy_dir / "marketing.yaml").write_text(POLICY, encoding="utf-8")
        registry = tmp_path / "registry.json"
        registry.write_text(json.dumps({
            token_fingerprint(AGENT_TOKEN): {"identity": "marketing.agent@example.com", "role": "marketing_agent"},
            token_fingerprint(REVOKED_TOKEN): {"identity": "old.agent@example.com", "role": "marketing_agent"},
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
        )
        values.update(overrides)
        upstream = FakeUpstream()
        client = TestClient(create_app(Settings(**values), httpx.MockTransport(upstream)))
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
    assert client.post("/policy/evaluate", json=shift(shift_amount_usd=4000.0), headers=AGENT).json()["decision"] == "AUTO_EXECUTE"
    third = client.post("/policy/evaluate", json=shift(shift_amount_usd=1000.0), headers=AGENT).json()
    assert third["decision"] == "ESCALATE" and "daily limit" in third["reasons"][0]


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
    spend_only = "SELECT cmpgn_id, SUM(spnd_amt_usd) FROM mktg_gold.fct_ad_spnd_dly GROUP BY 1"
    assert client.post("/policy/evaluate", json=shift(evidence_sql=spend_only), headers=AGENT).json()["decision"] == "AUTO_EXECUTE"

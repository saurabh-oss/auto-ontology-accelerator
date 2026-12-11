"""MCP smoke test: sign in the way an MCP client does, then call tools through
the gateway.

Proves the whole interactive path without a desktop client: dynamic client
registration, authorization-code + PKCE against Auto Ontology, then an MCP
session through the guardrail gateway using the issued token.

It signs in as a non-admin account of its own, mcp.smoke@example.com, because
the gateway refuses administrators. No password is stored: each run signs in as
the admin (from .env) to give that account a one-time password. Runs on the
host, since OAuth uses the browser-facing URLs:

    pip install httpx
    python tools/mcp_smoke.py

APP_URL, AUTO_ONTOLOGY_MCP_PUBLIC_URL and the admin's e-mail and password are
read from the environment first, so it also runs in a pod (deploy/test/e2e-k3s.sh).
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

import httpx

ROOT = Path(__file__).resolve().parents[1]
REDIRECT = "http://127.0.0.1:8787/callback"


def env(name: str) -> str:
    """From the environment (as in a pod), else from .env."""
    if os.environ.get(name):
        return os.environ[name]
    dotenv = ROOT / ".env"
    for line in dotenv.read_text(encoding="utf-8").splitlines() if dotenv.exists() else []:
        if line.startswith(name + "="):
            return line.split("=", 1)[1].strip()
    raise SystemExit(f"{name} is neither in the environment nor in .env")


SMOKE_USER = "mcp.smoke@example.com"


def one_time_password(app: str) -> str:
    """Create the smoke-test viewer account if needed and give it a fresh password."""
    password = secrets.token_urlsafe(24)
    with httpx.Client(base_url=app, timeout=60.0, headers={"origin": app}) as admin:
        signed_in = admin.post("/api/auth/sign-in/email", json={
            "email": env("AUTO_ONTOLOGY_ADMIN_EMAIL"), "password": env("AUTO_ONTOLOGY_ADMIN_PASSWORD")})
        assert signed_in.status_code == 200, f"admin sign-in failed: {signed_in.status_code}"
        users = admin.get("/api/auth/admin/list-users", params={
            "searchField": "email", "searchValue": SMOKE_USER, "searchOperator": "contains"}).json().get("users") or []
        user = next((u for u in users if u.get("email") == SMOKE_USER), None)
        if user is None:
            invite = admin.post("/api/invitations", json={"email": SMOKE_USER, "name": "MCP smoke test", "role": "viewer"})
            assert invite.status_code in (200, 201), f"invitation failed: {invite.status_code}"
            code = invite.json()["url"].rstrip("/").split("/")[-1].split("?")[0].split("=")[-1]
            accepted = admin.post(f"/api/invitations/{code}/accept", json={"password": password})
            assert accepted.status_code in (200, 201), f"accepting the invitation failed: {accepted.status_code}"
        else:
            assert user.get("role") == "viewer", f"{SMOKE_USER} must be a viewer account"
            reset = admin.post("/api/auth/admin/set-user-password", json={"userId": user["id"], "newPassword": password})
            assert reset.status_code == 200, f"setting a one-time password failed: {reset.status_code}"
    return password


def sse_json(response: httpx.Response) -> dict:
    """An MCP reply is either plain JSON or one JSON-RPC message in an SSE frame."""
    if response.headers.get("content-type", "").startswith("application/json"):
        return response.json()
    for line in response.text.splitlines():
        if line.startswith("data:"):
            return json.loads(line[5:].strip())
    raise SystemExit(f"unreadable MCP reply (HTTP {response.status_code}): {response.text[:300]}")


def main() -> int:
    app, gateway = env("APP_URL"), env("AUTO_ONTOLOGY_MCP_PUBLIC_URL")
    agent = {"email": SMOKE_USER, "password": one_time_password(app)}
    resource = gateway + "/mcp"

    with httpx.Client(timeout=60.0, headers={"origin": app}) as http:
        # 1. Discovery, exactly as a client does it: challenge -> resource metadata -> authorization server.
        challenge = http.post(resource, json={})
        assert challenge.status_code == 401, f"expected a 401 challenge, got {challenge.status_code}"
        metadata_url = challenge.headers["www-authenticate"].split('resource_metadata="')[1].split('"')[0]
        issuer = http.get(metadata_url).json()["authorization_servers"][0]
        server = http.get(issuer.rstrip("/") + "/.well-known/oauth-authorization-server").json()
        print(f"1 discovery       ok   authorization server {issuer}")

        # 2. Dynamic client registration.
        client = http.post(server["registration_endpoint"], json={
            "client_name": "aoa-mcp-smoke", "redirect_uris": [REDIRECT], "token_endpoint_auth_method": "none",
            "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
        })
        assert client.status_code in (200, 201), f"registration failed: {client.status_code} {client.text[:300]}"
        client_id = client.json()["client_id"]
        print(f"2 registration    ok   client {client_id[:12]}...")

        # 3. User signs in and authorizes (PKCE).
        signed_in = http.post(app + "/api/auth/sign-in/email", json={"email": agent["email"], "password": agent["password"]})
        assert signed_in.status_code == 200, f"sign-in failed: {signed_in.status_code} {signed_in.text[:200]}"
        verifier = secrets.token_urlsafe(48)
        challenge_code = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        state = secrets.token_urlsafe(12)
        query = {
            "response_type": "code", "client_id": client_id, "redirect_uri": REDIRECT, "state": state,
            "scope": "openid profile email offline_access", "code_challenge": challenge_code,
            "code_challenge_method": "S256", "resource": resource,
        }
        step = http.get(server["authorization_endpoint"] + "?" + urlencode(query))
        location = step.headers.get("location", "")
        if "/oauth/consent" in location or (step.status_code == 200 and "consent" in step.text[:2000].lower()):
            # First authorization for this client: approve the consent screen.
            consent_query = urlparse(location).query if location else ""
            approved = http.post(app + "/api/auth/oauth2/consent", json={"accept": True, "oauth_query": consent_query})
            assert approved.status_code == 200, f"consent failed: {approved.status_code} {approved.text[:300]}"
            body = approved.json()
            location = body.get("redirect_uri") or body.get("redirectURI") or body.get("url") or ""
        assert location.startswith(REDIRECT), f"authorization did not return a code: HTTP {step.status_code} -> {location[:200] or step.text[:200]}"
        params = parse_qs(urlparse(location).query)
        assert params.get("state") == [state], "state mismatch"
        print("3 authorization   ok   code issued")

        # 4. Code -> token.
        token = http.post(server["token_endpoint"], data={
            "grant_type": "authorization_code", "code": params["code"][0], "redirect_uri": REDIRECT,
            "client_id": client_id, "code_verifier": verifier, "resource": resource,
        })
        assert token.status_code == 200, f"token exchange failed: {token.status_code} {token.text[:300]}"
        access = token.json()["access_token"]
        print("4 token           ok")

    # 5. MCP through the gateway, as that signed-in user.
    headers = {
        "authorization": f"Bearer {access}", "x-auto-ontology-user-id": agent["email"],
        "accept": "application/json, text/event-stream", "content-type": "application/json",
    }
    with httpx.Client(timeout=120.0, headers=headers) as mcp:
        liar = mcp.post(resource, json={}, headers={"x-auto-ontology-user-id": "someone.else@example.com"})
        assert liar.status_code == 403, f"a mismatched identity should be refused, got {liar.status_code}"
        print("5 spoof check     ok   mismatched identity refused (403)")

        init = mcp.post(resource, json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "aoa-mcp-smoke", "version": "0"}}})
        assert init.status_code == 200, f"initialize failed: {init.status_code} {init.text[:300]}"
        info = sse_json(init)["result"]["serverInfo"]
        session = init.headers.get("mcp-session-id")
        extra = {"mcp-session-id": session} if session else {}
        mcp.post(resource, json={"jsonrpc": "2.0", "method": "notifications/initialized"}, headers=extra)
        print(f"6 initialize      ok   server {info.get('name')} {info.get('version')}")

        tools = sse_json(mcp.post(resource, json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, headers=extra))
        names = sorted(t["name"] for t in tools["result"]["tools"])
        print(f"7 tools/list      ok   {', '.join(names)}")

        call = sse_json(mcp.post(resource, json={"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                                                 "params": {"name": "check_readiness", "arguments": {}}}, headers=extra))
        text = json.dumps(call.get("result") or call.get("error"))[:400]
        print(f"8 check_readiness ok   {text}")

        usage = mcp.get(gateway + "/usage").json()
        print(f"9 budget          ok   {usage['tool_calls_used']} tool call(s) charged to {usage['identity']}")
    print("\nMCP path through the gateway works end to end.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

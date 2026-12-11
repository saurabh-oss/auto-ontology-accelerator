"""The approval page: people named as approvers rule on escalations in a browser.

The gateway signs the person in to Auto Ontology the way an MCP client does:
it registers itself as an OAuth client (dynamic registration, once per gateway
process), sends the browser to upstream's authorization endpoint with PKCE, and
exchanges the code it gets back. Upstream shows its own sign-in (or single
sign-on) and consent pages; the gateway never sees a password.

The access token is kept in an HttpOnly cookie scoped to ``/approvals``, so the
page's script never holds it, and it is accepted only by the page's own routes.
Every request from the page still declares its identity in the
``x-auto-ontology-user-id`` header, and is verified like any other caller: an
administrator is refused, and a person's role comes from the sign-in roles file
(an approver, never an agent). Rulings go through the same checks and ledger as
``POST /decisions/{id}/resolve``.

No ``resource`` is asked for: upstream binds a resource to its MCP address, and
this token is for the gateway's own use, not an MCP session.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import secrets
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import quote, urlencode, urlsplit

import httpx

SESSION_COOKIE = "aoa_approvals_session"
# The signed-in address, readable by the page so it can declare who it acts as.
IDENTITY_COOKIE = "aoa_approvals_identity"
# The sign-in in progress: state, PKCE verifier and client id, for at most FLOW_TTL_S.
FLOW_COOKIE = "aoa_approvals_flow"
FLOW_TTL_S = 600
# A session ends when upstream's token does, and after this at the latest.
SESSION_MAX_S = 8 * 3600
COOKIE_PATH = "/approvals"
SCOPES = "openid profile email"
CLIENT_NAME = "aoa-approvals"

WEB = Path(__file__).resolve().parent / "web"
ASSETS = {
    "approvals.js": "text/javascript; charset=utf-8",
    "approvals.css": "text/css; charset=utf-8",
}
# Nothing but the page's own script and styles; no inline code, no framing.
PAGE_HEADERS = {
    "content-security-policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self'; "
        "form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
    ),
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "no-referrer",
    "cache-control": "no-store",
}


class SignInError(Exception):
    """A sign-in that cannot be completed. ``code`` is shown to the person as a fixed message."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def origin_of(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}".lower()


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


class SignIn:
    """The gateway as an OAuth client of Auto Ontology, for the approval page."""

    def __init__(self, client: httpx.AsyncClient, api_url: str, public_app_url: str, public_gateway_url: str) -> None:
        self._client = client
        self._api_url = api_url.rstrip("/")
        self._public_app_url = public_app_url.rstrip("/")
        self.redirect_uri = public_gateway_url.rstrip("/") + COOKIE_PATH + "/callback"
        self.origin = origin_of(public_gateway_url)
        self.secure = public_gateway_url.lower().startswith("https://")
        self._metadata: dict[str, Any] | None = None
        self._client_id: str | None = None
        self._lock = asyncio.Lock()

    # Upstream names its endpoints by the address browsers use; the gateway reaches
    # them in-network. The same mapping as the OAuth discovery relay, both ways.
    def _inside(self, url: str) -> str:
        return self._api_url + url[len(self._public_app_url):] if url.startswith(self._public_app_url) else url

    def _outside(self, url: str) -> str:
        return self._public_app_url + url[len(self._api_url):] if url.startswith(self._api_url) else url

    async def _call(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        try:
            return await self._client.request(method, self._inside(url), timeout=15.0, **kwargs)
        except httpx.RequestError as exc:
            raise SignInError("upstream_unreachable", f"Auto Ontology is unreachable: {type(exc).__name__}.") from exc

    async def metadata(self) -> dict[str, Any]:
        if self._metadata is None:
            response = await self._call("GET", self._api_url + "/.well-known/oauth-authorization-server")
            try:
                found = response.json() if response.status_code == 200 else None
            except ValueError:
                found = None
            needed = ("issuer", "authorization_endpoint", "token_endpoint", "registration_endpoint")
            if not isinstance(found, dict) or not all(isinstance(found.get(k), str) for k in needed):
                raise SignInError("upstream_unreachable", "Auto Ontology did not describe its sign-in.")
            if "S256" not in (found.get("code_challenge_methods_supported") or ["S256"]):
                raise SignInError("upstream_unreachable", "Auto Ontology's sign-in does not offer PKCE (S256).")
            self._metadata = found
        return self._metadata

    async def client_id(self) -> str:
        """Registered once per gateway process; the id travels with each sign-in, so
        a callback handled by another replica completes it."""
        async with self._lock:
            if self._client_id is None:
                server = await self.metadata()
                response = await self._call("POST", server["registration_endpoint"], json={
                    "client_name": CLIENT_NAME, "redirect_uris": [self.redirect_uri],
                    "token_endpoint_auth_method": "none", "grant_types": ["authorization_code"],
                    "response_types": ["code"], "scope": SCOPES,
                })
                try:
                    client_id = response.json().get("client_id") if response.status_code in (200, 201) else None
                except (ValueError, AttributeError):
                    client_id = None
                if not isinstance(client_id, str) or not client_id:
                    raise SignInError("upstream_unreachable",
                                      f"Auto Ontology refused to register the approval page (HTTP {response.status_code}).")
                self._client_id = client_id
            return self._client_id

    async def start(self) -> tuple[str, str]:
        """The authorization URL to send the browser to, and the flow cookie's value."""
        server = await self.metadata()
        client_id = await self.client_id()
        state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(48)
        query = {
            "response_type": "code", "client_id": client_id, "redirect_uri": self.redirect_uri,
            "scope": SCOPES, "state": state, "code_challenge_method": "S256",
            "code_challenge": _b64(hashlib.sha256(verifier.encode()).digest()),
            # Upstream's consent screen is what brings the browser back here. Without it
            # (consent already given) upstream hands the code over in the background, as
            # for a desktop MCP client, and the browser stays on its "you can close this
            # page" screen. So consent is asked for every time.
            "prompt": "consent",
        }
        flow = _b64(json.dumps({"s": state, "v": verifier, "c": client_id}).encode())
        return self._outside(server["authorization_endpoint"]) + "?" + urlencode(query), flow

    async def finish(self, params: Mapping[str, str], flow: str | None) -> tuple[str, int]:
        """Check the response belongs to the sign-in this browser started, and exchange the code.

        Returns the access token and how long to keep it.
        """
        try:
            started = json.loads(base64.urlsafe_b64decode((flow or "") + "=" * (-len(flow or "") % 4)))
            state, verifier, client_id = str(started["s"]), str(started["v"]), str(started["c"])
        except (ValueError, KeyError, TypeError):
            raise SignInError("flow_expired", "This sign-in was not started here or took too long.") from None
        if not hmac.compare_digest(str(params.get("state") or ""), state):
            raise SignInError("state_mismatch", "The sign-in response does not belong to this browser's sign-in.")
        if params.get("error"):
            raise SignInError("refused", "Auto Ontology did not complete the sign-in.")
        server = await self.metadata()
        # RFC 9207: a server that names itself in the response must be the one asked.
        if server.get("authorization_response_iss_parameter_supported") or params.get("iss"):
            if str(params.get("iss") or "").rstrip("/") != str(server["issuer"]).rstrip("/"):
                raise SignInError("refused", "The sign-in response came from another authorization server.")
        code = str(params.get("code") or "")
        if not code:
            raise SignInError("refused", "The sign-in response carried no code.")
        response = await self._call("POST", server["token_endpoint"], data={
            "grant_type": "authorization_code", "code": code, "redirect_uri": self.redirect_uri,
            "client_id": client_id, "code_verifier": verifier,
        })
        try:
            issued = response.json() if response.status_code == 200 else {}
        except ValueError:
            issued = {}
        token = issued.get("access_token") if isinstance(issued, dict) else None
        if not isinstance(token, str) or not token:
            raise SignInError("refused", f"Auto Ontology did not issue a token (HTTP {response.status_code}).")
        try:
            lifetime = int(issued.get("expires_in") or 3600)
        except (TypeError, ValueError):
            lifetime = 3600
        return token, max(60, min(lifetime, SESSION_MAX_S))

    def cookie(self, name: str, value: str, max_age: int, script_may_read: bool = False,
               path: str = COOKIE_PATH, same_site: str = "strict") -> dict[str, Any]:
        """Arguments for ``Response.set_cookie``."""
        return {"key": name, "value": value, "max_age": max_age, "path": path, "secure": self.secure,
                "httponly": not script_may_read, "samesite": same_site}


def identity_cookie_value(identity: str) -> str:
    return quote(identity, safe="")


def page() -> bytes:
    return (WEB / "approvals.html").read_bytes()


def asset(name: str) -> tuple[bytes, str] | None:
    kind = ASSETS.get(name)
    return ((WEB / name).read_bytes(), kind) if kind else None

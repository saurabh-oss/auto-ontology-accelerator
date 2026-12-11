"""Guardrail building blocks for the gateway: who is calling, how much they have
used, what leaves, and the audit record of each decision.

Nothing here trusts a value merely because a client sent it. The caller's
identity always comes from a credential that upstream Auto Ontology has
verified; the ``x-auto-ontology-user-id`` header is a *declaration* that must
agree with that verified identity.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import httpx

logger = logging.getLogger("aoa.gateway")

API_TOKEN_PREFIX = "auto_ontology_"
USERINFO_PATH = "/api/auth/oauth2/userinfo"
# A read upstream allows administrators only (permission ``pii: read``), with no side
# effects. Asked with the caller's own credential it answers 200 for an administrator,
# 403 for any other valid credential and 401 for one that is not valid, so it both
# proves an API token is live and tells the gateway whether the caller is an admin.
ROLE_PROBE_PATH = "/api/configurations/pii-detection"
ADMIN_REFUSED = "Administrative accounts may not act through the gateway. Use a non-admin account or agent token."
IDENTITY_HEADER = "x-auto-ontology-user-id"
# Headers that carry a credential. A request may carry exactly one of them, once.
CREDENTIAL_HEADERS = ("x-api-key", "authorization")


def _csv(value: str | None) -> set[str]:
    return {item.strip().lower() for item in (value or "").split(",") if item.strip()}


def token_fingerprint(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class GuardrailError(Exception):
    """A request the gateway refuses. ``code`` is stable and safe to show callers."""

    def __init__(self, status: int, code: str, message: str, challenge: bool = False) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        # True when the caller should be told to (re)authenticate.
        self.challenge = challenge


@dataclass(frozen=True)
class Caller:
    identity: str           # e-mail when known, otherwise the upstream user id
    subject: str            # upstream user id ("" for API tokens, which do not reveal it)
    credential: str         # "oauth" | "api_token"
    role: str               # policy role: from the agent registry, else "interactive"
    token: str = field(repr=False, default="")


# --------------------------------------------------------------------------- #
# Identity
# --------------------------------------------------------------------------- #
class AgentRegistry:
    """API tokens allowed to act through the gateway, by SHA-256 fingerprint.

    Upstream has no endpoint that tells a proxy who owns an API token, and it
    resolves a token to its owner's full permissions. So the gateway accepts an
    API token only if it was registered here for agent use, which also binds it
    to a named identity and a policy role. Plaintext tokens are never stored.

    File format (written by scripts/bootstrap.ps1)::

        {"<sha256 of token>": {"identity": "marketing.agent@example.com",
                               "role": "marketing_agent"}}

    Approvers are registered the same way, with a role that a policy names in
    ``approver_roles``. A token is only ever one or the other: a policy that
    lets one role both propose and approve an action is rejected as malformed.
    """

    def __init__(self, path: str | None) -> None:
        self._path = Path(path) if path else None
        self._mtime = 0.0
        self._entries: dict[str, dict[str, str]] = {}
        self._lock = threading.Lock()

    def lookup(self, token: str) -> dict[str, str] | None:
        self._reload_if_changed()
        return self._entries.get(token_fingerprint(token))

    def _reload_if_changed(self) -> None:
        if not self._path:
            return
        try:
            mtime = self._path.stat().st_mtime
        except OSError:
            mtime = 0.0
        if mtime == self._mtime:
            return
        with self._lock:
            try:
                data = json.loads(self._path.read_text(encoding="utf-8")) if mtime else {}
                self._entries = {k.lower(): v for k, v in data.items() if isinstance(v, dict)}
            except (OSError, ValueError) as exc:
                logger.error("agent registry %s unreadable (%s); no API tokens accepted", self._path, exc)
                self._entries = {}
            self._mtime = mtime


class SignInRoles:
    """Approvers who rule by signing in, by e-mail address.

    Upstream's sign-in (its own accounts, or single sign-on through it) tells the
    gateway who a person is, but not what they may approve: upstream has two
    roles, and its groups are readable by administrators only. So the approvers
    named in the workflow contracts are listed here, by the address they sign in
    with. File format (written by scripts/bootstrap.ps1)::

        {"ops.approver@example.com": {"role": "marketing_ops_approver"}}

    A role from this file is only ever honoured if it approves some action and
    proposes none (see :meth:`IdentityResolver`): a signed-in person can be made
    an approver here, never an agent.
    """

    def __init__(self, path: str | None) -> None:
        self._path = Path(path) if path else None
        self._mtime = 0.0
        self._roles: dict[str, str] = {}
        self._lock = threading.Lock()

    def role_for(self, email: str) -> str | None:
        if self._path:
            try:
                mtime = self._path.stat().st_mtime
            except OSError:
                mtime = 0.0
            if mtime != self._mtime:
                with self._lock:
                    try:
                        data = json.loads(self._path.read_text(encoding="utf-8")) if mtime else {}
                        self._roles = {str(k).strip().lower(): str(v.get("role") or "") for k, v in data.items()
                                       if isinstance(v, dict)}
                    except (OSError, ValueError, AttributeError) as exc:
                        logger.error("sign-in roles %s unreadable (%s); signed-in people approve nothing", self._path, exc)
                        self._roles = {}
                    self._mtime = mtime
        return self._roles.get(email.strip().lower()) or None


class IdentityResolver:
    """Turns the credential on a request into a verified :class:`Caller`."""

    def __init__(
        self,
        client: httpx.AsyncClient,
        api_url: str,
        registry: AgentRegistry,
        blocked: set[str],
        enforce_header: bool,
        cache_ttl_s: float = 60.0,
        people: SignInRoles | None = None,
        approver_only: Callable[[str], bool] = lambda role: False,
    ) -> None:
        self._client = client
        self._api_url = api_url.rstrip("/")
        self._registry = registry
        self._blocked = blocked
        self._enforce_header = enforce_header
        self._ttl = cache_ttl_s
        self._cache: dict[str, tuple[float, Caller]] = {}
        self._people = people
        # Whether a role approves some action and proposes none (asked of the live policy).
        self._approver_only = approver_only

    @staticmethod
    def extract_token(headers: Any) -> str | None:
        """The one credential on a request. More than one is refused, not chosen between:
        the gateway would verify one while upstream might honour another."""
        values = getattr(headers, "getlist", lambda name: [headers.get(name)] if headers.get(name) else [])
        presented = [v for name in CREDENTIAL_HEADERS for v in values(name) if str(v or "").strip()]
        if len(presented) > 1:
            raise GuardrailError(
                400, "ambiguous_credential",
                "Send exactly one credential: one x-api-key header or one Authorization: Bearer header.",
            )
        api_key = (headers.get("x-api-key") or "").strip()
        if api_key:
            return api_key
        auth = (headers.get("authorization") or "").strip()
        if auth.lower().startswith("bearer ") and auth[7:].strip():
            return auth[7:].strip()
        return None

    async def resolve(self, headers: Any) -> Caller:
        token = self.extract_token(headers)
        if not token:
            raise GuardrailError(401, "anonymous", "No credential presented. Sign in, or send an agent API token.", True)

        caller = await self.verify(token)

        declared = (headers.get(IDENTITY_HEADER) or "").strip().lower()
        if self._enforce_header:
            if not declared:
                raise GuardrailError(
                    401, "identity_header_missing",
                    f"Missing '{IDENTITY_HEADER}' header. Every request must declare the identity it acts as.",
                )
            if declared not in {caller.identity.lower(), caller.subject.lower()} - {""}:
                # The declaration disagrees with the credential: someone is trying
                # to act as another user. Never forwarded, always audited.
                raise GuardrailError(
                    403, "identity_mismatch",
                    f"'{IDENTITY_HEADER}' does not match the authenticated caller.",
                )
        return caller

    async def verify(self, token: str) -> Caller:
        """The verified caller a credential belongs to, without a declaration to match.

        :meth:`resolve` is the door for requests. This is used on its own only where
        the gateway itself has just been handed the credential by upstream (the
        approval page's sign-in), so there is no declaration yet.
        """
        caller = await self._verify(token)
        if caller.identity.lower() in self._blocked or caller.subject.lower() in self._blocked:
            raise GuardrailError(
                403, "identity_blocked",
                "This identity is not allowed to act through the gateway (administrative accounts are excluded from agent traffic).",
            )
        return caller

    async def _verify(self, token: str) -> Caller:
        key = token_fingerprint(token)
        cached = self._cache.get(key)
        now = time.monotonic()
        if cached and cached[0] > now:
            return cached[1]

        if token.startswith(API_TOKEN_PREFIX):
            caller = await self._verify_api_token(token)
        else:
            caller = await self._verify_oauth(token)

        if len(self._cache) > 2048:
            self._cache = {k: v for k, v in self._cache.items() if v[0] > now}
        self._cache[key] = (now + self._ttl, caller)
        return caller

    async def _verify_api_token(self, token: str) -> Caller:
        entry = self._registry.lookup(token)
        if not entry or not entry.get("identity"):
            raise GuardrailError(
                403, "token_not_registered",
                "This API token is not registered for agent use with the gateway.",
            )
        status = (await self._get(ROLE_PROBE_PATH, {"x-api-key": token})).status_code
        if status == 401:
            raise GuardrailError(401, "token_rejected", "Upstream rejected this API token (revoked or expired).", True)
        self._refuse_admin(status)
        return Caller(str(entry["identity"]), "", "api_token", str(entry.get("role") or "agent"), token)

    async def _verify_oauth(self, token: str) -> Caller:
        response = await self._get(USERINFO_PATH, {"authorization": f"Bearer {token}"})
        if response.status_code >= 500:
            raise GuardrailError(502, "upstream_error", "Upstream could not verify the session right now.")
        try:
            info = response.json() if response.status_code == 200 else None
        except ValueError:
            info = None
        if not isinstance(info, dict) or not info.get("sub"):
            raise GuardrailError(401, "session_rejected", "The signed-in session is no longer valid. Sign in again.", True)
        email = str(info.get("email") or "").strip()
        if "@" not in email:
            # Policies, approvals and the ledger name people by e-mail; a session that
            # does not reveal one cannot be held to them (or to the blocklist).
            raise GuardrailError(
                401, "email_required", "Sign in granting the 'email' scope: the gateway acts only for named people.", True,
            )
        status = (await self._get(ROLE_PROBE_PATH, {"authorization": f"Bearer {token}"})).status_code
        if status == 401:
            raise GuardrailError(401, "session_rejected", "The signed-in session is no longer valid. Sign in again.", True)
        self._refuse_admin(status)
        return Caller(email, str(info["sub"]), "oauth", self._signed_in_role(email), token)

    def _signed_in_role(self, email: str) -> str:
        """An approver role for a person the contracts name; otherwise ``interactive``."""
        role = self._people.role_for(email) if self._people else None
        if not role:
            return "interactive"
        if not self._approver_only(role):
            logger.warning("sign-in role %r for %s ignored: it is not a role that only approves", role, email)
            return "interactive"
        return role

    @staticmethod
    def _refuse_admin(status: int) -> None:
        """Act on the role probe's answer for a credential already known to be valid."""
        if status == 403:
            return
        if 200 <= status < 300:
            raise GuardrailError(403, "identity_blocked", ADMIN_REFUSED)
        # Anything else means the role could not be confirmed: refuse rather than guess.
        raise GuardrailError(502, "upstream_error", f"Upstream returned {status} while checking the caller's role.")

    async def _get(self, path: str, headers: dict[str, str]) -> httpx.Response:
        try:
            return await self._client.get(self._api_url + path, headers=headers, timeout=15.0)
        except httpx.RequestError as exc:
            raise GuardrailError(502, "upstream_unreachable", f"Upstream Auto Ontology is unreachable: {type(exc).__name__}.") from exc


# --------------------------------------------------------------------------- #
# Budget
# --------------------------------------------------------------------------- #
class BudgetLedger:
    """Sliding-window call budget per identity.

    Two meters: every tool call, and the expensive "question" calls that run the
    full multi-step LLM agent upstream. In memory by default (one gateway
    process, state lost on restart). With ``shared`` (the Postgres ledger's
    database, see ``ledger_store.SharedBudgets``) every gateway counts the same
    calls, and a restart forgets nothing. ``meter`` names this budget there.
    """

    def __init__(self, window_s: int, max_calls: int, max_questions: int,
                 shared: Any = None, meter: str = "calls") -> None:
        self.window_s = window_s
        self.max_calls = max_calls
        self.max_questions = max_questions
        self._calls: dict[str, deque[float]] = {}
        self._questions: dict[str, deque[float]] = {}
        self._lock = threading.Lock()
        self._shared = shared
        self._meter = meter

    def _check(self, calls_used: int, questions_used: int, calls: int, questions: int) -> None:
        if questions_used + questions > self.max_questions:
            raise GuardrailError(
                429, "question_budget_exceeded",
                f"Question budget exhausted: {self.max_questions} per {self.window_s}s for this identity.",
            )
        if calls_used + calls > self.max_calls:
            raise GuardrailError(
                429, "call_budget_exceeded",
                f"Tool-call budget exhausted: {self.max_calls} per {self.window_s}s for this identity.",
            )

    def _unavailable(self, exc: Exception) -> GuardrailError:
        logger.error("budget store: %s", exc)
        return GuardrailError(503, "budget_unavailable", "The shared call budget cannot be read, so the call was refused.")

    def _trim(self, bucket: dict[str, deque[float]], identity: str, now: float) -> deque[float]:
        q = bucket.setdefault(identity, deque())
        while q and q[0] <= now - self.window_s:
            q.popleft()
        return q

    def charge(self, identity: str, calls: int, questions: int) -> None:
        """Record usage or raise if it would exceed the window's budget."""
        if calls <= 0:
            return
        if self._shared is not None:
            from ledger_store import StoreError

            try:
                self._shared.charge(self._meter, identity, calls, questions, self.window_s,
                                    lambda c, q: self._check(c, q, calls, questions))
            except StoreError as exc:
                raise self._unavailable(exc) from exc
            return
        now = time.time()
        with self._lock:
            c = self._trim(self._calls, identity, now)
            q = self._trim(self._questions, identity, now)
            self._check(len(c), len(q), calls, questions)
            c.extend([now] * calls)
            q.extend([now] * questions)

    def usage(self, identity: str) -> dict[str, int]:
        if self._shared is not None:
            from ledger_store import StoreError

            try:
                calls, questions = self._shared.used(self._meter, identity, self.window_s)
            except StoreError as exc:
                raise self._unavailable(exc) from exc
        else:
            now = time.time()
            with self._lock:
                calls = len(self._trim(self._calls, identity, now))
                questions = len(self._trim(self._questions, identity, now))
        return {
            "window_seconds": self.window_s,
            "tool_calls_used": calls,
            "tool_calls_max": self.max_calls,
            "questions_used": questions,
            "questions_max": self.max_questions,
        }


# --------------------------------------------------------------------------- #
# PII redaction
# --------------------------------------------------------------------------- #
_EMAIL = re.compile(rb"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}")
EMAIL_MASK = b"[redacted-email]"


def redact(data: bytes) -> bytes:
    """Mask e-mail addresses. A backstop: upstream row-level rules are the primary control."""
    return _EMAIL.sub(EMAIL_MASK, data)


class LineRedactor:
    """Redacts a byte stream without splitting an address across chunk boundaries.

    Emits whole lines only (SSE events and JSON-lines are newline-delimited); a
    body with no newline is held until the stream ends.
    """

    def __init__(self) -> None:
        self._pending = b""

    def feed(self, chunk: bytes) -> bytes:
        self._pending += chunk
        cut = self._pending.rfind(b"\n")
        if cut < 0:
            return b""
        ready, self._pending = self._pending[: cut + 1], self._pending[cut + 1:]
        return redact(ready)

    def flush(self) -> bytes:
        ready, self._pending = self._pending, b""
        return redact(ready)


# --------------------------------------------------------------------------- #
# Audit
# --------------------------------------------------------------------------- #
class AuditLog:
    """Append-only JSON-lines record of every decision. Never contains tokens or payloads."""

    def __init__(self, path: str | None) -> None:
        self._path = Path(path) if path else None
        self._lock = threading.Lock()
        if self._path:
            try:
                self._path.parent.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                logger.error("audit directory unavailable (%s); auditing to stdout only", exc)
                self._path = None

    def write(self, **event: Any) -> None:
        event = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **event}
        line = json.dumps(event, separators=(",", ":"), default=str)
        logger.info("AUDIT %s", line)
        if not self._path:
            return
        with self._lock:
            try:
                with self._path.open("a", encoding="utf-8") as handle:
                    handle.write(line + "\n")
            except OSError as exc:
                logger.error("audit write failed: %s", exc)


@dataclass(frozen=True)
class Settings:
    upstream_mcp_url: str
    upstream_api_url: str
    public_app_url: str
    public_gateway_url: str
    enforce_identity_header: bool
    blocked_identities: set[str]
    budget_window_s: int
    max_tool_calls: int
    max_questions: int
    redact_pii: bool
    allowed_tools: set[str]
    policy_dir: str
    audit_log: str | None
    agent_registry: str | None
    packs_dir: str | None = None
    decision_ledger: str | None = None
    max_proposals: int = 60
    # "file" (decision_ledger, one gateway) or "postgres" (AOA_LEDGER_*, shared).
    ledger_store: str = "file"
    # Approvers who rule by signing in: e-mail -> role (see SignInRoles).
    sign_in_roles: str | None = None

    @classmethod
    def from_env(cls) -> "Settings":
        env = os.environ.get
        blocked = _csv(env("AOA_BLOCKED_IDENTITIES"))
        # The bootstrap admin is never a valid agent identity.
        blocked |= _csv(env("AOA_ADMIN_EMAIL"))
        return cls(
            upstream_mcp_url=(env("UPSTREAM_MCP_URL") or "http://auto-ontology-mcp:3003").rstrip("/"),
            upstream_api_url=(env("UPSTREAM_API_URL") or "http://auto-ontology-frontend:3000").rstrip("/"),
            public_app_url=(env("PUBLIC_APP_URL") or "http://localhost:3000").rstrip("/"),
            public_gateway_url=(env("PUBLIC_GATEWAY_URL") or "http://localhost:8080").rstrip("/"),
            enforce_identity_header=(env("ENFORCE_USER_IDENTITY_HEADER") or "true").lower() != "false",
            blocked_identities=blocked,
            budget_window_s=int(env("AOA_BUDGET_WINDOW_SECONDS") or 3600),
            max_tool_calls=int(env("AOA_MAX_TOOL_CALLS_PER_WINDOW") or 120),
            max_questions=int(env("AOA_MAX_QUESTIONS_PER_WINDOW") or 25),
            redact_pii=(env("AOA_REDACT_PII") or "true").lower() != "false",
            allowed_tools=_csv(env("AOA_ALLOWED_TOOLS")),
            policy_dir=env("AOA_POLICY_DIR") or "/policies",
            audit_log=env("AOA_AUDIT_LOG") or None,
            agent_registry=env("AOA_AGENT_REGISTRY") or None,
            packs_dir=env("AOA_PACKS_DIR") or None,
            decision_ledger=env("AOA_DECISION_LEDGER") or None,
            max_proposals=int(env("AOA_MAX_PROPOSALS_PER_WINDOW") or 60),
            ledger_store=(env("AOA_LEDGER_STORE") or "file").strip().lower(),
            sign_in_roles=env("AOA_SIGN_IN_ROLES") or None,
        )

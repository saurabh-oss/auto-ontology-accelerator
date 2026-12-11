"""Connectors: how the gateway carries out an action, or tells people about one.

A policy declares a connector instead of leaving the action to the agent::

    execute:
      connector: webhook
      url: ${AOA_ACTION_TICKETS_URL}       # from the gateway's environment
      secret: ${AOA_ACTION_TICKETS_SECRET} # optional: signs each request
      dry_run: true                        # the default: record what would be sent, send nothing

and, for escalations, whom to notify (``escalation.notify``, same form).

One kind exists: ``webhook``, an HTTP POST of a JSON body. With a secret, the
body is signed (``x-aoa-signature: sha256=<HMAC-SHA256 of the body>``) so the
receiver can tell the gateway sent it. Every request carries the decision id as
``idempotency-key``: the ledger dispatches an action once, and a receiver that
honours the key will not act twice even if a request is retried.

Settings come from environment variables whose names start with
``AOA_ACTION_`` and nothing else, so a policy file cannot read other secrets.
The connector never sends evidence SQL or answer ids, only the action's
declared fields as the ledger recorded them (redacted).
"""

from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx

from policy import resolve_env

TIMEOUT = httpx.Timeout(10.0, connect=5.0)


@dataclass
class Delivery:
    ok: bool
    detail: str
    dry_run: bool


def address(spec: dict[str, Any]) -> str:
    return resolve_env(str(spec.get("url") or "")).strip()


def is_dry_run(spec: dict[str, Any]) -> bool:
    return spec.get("dry_run", True) is not False


def configured(spec: dict[str, Any]) -> bool:
    """Whether the connector can send: a dry run always can; otherwise it needs an http(s) address."""
    return is_dry_run(spec) or address(spec).startswith(("https://", "http://"))


def _host(url: str) -> str:
    return urlsplit(url).netloc or "an address that is not configured"


async def deliver(client: httpx.AsyncClient, spec: dict[str, Any], payload: dict[str, Any], key: str) -> Delivery:
    """POST ``payload`` as the connector says. Never raises for a refusal or an unreachable host."""
    url = address(spec)
    if is_dry_run(spec):
        return Delivery(True, f"dry run: would POST to {_host(url)}", True)
    body = json.dumps(payload, separators=(",", ":"), default=str).encode()
    headers = {"content-type": "application/json", "idempotency-key": key, "user-agent": "aoa-gateway"}
    secret = resolve_env(str(spec.get("secret") or "")).strip()
    if secret:
        headers["x-aoa-signature"] = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    try:
        response = await client.post(url, content=body, headers=headers, timeout=TIMEOUT)
        await response.aread()
    except httpx.HTTPError as exc:
        return Delivery(False, f"{type(exc).__name__} reaching {_host(url)}", False)
    return Delivery(200 <= response.status_code < 300, f"HTTP {response.status_code} from {_host(url)}", False)

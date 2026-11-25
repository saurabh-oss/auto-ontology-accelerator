"""Post-start bootstrap: turns a freshly started stack into a governed demo.

Idempotent; safe to re-run at any time.

  1. waits for Auto Ontology and signs in as the bootstrap admin
  2. switches on PII detection and registers the synthetic warehouse as a
     connection, using its SELECT-only role (this triggers catalog ingest)
  3. creates a non-admin (viewer) account for the marketing agent, mints its API
     token and registers the token's fingerprint with the gateway
  4. switches on semantic compilation
  5. once the ontology has compiled, registers every certified KPI from
     semantic-packs/ as a SQL attribute so agents retrieve that SQL

Steps 4 and 5 need a real NVIDIA key in .env; without one the script still does
1 to 3 and says what is left.

Run through the tools container:  .\\scripts\\bootstrap.ps1
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import sys
import time
from pathlib import Path
from typing import Any

import httpx
import yaml

ROOT = Path(__file__).resolve().parents[1]
API = os.environ.get("AOA_API_URL", "http://auto-ontology-frontend:3000").rstrip("/")
ORIGIN = os.environ.get("APP_URL", "http://localhost:3000").rstrip("/")
AGENT_EMAIL = os.environ.get("AOA_AGENT_USER_EMAIL", "marketing.agent@example.com")
AGENT_ROLE = "marketing_agent"
SECRETS = ROOT / "var" / "secrets" / "agent.json"
REGISTRY = ROOT / "var" / "registry" / "agent-registry.json"


def say(msg: str) -> None:
    print(f"bootstrap: {msg}", flush=True)


def client() -> httpx.Client:
    # Better Auth checks Origin on state-changing requests; in-network calls must
    # present the public origin the deployment was configured with.
    return httpx.Client(base_url=API, headers={"origin": ORIGIN}, timeout=60.0)


def check(response: httpx.Response, what: str, ok: tuple[int, ...] = (200, 201)) -> Any:
    if response.status_code not in ok:
        raise SystemExit(f"bootstrap: {what} failed: HTTP {response.status_code} {response.text[:300]}")
    return response.json() if response.content else None


def wait_for_app() -> None:
    deadline = time.time() + 300
    while time.time() < deadline:
        try:
            if httpx.get(API + "/api/health", timeout=5.0).status_code < 500:
                return
        except httpx.RequestError:
            pass
        time.sleep(3)
    raise SystemExit(f"bootstrap: Auto Ontology did not become reachable at {API}. Is the stack up?")


def sign_in(c: httpx.Client, email: str, password: str) -> bool:
    return c.post("/api/auth/sign-in/email", json={"email": email, "password": password}).status_code == 200


def ensure_agent(admin: httpx.Client) -> str:
    """Return a live API token for the agent account, creating both if needed."""
    saved = json.loads(SECRETS.read_text(encoding="utf-8")) if SECRETS.exists() else {}
    if saved.get("email") == AGENT_EMAIL and saved.get("token"):
        probe = httpx.get(API + "/api/semantic-compilation/status", headers={"x-api-key": saved["token"]}, timeout=30.0)
        if probe.status_code == 200:
            say(f"agent account {AGENT_EMAIL} and its API token already exist")
            return saved["token"]

    password = saved.get("password") or secrets.token_urlsafe(18)
    with client() as agent:
        if not sign_in(agent, AGENT_EMAIL, password):
            invite = check(
                admin.post("/api/invitations", json={"email": AGENT_EMAIL, "name": "Marketing Agent", "role": "viewer"}),
                "inviting the agent account",
            )
            token = invite["url"].rstrip("/").split("/")[-1].split("?")[0].split("=")[-1]
            check(admin.post(f"/api/invitations/{token}/accept", json={"password": password}), "accepting the invitation")
            if not sign_in(agent, AGENT_EMAIL, password):
                raise SystemExit("bootstrap: created the agent account but could not sign in as it")
            say(f"created viewer account {AGENT_EMAIL}")
        minted = check(agent.post("/api/api-tokens", json={"name": "aoa-marketing-agent"}), "minting the agent API token")

    SECRETS.parent.mkdir(parents=True, exist_ok=True)
    SECRETS.write_text(json.dumps({"email": AGENT_EMAIL, "password": password, "token": minted["token"]}, indent=2), encoding="utf-8")
    say(f"minted an API token for {AGENT_EMAIL} (stored in var/secrets/agent.json, git-ignored)")
    return minted["token"]


def register_with_gateway(token: str) -> None:
    REGISTRY.parent.mkdir(parents=True, exist_ok=True)
    fingerprint = hashlib.sha256(token.encode("utf-8")).hexdigest()
    REGISTRY.write_text(json.dumps({fingerprint: {"identity": AGENT_EMAIL, "role": AGENT_ROLE}}, indent=2), encoding="utf-8")
    say(f"registered the token fingerprint with the gateway as role '{AGENT_ROLE}'")


def ensure_connection(admin: httpx.Client) -> None:
    """Register the warehouse as a managed connection, as its read-only role."""
    database = os.environ.get("AOA_DW_DATABASE", "enterprise_dw")
    existing = check(admin.get("/api/connections"), "listing connections")
    if any(c.get("database_name") == database for c in existing.get("data", [])):
        say(f"connection to '{database}' already registered")
        return
    connection = {
        "type": "postgresql", "host": "postgres", "port": "5432", "database": database,
        "user": os.environ.get("AOA_DW_READER_USER", "aoa_reader"),
        "password": os.environ["AOA_DW_READER_PASSWORD"],
    }
    tested = check(admin.post("/api/connections/test", json={"connection": connection}), "testing the warehouse connection")
    check(admin.post("/api/connections", json={"connection": connection}), "registering the warehouse connection")
    say(f"registered connection to '{database}' as its read-only role")


def find_term(admin: httpx.Client, name: str) -> dict[str, Any] | None:
    terms = check(admin.get("/api/terms", params={"query": name, "limit": 25}), f"searching for term '{name}'")["terms"]
    wanted = name.lower()
    exact = [t for t in terms if str(t.get("name", "")).lower() == wanted]
    return (exact or terms or [None])[0]


def apply_packs(admin: httpx.Client) -> None:
    created = skipped = failed = 0
    for path in sorted((ROOT / "semantic-packs").glob("*.yaml")):
        pack = yaml.safe_load(path.read_text(encoding="utf-8"))
        for metric in pack.get("metrics", []):
            term = find_term(admin, metric["term"])
            if not term:
                failed += 1
                say(f"  no compiled term matches '{metric['term']}' - cannot attach '{metric['name']}'")
                continue
            existing = check(admin.get(f"/api/terms/{term['id']}/sql-attributes", params={"limit": 200}), "listing SQL attributes")
            if any(str(a.get("name", "")).lower() == metric["name"].lower() for a in existing.get("data", [])):
                skipped += 1
                continue
            body = {
                "name": metric["name"],
                "description": " ".join(str(metric["description"]).split()) + " [certified: " + path.name + "]",
                "expression": metric["sql"].strip(),
                "term_id": term["id"],
                "source": "manual",
            }
            valid = admin.post("/api/sql-attributes/validate", json={"expression": body["expression"], "term_id": term["id"]})
            if valid.status_code != 200 or not valid.json().get("data", {}).get("valid"):
                failed += 1
                say(f"  '{metric['name']}' was rejected by upstream validation: HTTP {valid.status_code} {valid.text[:200]}")
                continue
            made = admin.post("/api/sql-attributes", json=body)
            if made.status_code == 201:
                created += 1
                say(f"  registered '{metric['name']}' under term '{term.get('name')}'")
            else:
                failed += 1
                say(f"  could not register '{metric['name']}': HTTP {made.status_code} {made.text[:200]}")
    say(f"KPI packs: {created} registered, {skipped} already present, {failed} not applied")


def main() -> int:
    key = os.environ.get("DEFAULT_MODELS_API_KEY", "")
    has_key = key.startswith("nvapi-") and "REPLACE_WITH" not in key
    wait_for_app()

    with client() as admin:
        if not sign_in(admin, os.environ["AUTO_ONTOLOGY_ADMIN_EMAIL"], os.environ["AUTO_ONTOLOGY_ADMIN_PASSWORD"]):
            raise SystemExit("bootstrap: admin sign-in failed. Do the admin credentials in .env match the running stack?")
        say("signed in as the bootstrap admin")

        check(admin.put("/api/configurations/pii-detection", json={"enabled": True}), "enabling PII detection")
        say("PII detection is on")
        ensure_connection(admin)

        register_with_gateway(ensure_agent(admin))

        if not has_key:
            say("NVIDIA key is still the placeholder, so compilation was not enabled.")
            say("Set DEFAULT_MODELS_API_KEY in .env, run  .\\scripts\\stack.ps1 restart , then re-run this script.")
            return 0

        check(admin.put("/api/configurations/semantic-compilation", json={"enabled": True}), "enabling semantic compilation")
        status = check(admin.get("/api/semantic-compilation/status"), "reading compilation status")
        if status.get("running") or not status.get("calculated"):
            say(f"semantic compilation is on; status: {json.dumps(status)}")
            say("Compilation takes a few minutes. Re-run this script when the UI reports it is ready, to apply the KPI packs.")
            return 0
        apply_packs(admin)
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Post-start bootstrap: turns a freshly started stack into a governed demo.

Idempotent; safe to re-run at any time.

  1. waits for Auto Ontology and signs in as the bootstrap admin
  2. switches on PII detection and registers every warehouse in sources.yaml
     (the content directory's; read-only accounts) as a managed connection,
     testing each first (this triggers catalog ingest)
  3. creates a non-admin (viewer) account for every agent and approver named in
     workflows/*.yaml, mints each an API token and registers the tokens'
     fingerprints with the gateway under the role the contract gives them
  4. switches on semantic compilation
  5. once the ontology has compiled, registers every certified KPI from
     semantic-packs/ as a SQL attribute so agents retrieve that SQL

Steps 4 and 5 need a real model key in .env; without one the script still does
1 to 3 and says what is left.

Run through the tools container:  .\\scripts\\bootstrap.ps1
"""

from __future__ import annotations

import hashlib
import json
import os
import re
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
SECRETS_DIR = ROOT / "var" / "secrets"
# One file per agent holding only its e-mail and token: the only secret its
# container is given (scripts/run_agent.ps1). Approvers get none.
CREDENTIALS_DIR = ROOT / "var" / "credentials"
REGISTRY = ROOT / "var" / "registry" / "agent-registry.json"
# Approvers who may rule by signing in (OAuth or single sign-on through Auto Ontology).
SIGN_IN_ROLES = ROOT / "var" / "registry" / "people.json"
# Packs, policies, workflows, agents and sources.yaml: the repository's worked example
# unless AOA_CONTENT points at your own (see docs/PRODUCTION.md).
CONTENT = Path(os.environ.get("AOA_CONTENT") or ROOT)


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
    response = c.post("/api/auth/sign-in/email", json={"email": email, "password": password})
    if response.status_code != 200:
        return False
    # With an https public address, Better Auth marks its session cookies Secure.
    # This client reaches the web app over plain HTTP inside the network (a
    # Kubernetes Service), where a cookie jar never sends a Secure cookie back,
    # so the session is carried in an explicit Cookie header instead.
    pairs = [h.split(";", 1)[0].strip() for h in response.headers.get_list("set-cookie")]
    pairs = [p for p in pairs if "=" in p and p.split("=", 1)[1]]
    if pairs:
        c.headers["cookie"] = "; ".join(pairs)
    return True


def contract_identities() -> list[dict[str, Any]]:
    """Every agent and approver the workflow contracts name, with its gateway role.

    ``token`` says whether the identity needs an account and API token made here:
    always for agents; for approvers unless the contract says ``token: false``
    (a person who only ever signs in, whose account single sign-on creates).
    """
    found: dict[str, dict[str, Any]] = {}
    for path in sorted((CONTENT / "workflows").glob("*.yaml")):
        spec = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        people = [{**spec["agent"], "name": f"{spec['title']} agent", "kind": "agent", "token": True}]
        people += [{**a, "name": f"{spec['title']} approver", "kind": "approver", "token": a.get("token", True) is not False}
                   for a in spec.get("approvers") or []]
        for person in people:
            known = found.setdefault(person["identity"], {"identity": person["identity"], "role": person["role"],
                                                          "name": person["name"], "kind": person["kind"], "token": False})
            known["token"] = known["token"] or person["token"]
            if known["kind"] != person["kind"]:
                raise SystemExit(f"bootstrap: {person['identity']} is both an agent and an approver in workflows/")
            if known["role"] != person["role"]:
                raise SystemExit(f"bootstrap: {person['identity']} is given two roles ({known['role']}, {person['role']}) in workflows/")
    return list(found.values())


def write_private(path: Path, data: dict[str, Any]) -> None:
    """Write a secret file readable by its owner only (where the filesystem honours modes)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    staging = path.with_name(path.name + ".tmp")
    fd = os.open(staging, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(data, indent=2))
    os.chmod(staging, 0o600)
    os.replace(staging, path)


def find_user(admin: httpx.Client, email: str) -> dict[str, Any] | None:
    found = check(admin.get("/api/auth/admin/list-users", params={
        "searchField": "email", "searchValue": email, "searchOperator": "contains", "limit": 100,
    }), f"looking up {email}")
    return next((u for u in found.get("users") or [] if str(u.get("email", "")).lower() == email.lower()), None)


def one_time_password(admin: httpx.Client, email: str, name: str) -> str:
    """A fresh password for a non-admin account, creating the account if needed. Never stored:
    it is used once, to mint an API token, and a later run sets another."""
    password = secrets.token_urlsafe(24)
    user = find_user(admin, email)
    if user is None:
        invite = check(admin.post("/api/invitations", json={"email": email, "name": name, "role": "viewer"}), f"inviting {email}")
        token = invite["url"].rstrip("/").split("/")[-1].split("?")[0].split("=")[-1]
        check(admin.post(f"/api/invitations/{token}/accept", json={"password": password}), "accepting the invitation")
        say(f"created viewer account {email}")
        return password
    if user.get("role") != "viewer":
        raise SystemExit(f"bootstrap: {email} is not a viewer account (role {user.get('role')!r}); it may not act as an agent or approver")
    check(admin.post("/api/auth/admin/set-user-password", json={"userId": user["id"], "newPassword": password}),
          f"setting a one-time password for {email}")
    return password


def ensure_identity(admin: httpx.Client, email: str, name: str) -> str:
    """Return a live API token for a non-admin account, creating both if needed.

    Only the token is kept (var/secrets/<local-part>.json, owner-only). When it
    is missing or no longer works, the account gets a one-time password, which
    is used to mint a new token and then forgotten.
    """
    path = SECRETS_DIR / (email.split("@")[0] + ".json")
    legacy = SECRETS_DIR / "agent.json"   # where earlier versions kept the marketing agent's token
    saved: dict[str, Any] = {}
    for candidate in (path, legacy):
        if candidate.exists():
            loaded = json.loads(candidate.read_text(encoding="utf-8"))
            if loaded.get("email") == email:
                saved = loaded
                break
    token = str(saved.get("token") or "")
    live = bool(token) and httpx.get(
        API + "/api/semantic-compilation/status", headers={"x-api-key": token}, timeout=30.0,
    ).status_code == 200
    if live:
        say(f"account {email} and its API token already exist")
    else:
        with client() as user:
            if not sign_in(user, email, one_time_password(admin, email, name)):
                raise SystemExit(f"bootstrap: could not sign in as {email} with its one-time password")
            token = check(user.post("/api/api-tokens", json={"name": "aoa-" + email.split("@")[0]}),
                          f"minting an API token for {email}")["token"]
        say(f"minted an API token for {email} (stored in var/secrets/{path.name}, git-ignored)")
    # Rewritten every run: drops a password earlier versions stored, and tightens the mode.
    write_private(path, {"email": email, "token": token})
    retire_legacy(legacy, email, token)
    return token


def retire_legacy(legacy: Path, email: str, token: str) -> None:
    """Remove the old single-agent file once it is only a copy of a current one."""
    if not legacy.exists():
        return
    old = json.loads(legacy.read_text(encoding="utf-8"))
    if old.get("email") != email:
        return
    if old.get("token") == token:
        legacy.unlink()
        say(f"removed var/secrets/{legacy.name}, an old copy of {email}'s token")
    else:
        say(f"warning: var/secrets/{legacy.name} holds another token for {email}; revoke it in the app and delete the file")


def write_shared(path: Path, data: dict[str, Any]) -> None:
    """Replace a file the gateway reads in one step, so it never sees half of one. Holds no secret."""
    path.parent.mkdir(parents=True, exist_ok=True)
    staging = path.with_name(path.name + ".tmp")
    staging.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.chmod(staging, 0o644)
    os.replace(staging, path)


def register_with_gateway(admin: httpx.Client) -> None:
    """Provision every identity the contracts name and tell the gateway its role.

    Agents and token approvers: an account and API token, registered by the
    token's fingerprint. Every approver, as well: may rule by signing in as the
    address the contract names (var/registry/people.json).
    """
    entries: dict[str, dict[str, str]] = {}
    sign_in: dict[str, dict[str, str]] = {}
    CREDENTIALS_DIR.mkdir(parents=True, exist_ok=True)
    for person in contract_identities():
        if person["kind"] == "approver":
            sign_in[person["identity"].lower()] = {"role": person["role"]}
        if not person["token"]:
            say(f"{person['identity']} approves by signing in only (token: false): no account or token made here")
            continue
        token = ensure_identity(admin, person["identity"], person["name"])
        entries[hashlib.sha256(token.encode("utf-8")).hexdigest()] = {"identity": person["identity"], "role": person["role"]}
        if person["kind"] == "agent":
            write_private(CREDENTIALS_DIR / (person["identity"].split("@")[0] + ".json"),
                          {"email": person["identity"], "token": token})
    write_shared(REGISTRY, entries)
    write_shared(SIGN_IN_ROLES, sign_in)
    for entry in entries.values():
        say(f"registered {entry['identity']} with the gateway as role '{entry['role']}'")
    for email, entry in sign_in.items():
        say(f"{email} may also rule by signing in, as role '{entry['role']}'")


_ENV_REF = re.compile(r"\$\{([A-Z0-9_]+)\}")


def expand(value: Any, where: str) -> Any:
    """Replace ${NAME} with the environment variable NAME, so secrets stay in .env."""
    if isinstance(value, dict):
        return {k: expand(v, where) for k, v in value.items()}
    if isinstance(value, list):
        return [expand(v, where) for v in value]
    if not isinstance(value, str):
        return value

    def lookup(match: re.Match[str]) -> str:
        if match.group(1) not in os.environ:
            raise SystemExit(f"bootstrap: {where} refers to ${{{match.group(1)}}}, which is not set in .env")
        return os.environ[match.group(1)]
    return _ENV_REF.sub(lookup, value)


def ensure_sources(admin: httpx.Client) -> None:
    """Register every warehouse sources.yaml names, as a managed upstream connection.

    Each entry's `connection` is passed to Auto Ontology as written (any type it
    supports: postgresql, snowflake, databricks, bigquery, ...), with ${NAME}
    references read from the environment. Use a read-only account.
    """
    path = CONTENT / "sources.yaml"
    if not path.is_file():
        say(f"no sources.yaml in {CONTENT}: no warehouse registered (add one, or connect it in the web UI)")
        return
    try:
        sources = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("sources") or []
    except yaml.YAMLError as exc:
        raise SystemExit(f"bootstrap: {path.name} is not valid YAML ({str(exc).splitlines()[0]}). "
                         "Inside { } write a secret as \"${NAME}\", in quotes.") from None
    existing = check(admin.get("/api/connections"), "listing connections").get("data", [])

    def same(a: dict[str, Any], b: dict[str, Any]) -> bool:
        keys = ("type", "host", "port", "database", "account", "warehouse", "http_path")
        return all(str(a.get(k) or "") == str(b.get(k) or "") for k in keys)

    # Every ${NAME} is resolved before anything is sent, so a missing secret stops early.
    named = [(str(s.get("name") or "unnamed source"), s.get("connection") or {}) for s in sources]
    resolved = [(name, expand(conn, f"sources.yaml ({name})")) for name, conn in named]
    for name, connection in resolved:
        if any(same(connection, c.get("connection") or {}) for c in existing):
            say(f"source '{name}' already registered")
            continue
        check(admin.post("/api/connections/test", json={"connection": connection}), f"testing source '{name}'")
        check(admin.post("/api/connections", json={"connection": connection}), f"registering source '{name}'")
        say(f"registered source '{name}' ({connection.get('type')})")


PROMPT_MARKER = "[auto-ontology-accelerator: certified KPI conventions]"


def publish_conventions(admin: httpx.Client) -> None:
    """Publish every pack's `conventions` as an upstream custom prompt.

    Upstream adds custom prompts to the answering agent's system prompt as
    ORGANIZATION INSTRUCTIONS. Registering certified SQL attributes alone was
    not enough: the model paraphrased the certified ROAS SQL and dropped the
    closed-won filter. The marker line lets re-runs update the prompt in place.
    """
    lines = [PROMPT_MARKER,
             "These rules are certified. Apply them to every query over the tables named, "
             "and prefer the certified SQL attributes for these metrics over writing new SQL."]
    for path in sorted((CONTENT / "semantic-packs").glob("*.yaml")):
        pack = yaml.safe_load(path.read_text(encoding="utf-8"))
        rules = [f"- {k}: {v}" for k, v in (pack.get("conventions") or {}).items()]
        rules += [f"- When reading {g['table']}, always filter {' AND '.join(g['require'])} ({g.get('rule', '')})."
                  for g in pack.get("guards") or []]
        if rules:
            lines.append(f"\n{pack.get('domain', path.stem)} (tables: "
                         + ", ".join(e["table"] for e in pack.get("entities", [])) + ")")
            lines.extend(rules)
    content = "\n".join(lines)

    listed = check(admin.get("/api/custom-prompts"), "listing custom prompts")
    items = listed if isinstance(listed, list) else listed.get("data", [])
    mine = next((p for p in items if str(p.get("content", "")).startswith(PROMPT_MARKER)), None)
    if mine and mine.get("content") == content:
        say("certified conventions already published as a custom prompt")
    elif mine:
        check(admin.patch(f"/api/custom-prompts/{mine['id']}", json={"content": content}), "updating the conventions prompt")
        say("updated the certified-conventions custom prompt")
    else:
        check(admin.post("/api/custom-prompts", json={"content": content}), "publishing the conventions prompt")
        say("published the packs' certified conventions as a custom prompt for the answering agent")


def terms_by_table(admin: httpx.Client) -> dict[str, dict[str, Any]]:
    """Map each catalogued table ("schema.table") to the compiled term that represents it.

    Compilation names terms itself ("Account Master", "Conversion Event"), so a
    pack cannot rely on matching its own entity names. It can rely on tables:
    a term's column attributes name the table each column comes from.
    """
    mapping: dict[str, dict[str, Any]] = {}
    skip = 0
    while True:
        page = check(admin.get("/api/terms", params={"skip": skip, "limit": 100}), "listing terms")
        for term in page["terms"]:
            columns = check(admin.get(f"/api/terms/{term['id']}/column-attributes"), "listing a term's columns")
            schemas = term.get("schema_names") or []
            for column in columns.get("data", []):
                table = (column.get("primary_column") or {}).get("table_name")
                if table:
                    for schema in schemas or [""]:
                        mapping.setdefault(f"{schema}.{table}" if schema else table, term)
        skip += len(page["terms"])
        if not page["terms"] or skip >= page["total"]:
            return mapping


def apply_packs(admin: httpx.Client) -> None:
    created = skipped = failed = 0
    by_table = terms_by_table(admin)
    for path in sorted((CONTENT / "semantic-packs").glob("*.yaml")):
        pack = yaml.safe_load(path.read_text(encoding="utf-8"))
        tables = {e["name"]: e["table"] for e in pack.get("entities", [])}
        for metric in pack.get("metrics", []):
            table = tables.get(metric["term"], "")
            term = by_table.get(table)
            if not term:
                failed += 1
                say(f"  no compiled term represents {table or metric['term']} - cannot attach '{metric['name']}'")
                continue
            existing = check(admin.get(f"/api/terms/{term['id']}/sql-attributes", params={"limit": 100}), "listing SQL attributes")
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
                say(f"  registered '{metric['name']}' under term '{term.get('name')}' ({table})")
            else:
                failed += 1
                say(f"  could not register '{metric['name']}': HTTP {made.status_code} {made.text[:200]}")
    say(f"KPI packs: {created} registered, {skipped} already present, {failed} not applied")


def main() -> int:
    # Any provider's key: the model gate forwards to AOA_MODEL_UPSTREAM, whoever serves it.
    key = os.environ.get("DEFAULT_MODELS_API_KEY", "").strip()
    has_key = bool(key) and "REPLACE_WITH" not in key
    wait_for_app()

    with client() as admin:
        if not sign_in(admin, os.environ["AUTO_ONTOLOGY_ADMIN_EMAIL"], os.environ["AUTO_ONTOLOGY_ADMIN_PASSWORD"]):
            raise SystemExit("bootstrap: admin sign-in failed. Do the admin credentials in .env match the running stack?")
        say("signed in as the bootstrap admin")

        check(admin.put("/api/configurations/pii-detection", json={"enabled": True}), "enabling PII detection")
        say("PII detection is on")
        ensure_sources(admin)
        publish_conventions(admin)

        register_with_gateway(admin)

        if not has_key:
            say("The model key is still the placeholder, so compilation was not enabled.")
            say("Set DEFAULT_MODELS_API_KEY in .env, run  .\\scripts\\stack.ps1 restart , then re-run this script.")
            return 0

        # Enabling compilation starts a full run, so only enable it when it is off;
        # re-running this script must not recompile an ontology that is ready.
        config = check(admin.get("/api/configurations/semantic-compilation"), "reading the compilation setting")
        if not config.get("enabled"):
            check(admin.put("/api/configurations/semantic-compilation", json={"enabled": True}), "enabling semantic compilation")
            say("semantic compilation switched on")
        status = check(admin.get("/api/semantic-compilation/status"), "reading compilation status")
        if status.get("running") or not status.get("calculated"):
            say(f"semantic compilation is on; status: {json.dumps(status)}")
            say("Compilation takes a few minutes. Re-run this script when the UI reports it is ready, to apply the KPI packs.")
            return 0
        apply_packs(admin)
    return 0


if __name__ == "__main__":
    sys.exit(main())

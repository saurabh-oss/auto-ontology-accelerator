"""What every sample agent shares: the tiered loop on top of the guardrail gateway.

  Tier 1  diagnose   read-only. Findings, with the SQL behind every number.
  Tier 2  act        proposes actions. Each proposal goes to the gateway's policy
                     engine; only AUTO_EXECUTE decisions are carried out.
  Tier 3  escalate   everything else waits in the gateway's decision ledger for a
                     human approver. ``--resume`` carries out what was approved.

An agent holds no thresholds and makes no approval decisions itself: the gateway
decides, from policies/*.yaml. It also holds no memory of what it proposed
before: the gateway recognises a repeat and answers with the earlier decision,
so running an agent twice never does a thing twice. "Carrying out" an action here appends to
var/agent/executed_actions.jsonl - a stand-in for a real system's API, so the
demo cannot change anything - and reports the outcome back to the ledger.

A workflow module (see marketing_diagnostic_agent.py) supplies only what is
specific to it:

    WORKFLOW              name of its contract in workflows/
    QUESTIONS             one question per piece of evidence, with a fixed result shape
    REQUIRED_COLUMNS      the columns each answer must have, or the agent does not act
    certified_statements  the certified SQL for the same evidence (offline mode)
    METRICS               which certified metric each piece of evidence answers;
                          a proposal cites those answers (``cite``) so the gateway
                          can compare them with the certified SQL before deciding
    findings(evidence)    lines describing what was found
    build_proposals(ev)   arithmetic on evidence rows -> [(action, params)]
    headline(action, p)   one line describing a proposal
    EXECUTION             what "carrying out" stands in for

Evidence comes from one of two places:

  --evidence ontology        (default) asks Auto Ontology through the gateway, as
                             the agent's own non-admin identity. Needs a compiled
                             ontology, i.e. an NVIDIA key.
  --evidence certified-sql   runs the certified SQL from semantic-packs/: a metric
                             named in METRICS through the gateway (POST /certified),
                             anything else directly with the warehouse's read-only
                             role. No model, no key.

Every answer through the gateway has an id (``x-aoa-answer-id``), and the gateway
keeps what it passed on. A proposal cites the answers it rests on, so the
gateway checks the figures it saw rather than the ones the agent reports. An
action whose policy names a connector is carried out by the gateway
(``POST /decisions/{id}/execute``); any other is carried out here.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any

import httpx
import yaml

ROOT = Path(__file__).resolve().parents[1]
# Your content: semantic-packs/, policies/, workflows/, agents/ and sources.yaml. The
# repository holds a worked example; AOA_CONTENT points elsewhere (see docs/PRODUCTION.md).
CONTENT = Path(os.environ.get("AOA_CONTENT") or ROOT)
GATEWAY = os.environ.get("AOA_GATEWAY_URL", "http://localhost:8080").rstrip("/")
OUT_DIR = ROOT / "var" / "agent"
SECRETS_DIR = ROOT / "var" / "secrets"
# In the aoa-agent container: the one credential file mounted for this agent.
CREDENTIALS_FILE = os.environ.get("AOA_AGENT_CREDENTIALS", "")


@dataclass
class Evidence:
    rows: list[dict[str, Any]]
    sql: str
    # The id the gateway kept this answer under, and the certified metric it answers.
    answer_id: str | None = None
    metric: str | None = None


class EvidenceError(RuntimeError):
    """Evidence could not be obtained in a usable form. The agent must not act."""


def number(value: Any) -> float:
    return float(value) if value is not None else 0.0


def normalise_rows(raw: Any) -> list[dict[str, Any]]:
    """Rows as upstream returns them, as a list of dicts with lower-case keys.

    Upstream sends `sql_response_from_db` as a list holding one JSON-encoded
    string per result set (e.g. ["[{...}, {...}]"]), not as a list of objects.
    A plain JSON string or a list of objects is accepted too.
    """
    if isinstance(raw, str):
        raw = json.loads(raw) if raw.strip() else []
    rows: list[dict[str, Any]] = []
    for item in raw or []:
        if isinstance(item, str):
            decoded = json.loads(item) if item.strip() else []
            rows.extend(decoded if isinstance(decoded, list) else [decoded])
        else:
            rows.append(item)
    return [{str(k).lower(): v for k, v in row.items()} for row in rows if isinstance(row, dict)]


def contract(workflow: str) -> dict[str, Any]:
    return yaml.safe_load((CONTENT / "workflows" / f"{workflow}.yaml").read_text(encoding="utf-8"))


def secrets_file(identity: str) -> Path:
    return SECRETS_DIR / (identity.split("@")[0] + ".json")


def load_credentials(identity: str) -> str:
    """The API token bootstrap minted for this identity.

    An agent reads the single file mounted for it (AOA_AGENT_CREDENTIALS) and
    nothing else. The operator's tools (approve.py) read var/secrets/.
    """
    if CREDENTIALS_FILE:
        path = Path(CREDENTIALS_FILE)
        saved = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        if saved.get("email") == identity and saved.get("token"):
            return str(saved["token"])
        raise SystemExit(f"The credentials mounted at {path} are not {identity}'s. Run .\\scripts\\bootstrap.ps1, "
                         "then start the agent with .\\scripts\\run_agent.ps1.")
    for path in (secrets_file(identity), SECRETS_DIR / "agent.json"):
        if path.exists():
            saved = json.loads(path.read_text(encoding="utf-8"))
            if saved.get("email") == identity and saved.get("token"):
                return str(saved["token"])
    raise SystemExit(f"No credentials for {identity}. Run .\\scripts\\bootstrap.ps1 first.")


class Gateway:
    """Every call carries the caller's own token and declares the identity it acts as.

    One run is one trace: every call sends a W3C ``traceparent`` with the run's
    trace id, which the gateway writes into each audit line and, with
    OpenTelemetry on, makes the parent of its spans.
    """

    def __init__(self, email: str, token: str) -> None:
        self.email = email
        self.trace_id = os.urandom(16).hex()

        def tag(request: httpx.Request) -> None:
            request.headers["traceparent"] = f"00-{self.trace_id}-{os.urandom(8).hex()}-01"

        self._http = httpx.Client(
            base_url=GATEWAY, timeout=httpx.Timeout(900.0, connect=10.0),
            headers={"x-api-key": token, "x-auto-ontology-user-id": email},
            event_hooks={"request": [tag]},
        )

    def get(self, path: str, **params: str) -> httpx.Response:
        return self._http.get(path, params=params or None)

    def post(self, path: str, body: dict[str, Any]) -> httpx.Response:
        return self._http.post(path, json=body)

    def ask(self, question: str) -> Evidence:
        answer: dict[str, Any] | None = None
        with self._http.stream("POST", "/api/chat/completions", json={"question": question}) as response:
            if response.status_code != 200:
                response.read()
                raise EvidenceError(f"gateway answered HTTP {response.status_code}: {response.text[:200]}")
            answer_id = response.headers.get("x-aoa-answer-id")
            for line in response.iter_lines():
                if not line.startswith("data:"):
                    continue
                payload = line.removeprefix("data:").strip()
                if payload == "[DONE]":
                    break
                event = json.loads(payload)
                if event.get("type") == "error":
                    raise EvidenceError(f"Auto Ontology could not answer: {event.get('message')}")
                if event.get("type") == "result":
                    answer = event.get("answer") or {}
        if not answer or not answer.get("sql_code"):
            raise EvidenceError("Auto Ontology returned no SQL for the question (is the ontology compiled?)")
        return Evidence(normalise_rows(answer.get("sql_response_from_db")), str(answer["sql_code"]), answer_id)

    def certified(self, metric: str) -> Evidence:
        """A certified metric, run by the gateway as the warehouse's read-only role and kept as an answer."""
        response = self.post("/certified", {"metric": metric})
        if response.status_code != 200:
            raise EvidenceError(f"the gateway could not run '{metric}': HTTP {response.status_code} {response.text[:200]}")
        body = response.json()
        return Evidence(normalise_rows(body.get("rows")), str(body.get("sql") or ""), body.get("answer_id"), metric)

    def evaluate(self, action: str, params: dict[str, Any]) -> dict[str, Any]:
        response = self.post("/policy/evaluate", {"action": action, "params": params})
        if response.status_code != 200:
            raise SystemExit(f"Policy evaluation failed: HTTP {response.status_code} {response.text[:300]}")
        return response.json()

    def decisions(self, status: str) -> list[dict[str, Any]]:
        response = self.get("/decisions", status=status)
        if response.status_code != 200:
            raise SystemExit(f"Could not read the decision ledger: HTTP {response.status_code} {response.text[:300]}")
        return response.json()["decisions"]


def ask_with_retry(gateway: Gateway, question: str, attempts: int = 2) -> Evidence:
    """Ask once more if an answer comes back without SQL.

    The answering agent is a model and is not deterministic: the same question
    occasionally ends without a query. One retry; past that the agent stops
    rather than act on a guess. Each attempt counts against the gateway budget.
    """
    for attempt in range(1, attempts + 1):
        try:
            return gateway.ask(question)
        except EvidenceError as err:
            if attempt == attempts or "no SQL" not in str(err):
                raise
            print(f"  (no SQL in the answer; asking again, attempt {attempt + 1}/{attempts})")
    raise AssertionError("unreachable")


def cite(evidence: dict[str, Evidence], *keys: str) -> dict[str, str]:
    """The answers a proposal rests on, as the gateway wants them: {certified metric: answer id}."""
    return {e.metric: e.answer_id for e in (evidence[k] for k in keys) if e.metric and e.answer_id}


def certified_evidence(statements: dict[str, str], gateway: "Gateway | None" = None,
                       metrics: dict[str, str] | None = None) -> dict[str, Evidence]:
    """Certified evidence without a model: each metric in ``metrics`` from the gateway
    (so it is kept as an answer a proposal can cite), the rest run directly with
    the warehouse's read-only role."""
    out: dict[str, Evidence] = {}
    direct = dict(statements)
    if gateway is not None:
        for key, metric in (metrics or {}).items():
            if key in direct:
                out[key] = gateway.certified(metric)
                del direct[key]
    if not direct:
        return out
    # PostgreSQL or Databricks SQL, as AOA_DW_KIND says (mcp-gateway/warehouse.py, shipped in the image).
    sys.path.insert(0, str(ROOT / "mcp-gateway"))
    import warehouse

    if not warehouse.configured():
        raise EvidenceError(
            f"{', '.join(sorted(direct))}: not a certified metric the gateway serves, and this process has no "
            f"{warehouse.kind()} warehouse to read it from. On Databricks an agent reads only through the gateway: "
            "make it a pack metric and name it in the action's evidence.answers.")
    with warehouse.from_env() as conn:
        for key, sql in direct.items():
            columns, rows = conn.query(sql, timeout_s=50)
            out[key] = Evidence([dict(zip(columns, row)) for row in rows], " ".join(sql.split()))
    return out


def pack_sql(pack_file: str, metric: str) -> str:
    pack = yaml.safe_load((CONTENT / "semantic-packs" / pack_file).read_text(encoding="utf-8"))
    return next(m["sql"] for m in pack["metrics"] if m["name"] == metric)


def require_shape(required: dict[str, set[str]], key: str, evidence: Evidence) -> Evidence:
    missing = required[key] - set(evidence.rows[0]) if evidence.rows else set()
    if missing:
        raise EvidenceError(f"'{key}' answer is missing column(s) {sorted(missing)}; refusing to act on it")
    return evidence


def record(filename: str, entry: dict[str, Any]) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with (OUT_DIR / filename).open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **entry}, default=str) + "\n")


def carry_out(agent: ModuleType, gateway: Gateway, decision_id: str, action: str, params: dict[str, Any],
              executed_by: str = "agent") -> None:
    """Carry an action out and print what happened.

    An action whose policy names a connector is carried out by the gateway, which
    records the outcome itself. Any other: the stand-in for a real system call
    here, then the outcome back to the ledger.
    """
    if executed_by == "gateway":
        done = gateway.post(f"/decisions/{decision_id}/execute", {})
        if done.status_code != 200:
            print(f"    !! the gateway did not carry it out: HTTP {done.status_code} {done.text[:200]}")
            return
        outcome = done.json().get("outcome") or {}
        verb = "executed by the gateway" if outcome.get("status") == "executed" else "the gateway's connector failed"
        print(f"    -> {verb} ({outcome.get('detail')})")
        return
    record("executed_actions.jsonl", {"decision_id": decision_id, "action": action, "params": params, "executed_by": gateway.email})
    reported = gateway.post(f"/decisions/{decision_id}/outcome", {"status": "executed", "detail": agent.EXECUTION})
    if reported.status_code != 200:
        print(f"    !! the ledger refused the outcome: HTTP {reported.status_code} {reported.text[:200]}")
        return
    print(f"    -> executed ({agent.EXECUTION}; see var/agent/executed_actions.jsonl)")


def resume(agent: ModuleType, gateway: Gateway) -> int:
    """Carry out escalations a human has approved since the last run."""
    approved = [d for d in gateway.decisions("approved") if d["proposed_by"] == gateway.email and d["executable"]]
    print(f"[Tier 3] {len(approved)} approved action(s) to carry out")
    for d in approved:
        print(f"\n  {agent.headline(d['action'], d['params'])}")
        approvers = ", ".join(a.get("by", "") for a in d.get("approvals") or []) or d["resolution"]["by"]
        print(f"    approved by {approvers}" + (f": {d['resolution']['note']}" if d["resolution"].get("note") else ""))
        carry_out(agent, gateway, d["decision_id"], d["action"], d["params"], d.get("executed_by", "agent"))
    mine = lambda status: sum(d["proposed_by"] == gateway.email for d in gateway.decisions(status))  # noqa: E731
    print(f"\nstill waiting for a human: {mine('pending')}   rejected: {mine('rejected')}")
    return 0


def main(agent: ModuleType) -> int:
    spec = contract(agent.WORKFLOW)
    parser = argparse.ArgumentParser(description=spec["title"])
    parser.add_argument("--evidence", choices=["ontology", "certified-sql"], default="ontology")
    parser.add_argument("--resume", action="store_true", help="carry out escalations that have been approved")
    args = parser.parse_args()

    email = spec["agent"]["identity"]
    gateway = Gateway(email, load_credentials(email))
    print(f"=== {spec['title']} ===")
    print(f"identity: {email}   gateway: {GATEWAY}   evidence: {args.evidence}   trace: {gateway.trace_id}\n")

    usage = gateway.get("/usage")
    if usage.status_code != 200:
        raise SystemExit(f"Gateway refused the agent identity: HTTP {usage.status_code} {usage.text[:300]}")
    if args.resume:
        return resume(agent, gateway)

    # ---- Tier 1: diagnose (read-only) ----------------------------------------
    print("[Tier 1] diagnosing")
    try:
        metrics = getattr(agent, "METRICS", {})
        if args.evidence == "ontology":
            found = {key: ask_with_retry(gateway, q) for key, q in agent.QUESTIONS.items()}
            for key, e in found.items():
                e.metric = metrics.get(key)
        else:
            found = certified_evidence(agent.certified_statements(), gateway, metrics)
        evidence = {key: require_shape(agent.REQUIRED_COLUMNS, key, e) for key, e in found.items()}
    except EvidenceError as err:
        print(f"  no usable evidence: {err}")
        print("  Stopping without proposing any action. (Offline demo: --evidence certified-sql)")
        return 2
    for line in agent.findings(evidence):
        print(f"  finding: {line}")

    # ---- Tier 2 / 3: propose, let policy decide ---------------------------------
    proposals = agent.build_proposals(evidence)
    if not proposals:
        print("\nNo findings that warrant an action.")
        return 0
    print(f"\n[Tier 2] {len(proposals)} proposal(s) submitted to the gateway policy engine")
    for action, params in proposals:
        decision = gateway.evaluate(action, params)
        print(f"\n  {agent.headline(action, params)}")
        print(f"    rationale: {params['rationale']}")
        print(f"    decision:  {decision['decision']}  (id {decision['decision_id']}, policy {decision['policy_version']})")
        for reason in decision["reasons"]:
            print(f"      - {reason}")
        if decision["decision"] == "AUTO_EXECUTE":
            carry_out(agent, gateway, decision["decision_id"], action, params, decision.get("executed_by", "agent"))
        elif decision["decision"] == "ESCALATE" and decision.get("repeat_of"):
            print("    -> [Tier 3] already in the decision ledger; no second request raised")
        elif decision["decision"] == "ESCALATE":
            needed = int(decision.get("approvals_required") or 1)
            print(f"    -> [Tier 3] waiting for {decision.get('escalate_to')} in the decision ledger"
                  + (f" ({needed} approvers)" if needed > 1 else "")
                  + (f"; expires {decision['expires']}" if decision.get("expires") else ""))
        elif decision.get("repeat_of"):
            print("    -> a repeat; nothing done")
        else:
            print("    -> denied; nothing done")

    print(f"\nbudget used this window: {gateway.get('/usage').json()}")
    return 0

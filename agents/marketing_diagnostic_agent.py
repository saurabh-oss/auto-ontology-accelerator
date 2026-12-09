"""Marketing diagnostic agent: tiered autonomy on top of the guardrail gateway.

  Tier 1  diagnose   read-only. Finds campaigns whose ROAS collapsed and campaigns
                     over their budget cap, with the SQL behind every number.
  Tier 2  act        proposes budget moves. Each proposal goes to the gateway's
                     policy engine; only AUTO_EXECUTE decisions are carried out.
  Tier 3  escalate   everything else is queued for a human with the reasons.

The agent holds no thresholds and makes no approval decisions itself: the
gateway decides, from policies/marketing_actions.yaml. "Carrying out" an action
here appends to var/agent/executed_actions.jsonl - a stand-in for an ad-platform
API, so the demo cannot move real money.

Evidence comes from one of two places:

  --evidence ontology        (default) asks Auto Ontology through the gateway,
                             as the agent's own non-admin identity. Needs a
                             compiled ontology, i.e. an NVIDIA key.
  --evidence certified-sql   runs the certified SQL from semantic-packs/ directly
                             with the warehouse's read-only role. No model, no
                             key: for demonstrating the policy tiers offline.

Run:  .\\scripts\\run_agent.ps1 [-Evidence certified-sql]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
GATEWAY = os.environ.get("AOA_GATEWAY_URL", "http://localhost:8080").rstrip("/")
OUT_DIR = ROOT / "var" / "agent"

# Each finding the agent acts on is backed by one question with a fixed result
# shape. If the answer does not come back in that shape, the agent does not act.
QUESTIONS = {
    "roas_collapse": (
        "Using the certified metric 'Inefficient Spend Ramp', list campaigns whose average daily spend over the "
        "trailing 14 days is at least 1.5 times their earlier daily average while booked last-touch ROAS fell "
        "below half of its earlier level. Return columns cmpgn_id, roas_recent, roas_prior, "
        "daily_spend_recent_usd, daily_spend_prior_usd."
    ),
    "over_budget": (
        "Using the certified metric 'Budget Utilization', list campaigns whose total ad spend exceeds their budget "
        "cap. Return columns cmpgn_id, budget_utilization_pct."
    ),
    "campaign_summary": (
        "For every ACTIVE campaign return columns cmpgn_id, bdgt_cap_usd, total_spend_usd, true_roas (booked "
        "last-touch revenue divided by ad spend, each aggregated per campaign before dividing), "
        "daily_spend_recent_usd (average daily spend over the trailing 14 days) and daily_spend_prior_usd "
        "(average daily spend before that)."
    ),
}
REQUIRED_COLUMNS = {
    "roas_collapse": {"cmpgn_id", "roas_recent", "roas_prior", "daily_spend_recent_usd", "daily_spend_prior_usd"},
    "over_budget": {"cmpgn_id", "budget_utilization_pct"},
    "campaign_summary": {"cmpgn_id", "bdgt_cap_usd", "total_spend_usd", "true_roas",
                         "daily_spend_recent_usd", "daily_spend_prior_usd"},
}
CAMPAIGN_SUMMARY_SQL = """
SELECT m.cmpgn_id, m.bdgt_cap_usd, s.spend AS total_spend_usd,
       ROUND(COALESCE(r.rev, 0) / NULLIF(s.spend, 0), 2) AS true_roas,
       ROUND(s.spend_recent / 14.0, 2) AS daily_spend_recent_usd,
       ROUND(s.spend_prior / NULLIF(s.days_prior, 0), 2) AS daily_spend_prior_usd
FROM mktg_gold.dim_cmpgn_mstr m
JOIN (SELECT cmpgn_id, SUM(spnd_amt_usd) AS spend,
             SUM(spnd_amt_usd) FILTER (WHERE spnd_dt >= CURRENT_DATE - 14) AS spend_recent,
             SUM(spnd_amt_usd) FILTER (WHERE spnd_dt <  CURRENT_DATE - 14) AS spend_prior,
             COUNT(*) FILTER (WHERE spnd_dt < CURRENT_DATE - 14) AS days_prior
      FROM mktg_gold.fct_ad_spnd_dly GROUP BY cmpgn_id) s ON s.cmpgn_id = m.cmpgn_id
LEFT JOIN (SELECT cmpgn_id, SUM(attr_rev_usd) AS rev FROM mktg_gold.fct_crm_conv
           WHERE attr_mdl_cd = 'LAST_TOUCH' AND deal_stg_cd = 'CLOSED_WON' GROUP BY cmpgn_id) r ON r.cmpgn_id = m.cmpgn_id
WHERE m.cmpgn_stat_cd = 'ACTIVE'
ORDER BY m.cmpgn_id
"""


@dataclass
class Evidence:
    rows: list[dict[str, Any]]
    sql: str


class EvidenceError(RuntimeError):
    """Evidence could not be obtained in a usable form. The agent must not act."""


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


def load_agent_credentials() -> tuple[str, str]:
    token = os.environ.get("AOA_AGENT_API_TOKEN", "")
    email = os.environ.get("AOA_AGENT_USER_EMAIL", "")
    secrets_file = ROOT / "var" / "secrets" / "agent.json"
    if not token and secrets_file.exists():
        saved = json.loads(secrets_file.read_text(encoding="utf-8"))
        token, email = saved.get("token", ""), saved.get("email", email)
    if not token or not email:
        raise SystemExit("No agent credentials. Run .\\scripts\\bootstrap.ps1 first.")
    return email, token


class Gateway:
    """Every call carries the agent's own token and declares the identity it acts as."""

    def __init__(self, email: str, token: str) -> None:
        self.email = email
        self._http = httpx.Client(
            base_url=GATEWAY, timeout=httpx.Timeout(900.0, connect=10.0),
            headers={"x-api-key": token, "x-auto-ontology-user-id": email},
        )

    def get(self, path: str) -> httpx.Response:
        return self._http.get(path)

    def ask(self, question: str) -> Evidence:
        answer: dict[str, Any] | None = None
        with self._http.stream("POST", "/api/chat/completions", json={"question": question}) as response:
            if response.status_code != 200:
                response.read()
                raise EvidenceError(f"gateway answered HTTP {response.status_code}: {response.text[:200]}")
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
        return Evidence(normalise_rows(answer.get("sql_response_from_db")), str(answer["sql_code"]))

    def evaluate(self, action: str, params: dict[str, Any]) -> dict[str, Any]:
        response = self._http.post("/policy/evaluate", json={"action": action, "params": params})
        if response.status_code != 200:
            raise SystemExit(f"Policy evaluation failed: HTTP {response.status_code} {response.text[:300]}")
        return response.json()


def ask_with_retry(gateway: "Gateway", question: str, attempts: int = 2) -> Evidence:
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


def certified_sql_evidence() -> dict[str, Evidence]:
    """Run the certified SQL directly. Offline mode only; see the module docstring."""
    import psycopg
    import yaml

    pack = yaml.safe_load((ROOT / "semantic-packs" / "marketing_kpis.yaml").read_text(encoding="utf-8"))
    by_name = {m["name"]: m["sql"] for m in pack["metrics"]}
    statements = {
        "roas_collapse": by_name["Inefficient Spend Ramp"],
        "over_budget": by_name["Budget Utilization"],
        "campaign_summary": CAMPAIGN_SUMMARY_SQL,
    }
    out: dict[str, Evidence] = {}
    with psycopg.connect(
        host=os.environ.get("PGHOST", "postgres"), port=int(os.environ.get("PGPORT", "5432")),
        dbname=os.environ.get("AOA_DW_DATABASE", "enterprise_dw"),
        user=os.environ.get("AOA_DW_READER_USER", "aoa_reader"), password=os.environ["AOA_DW_READER_PASSWORD"],
    ) as conn, conn.cursor() as cur:
        for key, sql in statements.items():
            cur.execute(sql)
            columns = [c.name for c in cur.description]
            out[key] = Evidence([dict(zip(columns, row)) for row in cur.fetchall()], " ".join(sql.split()))
    return out


def require_shape(key: str, evidence: Evidence) -> Evidence:
    missing = REQUIRED_COLUMNS[key] - set(evidence.rows[0]) if evidence.rows else set()
    if missing:
        raise EvidenceError(f"'{key}' answer is missing column(s) {sorted(missing)}; refusing to act on it")
    return evidence


def number(value: Any) -> float:
    return float(value) if value is not None else 0.0


def build_proposals(ev: dict[str, Evidence]) -> list[tuple[str, dict[str, Any]]]:
    """Turn findings into proposals. Arithmetic on evidence rows only - no model."""
    summary = {r["cmpgn_id"]: r for r in ev["campaign_summary"].rows}
    ranked = sorted(summary.values(), key=lambda r: number(r["true_roas"]), reverse=True)
    proposals: list[tuple[str, dict[str, Any]]] = []

    for row in ev["roas_collapse"].rows:
        source = summary.get(row["cmpgn_id"])
        target = next((r for r in ranked if r["cmpgn_id"] != row["cmpgn_id"]), None)
        if not source or not target:
            continue
        excess_per_day = max(0.0, number(row["daily_spend_recent_usd"]) - number(row["daily_spend_prior_usd"]))
        recent, prior = number(row["roas_recent"]), number(row["roas_prior"])
        proposals.append(("campaign_budget_shift", {
            "source_campaign": source["cmpgn_id"],
            "target_campaign": target["cmpgn_id"],
            # One week of the spend increase that coincided with the ROAS collapse.
            "shift_amount_usd": round(excess_per_day * 7, 2),
            "source_budget_usd": number(source["bdgt_cap_usd"]),
            # A fixed rule, not a model's self-assessment: a collapse to under a
            # quarter of the prior ROAS over 14 full days is treated as unambiguous.
            "confidence_score": 0.98 if prior > 0 and recent < 0.25 * prior else 0.90,
            "rationale": (f"{source['cmpgn_id']} ROAS fell from {prior:.2f} to {recent:.2f} over the trailing 14 days "
                          f"while daily spend rose by ${excess_per_day:,.0f}; {target['cmpgn_id']} has the highest "
                          f"ROAS ({number(target['true_roas']):.2f})."),
            # Every query this decision rests on: the finding and the ROAS ranking
            # that chose the target. The gateway checks all of it against the packs.
            "evidence_sql": ev["roas_collapse"].sql + "\n;\n" + ev["campaign_summary"].sql,
        }))

    for row in ev["over_budget"].rows:
        over = summary.get(row["cmpgn_id"])
        donor = next((r for r in reversed(ranked) if r["cmpgn_id"] != row["cmpgn_id"]), None)
        if not over or not donor:
            continue
        overage = number(over["total_spend_usd"]) - number(over["bdgt_cap_usd"])
        proposals.append(("campaign_budget_shift", {
            "source_campaign": donor["cmpgn_id"],
            "target_campaign": over["cmpgn_id"],
            "shift_amount_usd": round(overage, 2),
            "source_budget_usd": number(donor["bdgt_cap_usd"]),
            "confidence_score": 0.99,
            "rationale": (f"{over['cmpgn_id']} is at {number(row['budget_utilization_pct']):.1f}% of its budget cap "
                          f"(${overage:,.0f} over). Covering the overage from {donor['cmpgn_id']}, the lowest-ROAS "
                          f"active campaign ({number(donor['true_roas']):.2f})."),
            "evidence_sql": ev["over_budget"].sql + "\n;\n" + ev["campaign_summary"].sql,
        }))
    return proposals


def record(filename: str, entry: dict[str, Any]) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with (OUT_DIR / filename).open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **entry}, default=str) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="Tiered-autonomy marketing diagnostic agent")
    parser.add_argument("--evidence", choices=["ontology", "certified-sql"], default="ontology")
    args = parser.parse_args()

    email, token = load_agent_credentials()
    gateway = Gateway(email, token)
    print("=== Marketing diagnostic agent ===")
    print(f"identity: {email}   gateway: {GATEWAY}   evidence: {args.evidence}\n")

    usage = gateway.get("/usage")
    if usage.status_code != 200:
        raise SystemExit(f"Gateway refused the agent identity: HTTP {usage.status_code} {usage.text[:300]}")

    # ---- Tier 1: diagnose (read-only) ----------------------------------------
    print("[Tier 1] diagnosing")
    try:
        if args.evidence == "ontology":
            evidence = {key: require_shape(key, ask_with_retry(gateway, q)) for key, q in QUESTIONS.items()}
        else:
            evidence = {key: require_shape(key, e) for key, e in certified_sql_evidence().items()}
    except EvidenceError as err:
        print(f"  no usable evidence: {err}")
        print("  Stopping without proposing any action. (Offline demo: --evidence certified-sql)")
        return 2

    for row in evidence["roas_collapse"].rows:
        print(f"  finding: {row['cmpgn_id']} ROAS collapsed  {number(row['roas_prior']):.2f} -> {number(row['roas_recent']):.2f}")
    for row in evidence["over_budget"].rows:
        print(f"  finding: {row['cmpgn_id']} is over its budget cap ({number(row['budget_utilization_pct']):.1f}% used)")

    # ---- Tier 2 / 3: propose, let policy decide ---------------------------------
    proposals = build_proposals(evidence)
    if not proposals:
        print("\nNo findings that warrant an action.")
        return 0
    print(f"\n[Tier 2] {len(proposals)} proposal(s) submitted to the gateway policy engine")
    for action, params in proposals:
        decision = gateway.evaluate(action, params)
        print(f"\n  {action}: ${params['shift_amount_usd']:,.2f}  {params['source_campaign']} -> {params['target_campaign']}")
        print(f"    rationale: {params['rationale']}")
        print(f"    decision:  {decision['decision']}  (id {decision['decision_id']}, policy {decision['policy_version']})")
        for reason in decision["reasons"]:
            print(f"      - {reason}")
        entry = {"decision": decision, "action": action, "params": params, "proposed_by": email}
        if decision["decision"] == "AUTO_EXECUTE":
            record("executed_actions.jsonl", entry)
            print("    -> executed (simulated ad-platform call; see var/agent/executed_actions.jsonl)")
        elif decision["decision"] == "ESCALATE":
            record("pending_approvals.jsonl", entry)
            print(f"    -> [Tier 3] queued for {decision.get('escalate_to')} (var/agent/pending_approvals.jsonl)")
        else:
            print("    -> denied; nothing done")

    print(f"\nbudget used this window: {gateway.get('/usage').json()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

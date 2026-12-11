"""Campaign budget guard: the marketing diagnostic agent.

Finds campaigns whose return on ad spend collapsed while their spend rose, and
campaigns over their budget cap, and proposes a budget move for each. The
gateway decides, from policies/marketing_actions.yaml, whether a move runs
unattended or waits for a human.

Contract: workflows/marketing_budget_guard.yaml.  Shared loop: runtime.py.

Run:  .\\scripts\\run_agent.ps1 [-Evidence certified-sql] [-Resume]
"""

from __future__ import annotations

import sys
from typing import Any

import runtime
from runtime import Evidence, number

WORKFLOW = "marketing_budget_guard"
EXECUTION = "simulated ad-platform call"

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
# The certified metric each answer must agree with. A proposal cites the answer
# it rests on, and the gateway compares that answer with the metric's own SQL.
METRICS = {"roas_collapse": "Inefficient Spend Ramp", "over_budget": "Budget Utilization"}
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


def certified_statements() -> dict[str, str]:
    return {
        "roas_collapse": runtime.pack_sql("marketing_kpis.yaml", "Inefficient Spend Ramp"),
        "over_budget": runtime.pack_sql("marketing_kpis.yaml", "Budget Utilization"),
        "campaign_summary": CAMPAIGN_SUMMARY_SQL,
    }


def findings(ev: dict[str, Evidence]) -> list[str]:
    lines = [f"{r['cmpgn_id']} ROAS collapsed  {number(r['roas_prior']):.2f} -> {number(r['roas_recent']):.2f}"
             for r in ev["roas_collapse"].rows]
    lines += [f"{r['cmpgn_id']} is over its budget cap ({number(r['budget_utilization_pct']):.1f}% used)"
              for r in ev["over_budget"].rows]
    return lines


def headline(action: str, params: dict[str, Any]) -> str:
    return f"{action}: ${number(params['shift_amount_usd']):,.2f}  {params['source_campaign']} -> {params['target_campaign']}"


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
            # A shift between campaigns builds no audience; the policy asks, and silence is not "no".
            "touches_pii_segment": False,
            "rationale": (f"{source['cmpgn_id']} ROAS fell from {prior:.2f} to {recent:.2f} over the trailing 14 days "
                          f"while daily spend rose by ${excess_per_day:,.0f}; {target['cmpgn_id']} has the highest "
                          f"ROAS ({number(target['true_roas']):.2f})."),
            # Every query this decision rests on: the finding and the ROAS ranking
            # that chose the target. The gateway checks all of it against the packs.
            "evidence_sql": ev["roas_collapse"].sql + "\n;\n" + ev["campaign_summary"].sql,
            # The finding the shift rests on, as the gateway passed it on.
            "evidence_answers": runtime.cite(ev, "roas_collapse"),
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
            "touches_pii_segment": False,
            "rationale": (f"{over['cmpgn_id']} is at {number(row['budget_utilization_pct']):.1f}% of its budget cap "
                          f"(${overage:,.0f} over). Covering the overage from {donor['cmpgn_id']}, the lowest-ROAS "
                          f"active campaign ({number(donor['true_roas']):.2f})."),
            "evidence_sql": ev["over_budget"].sql + "\n;\n" + ev["campaign_summary"].sql,
            "evidence_answers": runtime.cite(ev, "over_budget"),
        }))
    return proposals


if __name__ == "__main__":
    sys.exit(runtime.main(sys.modules[__name__]))

"""Onboarding unblocker: the people-operations agent.

Finds the systems holding overdue onboarding tasks and proposes a priority
ticket to each system's queue. The gateway decides, from
policies/people_actions.yaml, whether a ticket is raised unattended or waits
for a human. The proposal carries counts only: it never names an employee.

This is the second workflow built on the same pieces as the marketing one. It
added a KPI, a policy file, a contract and this module. Nothing in the gateway
changed.

Contract: workflows/onboarding_unblocker.yaml.  Shared loop: runtime.py.

Run:  .\\scripts\\run_agent.ps1 -Workflow onboarding_unblocker [-Evidence certified-sql] [-Resume]
"""

from __future__ import annotations

import sys
from typing import Any

import runtime
from runtime import Evidence, number

WORKFLOW = "onboarding_unblocker"
EXECUTION = "simulated ticket in the owning system's queue"

QUESTIONS = {
    "backlog": (
        "Using the certified metric 'Onboarding Backlog by System', list for each owning system the number of "
        "overdue onboarding tasks (PENDING and past their due date, active employees only), the number of distinct "
        "new hires affected and the number of days the oldest has been overdue. Return columns sys_src_cd, "
        "overdue_tasks, new_hires_affected, oldest_days_overdue."
    ),
}
METRICS = {"backlog": "Onboarding Backlog by System"}
REQUIRED_COLUMNS = {"backlog": {"sys_src_cd", "overdue_tasks", "new_hires_affected", "oldest_days_overdue"}}


def certified_statements() -> dict[str, str]:
    return {"backlog": runtime.pack_sql("employee_experience.yaml", "Onboarding Backlog by System")}


def findings(ev: dict[str, Evidence]) -> list[str]:
    return [f"{r['sys_src_cd']} holds {int(number(r['overdue_tasks']))} overdue onboarding task(s) for "
            f"{int(number(r['new_hires_affected']))} new hire(s); the oldest is {int(number(r['oldest_days_overdue']))} days late"
            for r in ev["backlog"].rows]


def headline(action: str, params: dict[str, Any]) -> str:
    return f"{action}: {params['system']}  {int(number(params['overdue_tasks']))} overdue task(s)"


def build_proposals(ev: dict[str, Evidence]) -> list[tuple[str, dict[str, Any]]]:
    """One ticket per system with overdue work, largest backlog first. No model."""
    rows = sorted(ev["backlog"].rows, key=lambda r: (-number(r["overdue_tasks"]), str(r["sys_src_cd"])))
    return [("onboarding_queue_escalation", {
        "system": str(row["sys_src_cd"]),
        "overdue_tasks": int(number(row["overdue_tasks"])),
        "new_hires_affected": int(number(row["new_hires_affected"])),
        "oldest_days_overdue": int(number(row["oldest_days_overdue"])),
        # A count from one certified query is not an inference.
        "confidence_score": 0.99,
        "names_individuals": False,
        "rationale": (f"{row['sys_src_cd']} owns {int(number(row['overdue_tasks']))} onboarding task(s) past their due "
                      f"date, holding up {int(number(row['new_hires_affected']))} new hire(s); the oldest is "
                      f"{int(number(row['oldest_days_overdue']))} days late."),
        "evidence_sql": ev["backlog"].sql,
        "evidence_answers": runtime.cite(ev, "backlog"),
    }) for row in rows if number(row["overdue_tasks"]) > 0]


if __name__ == "__main__":
    sys.exit(runtime.main(sys.modules[__name__]))

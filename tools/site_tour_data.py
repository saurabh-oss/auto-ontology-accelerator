"""Builds site/tour-data.js: the recorded output the website's two use-case tours replay.

Nothing is typed by hand. Every line is copied from a capture in video-kit/*/terminal/
(real output of the scripts, see video-kit/README.md; that folder is kept locally and is
git-ignored, so run this where it exists) or from a file in this repository,
by line number. Each range names text its first line must contain, so a capture that is
replaced by a different run fails here instead of showing the wrong lines. A gap between
two ranges becomes a null, which the page draws as an omission mark.

Run from the repository root (no dependencies):
    docker run --rm -v "${PWD}:/w" -w /w python:3.12-slim python tools/site_tour_data.py
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EE, SL = "video-kit/employee-experience/terminal/", "video-kit/semantic-layer/terminal/"


def take(path, *ranges):
    """ranges: (first, last, text the first line must contain), 1-based and inclusive."""
    lines = (ROOT / path).read_text(encoding="utf-8").replace("\r\n", "\n").split("\n")
    out, prev = [], None
    for first, last, expect in ranges:
        if expect not in lines[first - 1]:
            raise SystemExit(f"{path}:{first} does not contain {expect!r}: {lines[first - 1]!r}")
        if prev is not None and first != prev + 1:
            out.append(None)
        out.extend(lines[first - 1:last])
        prev = last
    return out


def run(cmd, path, *ranges):
    return {"cmd": cmd, "lines": take(path, *ranges)}


def code(path, lang, *ranges, label=None):
    return {"file": label or path, "lang": lang, "lines": take(path, *ranges)}


TOUR = {
    "employee": {
        "packs": [run(r".\scripts\verify_packs.ps1", EE + "a01-verify-packs.txt",
                      (1, 1, "employee_experience.yaml"), (5, 8, "Overdue Onboarding Tasks by System"), (24, 24, "All certified KPIs verified"))],
        "policy": [code("policies/people_actions.yaml", "yaml",
                        (20, 20, "onboarding_queue_escalation"), (25, 25, "mode: shadow"), (37, 40, "auto_execute"), (44, 52, "names_individuals"), (62, 66, "execute:"))],
        "run": [run(r".\scripts\run_agent.ps1 -Workflow onboarding_unblocker -Evidence certified-sql", EE + "a04-run-agent.txt",
                    (4, 8, "[Tier 1]"), (10, 10, "[Tier 2]"), (12, 12, "IDP"), (14, 16, "ESCALATE"),
                    (18, 18, "ITSM"), (20, 22, "ESCALATE"), (24, 24, "LMS"), (26, 26, "ESCALATE"), (30, 30, "HRIS"), (32, 32, "ESCALATE"))],
        "rule": [run(r".\scripts\approve.ps1 list", EE + "a05-approve-list.txt", (5, 5, "4 waiting"), (24, 29, "167d5e64")),
                 run(r'.\scripts\approve.ps1 approve 167d5e64 --note "Raise it with the HR systems team"', EE + "a06-approve.txt", (2, 2, "approved by")),
                 run(r'.\scripts\approve.ps1 reject 5bbdcf7a --note "The learning team is already on it"', EE + "a07-reject.txt", (2, 2, "rejected by")),
                 run(r".\scripts\run_agent.ps1 -Workflow onboarding_unblocker -Resume", EE + "a08-resume.txt", (4, 4, "[Tier 3]"), (6, 8, "HRIS"), (10, 10, "still waiting"))],
        "again": [run(r".\scripts\run_agent.ps1 -Workflow onboarding_unblocker -Evidence certified-sql", EE + "a09-run-again.txt",
                      (12, 12, "IDP"), (14, 16, "ESCALATE"), (24, 24, "LMS"), (26, 28, "DENY"), (30, 30, "HRIS"), (32, 34, "DENY"))],
        "record": [run(r".\scripts\autonomy.ps1", EE + "a10-scorecard.txt", (1, 6, "onboarding_queue_escalation")),
                   run(r".\scripts\demo.ps1 candidate", EE + "a11-candidate.txt", (1, 1, "Wrote var")),
                   run(r".\scripts\autonomy.ps1 replay var\candidate", EE + "a12-replay.txt", (3, 7, "onboarding_queue_escalation"))],
    },
    "semantic": {
        "packs": [run(r".\scripts\verify_packs.ps1", SL + "b01-verify-packs.txt",
                      (15, 20, "marketing_kpis.yaml"), (25, 25, "All certified KPIs verified"))],
        "pack": [code("semantic-packs/marketing_kpis.yaml", "yaml", (69, 84, "Attributed Revenue"))],
        "guard": [code("semantic-packs/marketing_kpis.yaml", "yaml", (32, 37, "guards:"))],
        "drift": [run(r".\scripts\demo.ps1 drift", SL + "b02-drift.txt", (1, 3, "Proposal:"), (5, 7, "Decision:"))],
        "live": [run(r".\scripts\run_agent.ps1", SL + "b04-agent-asks-ontology.txt",
                     (2, 2, "evidence: ontology"), (4, 5, "[Tier 1]"), (10, 10, "$4,276.77"), (12, 14, "AUTO_EXECUTE"), (16, 16, "$29,117.01"), (18, 22, "ESCALATE")),
                 run(r".\scripts\run_agent.ps1 -Evidence certified-sql", SL + "b05-agent-certified-sql.txt",
                     (2, 2, "evidence: certified-sql"), (4, 5, "[Tier 1]"))],
        "view": [code("video-kit/semantic-layer/sketch/databricks_metric_view.sql", "sql", (1, 99, ""), label="In Databricks: the definition, once")],
        "entry": [code("video-kit/semantic-layer/sketch/kpi_pack_calling_metric_view.yaml", "yaml", (1, 99, ""), label="In the KPI pack: call it, and add the test")],
    },
    # The hero's five gates (site/gates.js): one real gateway answer per case. Which gate
    # decided it is the page's reading of these lines; the lines themselves are copied.
    "gates": {
        "bounds": [run(r".\scripts\run_agent.ps1", SL + "b04-agent-asks-ontology.txt", (10, 10, "$4,276.77"), (12, 14, "AUTO_EXECUTE"))],
        "spoof": [run(r".\scripts\demo.ps1 spoof", SL + "b03-spoof.txt", (1, 2, "cfo@example.com"))],
        "uncertified": [run(r".\scripts\demo.ps1 drift", SL + "b02-drift.txt", (1, 1, "Proposal:"), (5, 6, "Decision:"))],
        "limits": [run(r".\scripts\run_agent.ps1", SL + "b04-agent-asks-ontology.txt", (16, 16, "$29,117.01"), (18, 22, "ESCALATE"))],
        "repeat": [run(r".\scripts\run_agent.ps1 -Evidence certified-sql", SL + "b05-agent-certified-sql.txt", (10, 10, "$4,357.08"), (12, 14, "DENY"))],
        "shadow": [run(r".\scripts\run_agent.ps1 -Workflow onboarding_unblocker -Evidence certified-sql", EE + "a04-run-agent.txt",
                       (30, 30, "HRIS"), (32, 34, "ESCALATE")),
                   run(r".\scripts\run_agent.ps1 -Workflow onboarding_unblocker -Resume", EE + "a08-resume.txt", (6, 8, "HRIS"))],
    },
}

out = ROOT / "site" / "tour-data.js"
body = json.dumps(TOUR, indent=1, ensure_ascii=False)
out.write_text("/* Generated by tools/site_tour_data.py from the captures in video-kit/. Do not edit by hand. */\n"
               f"window.AOA_TOUR = {body};\n", encoding="utf-8", newline="\n")
print("wrote", out.relative_to(ROOT), out.stat().st_size, "bytes")

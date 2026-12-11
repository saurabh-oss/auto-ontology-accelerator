"""Rule on escalated actions as a human approver, through the gateway.

    python tools/approve.py list    [--as <identity>]
    python tools/approve.py approve <decision-id> [--note "..."] [--as <identity>]
    python tools/approve.py reject  <decision-id> [--note "..."] [--as <identity>]

A decision id may be shortened to its first characters. The approver is one of
the identities named under ``approvers`` in workflows/*.yaml; bootstrap created
a non-admin account and a personal token for each. With one approver per
workflow, ``--as`` can be left out: the queue of every approver is shown, and a
ruling is made by whichever approver may rule on that decision.

The gateway, not this script, enforces who may approve what: an agent's token is
refused, and so is the identity that made the proposal.

Run through the tools container:  .\\scripts\\approve.ps1 list
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
CONTENT = Path(os.environ.get("AOA_CONTENT") or ROOT)
sys.path.insert(0, str(ROOT / "agents"))

from runtime import GATEWAY, Gateway, load_credentials  # noqa: E402


def approvers() -> list[str]:
    found: list[str] = []
    for path in sorted((CONTENT / "workflows").glob("*.yaml")):
        for approver in (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("approvers") or []:
            if approver["identity"] not in found:
                found.append(approver["identity"])
    return found


def describe(d: dict[str, Any]) -> str:
    shown = {k: v for k, v in d["params"].items() if k not in ("evidence_sql", "rationale")}
    shadow = "   [shadow: policy would have allowed this]" if d.get("would_have") == "AUTO_EXECUTE" else ""
    lines = [f"{d['decision_id'][:8]}  {d['action']}  proposed by {d['proposed_by']} at {d['ts']}{shadow}",
             f"          {shown}",
             f"          why: {d['params'].get('rationale', '')}"]
    lines += [f"          - {reason}" for reason in d["reasons"]]
    needed = int(d.get("approvals_required") or 1)
    given = [a.get("by", "") for a in d.get("approvals") or []]
    if needed > 1:
        so_far = f" so far: {', '.join(given)}" if given else ""
        lines.append(f"          needs {needed} different approvers; {len(given)} of {needed}{so_far}")
    if d.get("expires"):
        lines.append(f"          expires {d['expires']} unless ruled on")
    if d.get("executed_by") == "gateway":
        lines.append("          once approved, the gateway carries it out (its connector), not the agent")
    if d.get("repeats"):
        lines.append(f"          proposed again {d['repeats']} time(s), last at {d.get('last_repeated')}; still one request")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["list", "approve", "reject"])
    parser.add_argument("decision_id", nargs="?")
    parser.add_argument("--note", default="")
    parser.add_argument("--as", dest="identity", help="approver identity (default: every approver in workflows/)")
    args = parser.parse_args()

    people = [args.identity] if args.identity else approvers()
    queues = {who: Gateway(who, load_credentials(who)) for who in people}
    print(f"gateway: {GATEWAY}")

    if args.command == "list":
        for who, gateway in queues.items():
            pending = gateway.decisions("pending")
            print(f"\n{who}: {len(pending)} waiting")
            for d in pending:
                print("  " + describe(d).replace("\n", "\n  "))
        return 0

    if not args.decision_id:
        parser.error("a decision id is required")
    for who, gateway in queues.items():
        hits = [d for d in gateway.decisions("pending") if d["decision_id"].startswith(args.decision_id)]
        if len(hits) > 1:
            print(f"'{args.decision_id}' matches {len(hits)} pending decisions; give more characters.")
            return 2
        if not hits:
            continue
        response = gateway.post(f"/decisions/{hits[0]['decision_id']}/resolve", {"verdict": args.command, "note": args.note})
        if response.status_code != 200:
            print(f"The gateway refused: HTTP {response.status_code} {response.text[:300]}")
            return 1
        ruled = response.json()
        if ruled["status"] == "pending":
            print(f"approval {len(ruled.get('approvals') or [])} of {ruled.get('approvals_required')} recorded for {who}: "
                  f"{hits[0]['action']} {hits[0]['decision_id']} still needs another approver")
        else:
            print(f"{ruled['status']} by {who}: {hits[0]['action']} {hits[0]['decision_id']}")
        return 0
    print(f"No pending decision starting with '{args.decision_id}' is waiting for {', '.join(people)}.")
    return 1


if __name__ == "__main__":
    sys.exit(main())

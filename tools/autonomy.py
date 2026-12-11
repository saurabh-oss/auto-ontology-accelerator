"""Read the decision ledger: how much autonomy has each action earned?

    python tools/autonomy.py scorecard
        Per action: what was proposed, what ran unattended, how approvers ruled
        on the rest, and - for actions in shadow mode - how often they agreed
        with what policy would have allowed.

    python tools/autonomy.py replay --policies <dir>
        Re-decide every recorded proposal under the candidate policy files in
        <dir>, without touching the live policy. Reports which escalations would
        have run unattended and how the approvers actually ruled on them: the
        evidence for widening a bound, or the reason not to.

Reads the ledger the gateway writes: var/audit/decisions.jsonl, or the Postgres
ledger when AOA_LEDGER_STORE=postgres. Needs no running gateway.

Run through the tools container:  .\\scripts\\autonomy.ps1 [replay <dir>]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTENT = Path(os.environ.get("AOA_CONTENT") or ROOT)
sys.path.insert(0, str(ROOT / "mcp-gateway"))

from ledger import load, load_store, replay, scorecard  # noqa: E402
from ledger_store import PostgresStore, StoreError  # noqa: E402

LEDGER = ROOT / "var" / "audit" / "decisions.jsonl"


def pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.0f}%"


def show_scorecard(records: list[dict], as_json: bool) -> int:
    card = scorecard(records)
    if as_json:
        print(json.dumps(card, indent=2))
        return 0
    for action, c in card.items():
        print(f"\n{action}")
        print(f"  proposed {c['proposed']}:  ran unattended {c['auto_executed']}   sent to a human {c['escalated']}   denied {c['denied']}")
        print(f"  human rulings:  approved {c['approved']}   rejected {c['rejected']}   still pending {c['pending']}"
              f"   expired unruled {c.get('expired', 0)}"
              f"   (approval rate {pct(c['approval_rate'])})")
        print(f"  carried out:    executed {c['executed']}   failed {c['failed']}")
        if c["repeats_refused"] or c["repeats_folded"]:
            print(f"  proposed again: {c['repeats_folded']} answered with the request already waiting"
                  f"   {c['repeats_refused']} refused as already carried out or rejected (counted in denied)")
        if c["shadowed"]:
            print(f"  shadow mode:    policy would have let {c['shadowed']} run unattended; approvers approved "
                  f"{c['shadow_approved']} and rejected {c['shadow_rejected']} of those ruled on "
                  f"(agreement {pct(c['shadow_agreement'])})")
    return 0


def show_replay(records: list[dict], policy_dir: str, as_json: bool) -> int:
    result = replay(records, policy_dir, str(CONTENT / "semantic-packs"))
    if as_json:
        print(json.dumps(result, indent=2))
        return 0
    print(f"Candidate policy: {policy_dir}")
    for action, r in result.items():
        wider = r["newly_autonomous"]
        print(f"\n{action}")
        print(f"  replayed {r['replayed']} recorded proposal(s): {r['unchanged']} would be decided the same")
        print(f"  would newly run unattended: {wider['count']}")
        if wider["count"]:
            print(f"    approvers had approved {wider['approved']}, rejected {wider['rejected']}, not yet ruled on {wider['pending']}")
            for decision_id in wider["rejected_ids"]:
                print(f"    !! {decision_id} was REJECTED by a human and would have run under this policy")
        print(f"  would newly go to a human:  {r['newly_escalated']}")
        if r["newly_refused"]:
            print(f"  would now be refused:       {r['newly_refused']}  (a repeat of an earlier decision, or no longer valid)")
        if r["other_changes"]:
            print(f"  other changes: {r['other_changes']}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--ledger", default=str(LEDGER))
    parser.add_argument("--json", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("scorecard")
    r = sub.add_parser("replay")
    r.add_argument("--policies", required=True, help="directory holding the candidate policy files")
    args = parser.parse_args()

    if (os.environ.get("AOA_LEDGER_STORE") or "file").lower() == "postgres":
        where = "the Postgres ledger"
        try:
            records = list(load_store(PostgresStore.from_env()).values())
        except StoreError as exc:
            print(f"Cannot read {where}: {exc}")
            return 1
    else:
        where = args.ledger
        records = list(load(Path(args.ledger)).values())
    if not records:
        print(f"No decisions recorded yet in {where}. Run an agent first.")
        return 0
    if args.command == "scorecard":
        return show_scorecard(records, args.json)
    if not Path(args.policies).is_dir():
        print(f"{args.policies} is not a directory.")
        return 2
    return show_replay(records, args.policies, args.json)


if __name__ == "__main__":
    sys.exit(main())

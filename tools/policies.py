"""Verify the action policies against the scenarios they carry.

For every action in policies/*.yaml this runs its ``example`` proposal and each
``scenario`` through the gateway's own policy engine (mcp-gateway/policy.py) and
checks the decision. It also fails when an action has no scenario that is
escalated or denied, or declares a bound that no scenario trips: a threshold
nothing exercises is a threshold nobody has seen work.

Needs nothing but the files: no stack, no warehouse, no model.

    python tools/policies.py verify

Run through the tools container:  .\\scripts\\verify_policies.ps1
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTENT = Path(os.environ.get("AOA_CONTENT") or ROOT)
sys.path.insert(0, str(ROOT / "mcp-gateway"))

from policy import PolicyEngine, run_scenarios  # noqa: E402


def verify() -> int:
    policy_dir, packs_dir = str(CONTENT / "policies"), str(CONTENT / "semantic-packs")
    actions = PolicyEngine(policy_dir, packs_dir).describe()["actions"]
    results = run_scenarios(policy_dir, packs_dir)
    failures = 0
    for action, spec in actions.items():
        print(f"\n{action}  (mode: {spec.get('mode', 'enforce')})")
        for r in (r for r in results if r["action"] == action):
            failures += not r["ok"]
            print(f"  {'ok  ' if r['ok'] else 'FAIL'}  {r['name']}\n          {r['detail']}")
    if not actions:
        print("No actions are declared in policies/.")
        return 1
    print(f"\n{'FAILED: ' + str(failures) + ' problem(s)' if failures else 'All policy scenarios pass and every bound is exercised.'}")
    return 1 if failures else 0


if __name__ == "__main__":
    if sys.argv[1:] != ["verify"]:
        print(__doc__)
        sys.exit(2)
    sys.exit(verify())

"""Verify the workflow contracts in workflows/*.yaml.

Two checks per contract:

  consistent  the KPIs it reads exist in the pack it names; its actions are
              declared in policies/, are well formed, and may be proposed by the
              agent's role; someone it names may approve each of them; nobody is
              both the proposer and an approver
  rehearsal   on the synthetic warehouse (or AOA_FIXTURE_DATABASE, a frozen
              copy of yours with known incidents), where the incidents are planted, the
              agent's own logic must propose exactly the actions the contract
              lists, and the gateway's own policy engine must decide each as
              stated. Evidence is the certified SQL, so no model is involved;
              it is handed to the engine as the answers the gateway would have
              kept, and compared with the certified metrics as a live proposal is.

    python tools/workflows.py verify            # both checks (needs the warehouse)
    python tools/workflows.py verify --static   # consistency only (needs nothing)

Run through the tools container:  .\\scripts\\verify_workflows.ps1
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
CONTENT = Path(os.environ.get("AOA_CONTENT") or ROOT)
sys.path.insert(0, str(ROOT / "mcp-gateway"))
sys.path.insert(0, str(ROOT / "agents"))

from policy import SCENARIO_NOW, PolicyEngine, stamp  # noqa: E402
from warehouse import WarehouseLookup  # noqa: E402

POLICIES, PACKS = str(CONTENT / "policies"), str(CONTENT / "semantic-packs")


def contracts() -> list[dict[str, Any]]:
    return [yaml.safe_load(p.read_text(encoding="utf-8")) for p in sorted((CONTENT / "workflows").glob("*.yaml"))]


def consistency(spec: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    agent = spec.get("agent") or {}
    approvers = spec.get("approvers") or []
    if not (CONTENT / str(agent.get("module", ""))).is_file():
        problems.append(f"agent module {agent.get('module')} does not exist")
    if agent.get("identity") in [a.get("identity") for a in approvers]:
        problems.append(f"{agent.get('identity')} is both the proposing agent and an approver")

    reads = spec.get("reads") or {}
    pack_path = CONTENT / str(reads.get("pack", ""))
    if not pack_path.is_file():
        problems.append(f"pack {reads.get('pack')} does not exist")
    else:
        known = {m["name"] for m in (yaml.safe_load(pack_path.read_text(encoding="utf-8")) or {}).get("metrics", [])}
        problems += [f"metric '{m}' is not defined in {reads['pack']}" for m in reads.get("metrics") or [] if m not in known]

    engine = PolicyEngine(POLICIES, PACKS)
    for action in spec.get("actions") or []:
        declared = engine.action(action)
        if declared is None:
            problems.append(f"action '{action}' is not declared in policies/")
            continue
        problems += engine.problems().get(action, [])
        if agent.get("role") not in (declared.get("allowed_roles") or []):
            problems.append(f"role '{agent.get('role')}' may not propose '{action}'")
        if not any(engine.may_approve(str(a.get("role")), action) for a in approvers):
            problems.append(f"nobody named in the contract may approve '{action}'")
    for approver in approvers:
        # Approvers may also rule by signing in, and a signed-in person only ever gets a role that approves.
        if not engine.approver_only(str(approver.get("role"))):
            problems.append(f"approver role '{approver.get('role')}' must approve some action and propose none")
    for step in spec.get("rehearsal") or []:
        if step.get("action") not in (spec.get("actions") or []):
            problems.append(f"rehearsal step '{step.get('name')}' uses an action the contract does not list")
    return problems


def matches(params: dict[str, Any], wanted: dict[str, Any]) -> bool:
    def same(a: Any, b: Any) -> bool:
        if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
            return abs(float(a) - float(b)) < 0.005
        return a == b
    return all(same(params.get(k), v) for k, v in wanted.items())


def rehearse(spec: dict[str, Any]) -> list[tuple[bool, str, str]]:
    """Run the agent's logic on certified evidence and decide each proposal. Returns (ok, name, detail)."""
    # The rehearsal's expectations rest on known incidents, so it reads the fixture when there is one.
    if os.environ.get("AOA_FIXTURE_DATABASE"):
        os.environ["AOA_DW_DATABASE"] = os.environ["AOA_FIXTURE_DATABASE"]
    import runtime

    module_path = CONTENT / spec["agent"]["module"]
    loaded = importlib.util.spec_from_file_location(module_path.stem, module_path)
    agent = importlib.util.module_from_spec(loaded)
    loaded.loader.exec_module(agent)

    found = runtime.certified_evidence(agent.certified_statements())
    evidence = {key: runtime.require_shape(agent.REQUIRED_COLUMNS, key, e) for key, e in found.items()}
    # What the gateway would have kept had the agent asked it: each certified metric as an answer.
    identity = spec["agent"]["identity"]
    answers = {}
    for key, metric in getattr(agent, "METRICS", {}).items():
        if key in evidence:
            e = evidence[key]
            e.answer_id, e.metric = f"rehearsal-{key}", metric
            answers[e.answer_id] = {"answer_id": e.answer_id, "identity": identity, "ts": stamp(SCENARIO_NOW),
                                    "sql": e.sql, "rows": e.rows, "truncated": False}
    # The gateway's engine and files, with a clean day, checking verified fields and answers against this warehouse.
    warehouse = WarehouseLookup.from_env()
    engine = PolicyEngine(POLICIES, PACKS, warehouse, warehouse.rows if warehouse else None)
    decided = [
        (action, params, engine.evaluate(identity, spec["agent"]["role"], action, params, SCENARIO_NOW, answers=answers))
        for action, params in agent.build_proposals(evidence)
    ]

    out: list[tuple[bool, str, str]] = []
    claimed: set[int] = set()
    for step in spec.get("rehearsal") or []:
        hits = [i for i, (action, params, _) in enumerate(decided)
                if action == step["action"] and matches(params, step.get("match") or {}) and i not in claimed]
        if len(hits) != 1:
            out.append((False, step["name"], f"expected exactly one proposal matching {step.get('match')}, found {len(hits)}"))
            continue
        claimed.add(hits[0])
        decision = decided[hits[0]][2]
        fragment = str(step.get("reason") or "")
        ok = decision.would_have == step["expect"] and (not fragment or any(fragment in r for r in decision.reasons))
        shadowed = decision.mode == "shadow" and decision.would_have == "AUTO_EXECUTE"
        detail = f"{decision.would_have}: " + ("Within every autonomous bound (shadow mode sends it to a human)."
                                              if shadowed else decision.reasons[0])
        out.append((ok, step["name"], detail if ok else f"expected {step['expect']}, got {detail}"))
    for i, (action, params, decision) in enumerate(decided):
        if i not in claimed:
            out.append((False, "no unexpected proposals", f"the agent also proposed {agent.headline(action, params)} ({decision.would_have})"))
    return out


def verify(static: bool) -> int:
    failures = 0
    found = contracts()
    for spec in found:
        print(f"\n{spec['name']}  ({spec.get('title')}; owner: {spec.get('owner')})")
        problems = consistency(spec)
        failures += len(problems)
        for problem in problems:
            print(f"  FAIL  consistent: {problem}")
        if not problems:
            print("  ok    contract, pack, policy and identities agree")
        if static or problems:
            continue
        for ok, name, detail in rehearse(spec):
            failures += not ok
            print(f"  {'ok  ' if ok else 'FAIL'}  rehearsal: {name}\n          {detail}")
    if not found:
        print("No contracts in workflows/.")
        return 1
    print(f"\n{'FAILED: ' + str(failures) + ' problem(s)' if failures else 'All workflow contracts verified.'}")
    return 1 if failures else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    v = sub.add_parser("verify", help="check the contracts and rehearse them on the synthetic warehouse")
    v.add_argument("--static", action="store_true", help="consistency checks only; do not touch the warehouse")
    return verify(parser.parse_args().static)


if __name__ == "__main__":
    sys.exit(main())

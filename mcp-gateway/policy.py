"""Policy-in-the-loop decisions for autonomous agent actions.

An agent that wants to *act* (move budget, nudge a queue) submits a proposal
here first. The decision is computed by this code from a YAML policy file, never
by a language model, and is one of:

    AUTO_EXECUTE  inside every bound: the agent may proceed without a human
    ESCALATE      well-formed but outside a bound: a human must approve
    DENY          not permitted at all (unknown action, wrong role, malformed)

Actions are *declared*, not coded. A policy file states the shape of a proposal
(``fields``), what makes it invalid (``deny_if``), the bounds inside which it may
run unattended (``auto_execute``, ``daily_total``, ``daily_count``), what makes
two proposals the same action on the same thing (``duplicate``), the evidence it
must carry (``evidence``) and who may approve an exception (``approver_roles``).
Adding a workflow therefore means adding YAML, not changing this module.

A proposal is decided once. When an agent proposes again what it has already
proposed, the caller passes the earlier decisions in (the gateway reads them
from its ledger) and the answer points at the earlier one: still waiting for a
human, so no second request is raised; or already carried out or rejected, so it
is refused. Nothing runs unattended twice because an agent ran twice.

Two things make a policy safe to change:

  scenarios  every action ships example proposals with the decision they must
             get; ``run_scenarios`` proves them, and proves every bound is
             tripped by at least one of them
  shadow     ``mode: shadow`` turns every would-be AUTO_EXECUTE into an ESCALATE
             while recording what would have happened, so a new workflow can be
             observed before it is trusted

Thresholds live in ``policies/*.yaml`` so they are reviewed and versioned like
code. Each decision carries the SHA-256 of the policy files that produced it.
"""

from __future__ import annotations

import calendar
import hashlib
import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

import yaml

AUTO_EXECUTE = "AUTO_EXECUTE"
ESCALATE = "ESCALATE"
DENY = "DENY"
VERDICTS = (AUTO_EXECUTE, ESCALATE, DENY)
MODES = ("enforce", "shadow")
EVIDENCE_FIELD = "evidence_sql"
FIELD_TYPES = ("string", "number", "boolean")
SHADOW_REASON = "Shadow mode: this would have been auto-executed. A human decides while the workflow earns autonomy."
TS_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


def stamp(now: float | None = None) -> str:
    return time.strftime(TS_FORMAT, time.gmtime(now))


def epoch(ts: str) -> float:
    return float(calendar.timegm(time.strptime(ts, TS_FORMAT)))


@dataclass
class Decision:
    decision: str
    action: str
    reasons: list[str]
    policy_version: str
    decision_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    escalate_to: str | None = None
    mode: str = "enforce"
    # The verdict before shadow mode was applied. Equal to `decision` when enforcing.
    would_have: str = ""
    # Which bounds this proposal tripped (internal: used to measure scenario coverage).
    tripped: list[str] = field(default_factory=list, repr=False)
    # The earlier decision this proposal repeats, when it is the same action on the same thing.
    repeat_of: str | None = None

    def __post_init__(self) -> None:
        self.would_have = self.would_have or self.decision

    def as_dict(self) -> dict[str, Any]:
        return {
            "decision_id": self.decision_id,
            "decision": self.decision,
            "action": self.action,
            "reasons": self.reasons,
            "escalate_to": self.escalate_to,
            "policy_version": self.policy_version,
            "mode": self.mode,
            "would_have": self.would_have,
            "repeat_of": self.repeat_of,
        }


def _number(value: Any) -> float | None:
    # bool is an int subclass; a True/False amount is malformed, not 1/0.
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if number == number and abs(number) != float("inf") else None


def _squash(sql: str) -> str:
    """Lower-case and drop all whitespace, so formatting cannot hide a predicate."""
    return re.sub(r"\s+", "", sql.lower())


class EvidenceGuards:
    """Certified-rule checks for evidence SQL, loaded from semantic-packs/*.yaml.

    A guard says: SQL that reads <table> must contain each <require> predicate.
    The check is textual and deliberately strict: an equivalent but differently
    written filter (an IN list, say) fails it, which escalates to a human rather
    than letting a possibly wrong number drive an action.
    """

    def __init__(self, packs_dir: str | None) -> None:
        self._dir = Path(packs_dir) if packs_dir else None
        self._stamp: tuple[tuple[str, float], ...] = ()
        self._guards: list[dict[str, Any]] = []

    def _load(self) -> None:
        files = sorted(self._dir.glob("*.yaml")) if self._dir and self._dir.is_dir() else []
        stamp = tuple((f.name, f.stat().st_mtime) for f in files)
        if stamp == self._stamp:
            return
        guards = []
        for f in files:
            for g in (yaml.safe_load(f.read_text(encoding="utf-8")) or {}).get("guards") or []:
                if isinstance(g, dict) and g.get("table") and g.get("require"):
                    guards.append({**g, "pack": f.name})
        self._guards, self._stamp = guards, stamp

    def violations(self, sql: str) -> list[str]:
        self._load()
        squashed = _squash(sql)
        found = []
        for g in self._guards:
            bare = str(g["table"]).split(".")[-1].lower()
            if not re.search(rf"\b{re.escape(bare)}\b", sql.lower()):
                continue
            missing = [r for r in g["require"] if _squash(str(r)) not in squashed]
            if missing:
                found.append(
                    f"Evidence SQL reads {g['table']} without the certified filter(s) "
                    f"{', '.join(missing)} ({g.get('rule', g['pack'])})."
                )
        return found


# --------------------------------------------------------------------------- #
# Declared actions
# --------------------------------------------------------------------------- #
def _field_rule(name: str, spec: dict[str, Any]) -> str:
    """The sentence a proposal is denied with when a field has the wrong shape."""
    kind = spec.get("type")
    if kind == "string":
        return f"{name} must be a non-empty string."
    if kind == "boolean":
        return f"{name} must be true or false."
    low = spec.get("min", spec.get("min_exclusive"))
    high = spec.get("max")
    if low is not None and high is not None:
        return f"{name} must be a number between {low:g} and {high:g}."
    if spec.get("min_exclusive") == 0:
        return f"{name} must be a positive number."
    if spec.get("min") == 0:
        return f"{name} must be a non-negative number."
    if spec.get("min_exclusive") is not None:
        return f"{name} must be a number above {spec['min_exclusive']:g}."
    if low is not None:
        return f"{name} must be a number of at least {low:g}."
    if high is not None:
        return f"{name} must be a number of at most {high:g}."
    return f"{name} must be a number."


def _field_ok(spec: dict[str, Any], value: Any) -> bool:
    kind = spec.get("type")
    if kind == "string":
        return isinstance(value, str) and bool(value.strip())
    if kind == "boolean":
        return isinstance(value, bool)
    number = _number(value)
    if number is None:
        return False
    if spec.get("min") is not None and number < spec["min"]:
        return False
    if spec.get("min_exclusive") is not None and number <= spec["min_exclusive"]:
        return False
    return not (spec.get("max") is not None and number > spec["max"])


def _bound_id(index: int, bound: dict[str, Any]) -> str:
    subject = bound.get("field") or "/".join(str(f) for f in bound.get("ratio_pct") or [])
    test = next((k for k in ("max", "min", "equals") if k in bound), "?")
    return f"auto_execute[{index}] {subject} {test}"


def validate_action(name: str, spec: Any) -> list[str]:
    """Problems that make an action's policy unusable. Empty when it is well formed."""
    if not isinstance(spec, dict):
        return [f"{name}: must be a mapping."]
    out: list[str] = []
    fields = spec.get("fields")
    if not isinstance(fields, dict) or not fields:
        return [f"{name}: 'fields' must declare the shape of a proposal."]
    for fname, fspec in fields.items():
        if not isinstance(fspec, dict) or fspec.get("type") not in FIELD_TYPES:
            out.append(f"{name}: field '{fname}' needs a type of {', '.join(FIELD_TYPES)}.")
        elif fspec["type"] == "number":
            for key in ("min", "max", "min_exclusive"):
                if key in fspec and _number(fspec[key]) is None:
                    out.append(f"{name}: field '{fname}' has a non-numeric '{key}'.")

    def numeric_field(fname: Any, where: str, required: bool = True) -> None:
        declared = fields.get(fname) if isinstance(fname, str) else None
        if not isinstance(declared, dict) or declared.get("type") != "number":
            out.append(f"{name}: {where} refers to '{fname}', which is not a declared number field.")
        elif required and declared.get("optional"):
            out.append(f"{name}: {where} refers to '{fname}', which must not be optional.")

    roles = [str(r) for r in spec.get("allowed_roles") or []]
    approvers = [str(r) for r in spec.get("approver_roles") or []]
    if not roles:
        out.append(f"{name}: 'allowed_roles' must name who may propose this action.")
    if not approvers:
        out.append(f"{name}: 'approver_roles' must name who may approve an escalation.")
    if set(roles) & set(approvers):
        out.append(f"{name}: a role may not both propose and approve ({', '.join(sorted(set(roles) & set(approvers)))}).")
    if spec.get("mode", "enforce") not in MODES:
        out.append(f"{name}: 'mode' must be one of {', '.join(MODES)}.")

    for i, rule in enumerate(spec.get("deny_if") or []):
        pair = (rule.get("differ") or rule.get("not_above")) if isinstance(rule, dict) else None
        if not isinstance(pair, list) or len(pair) != 2 or any(f not in fields for f in pair):
            out.append(f"{name}: deny_if[{i}] needs 'differ' or 'not_above' naming two declared fields.")
        elif isinstance(rule, dict) and rule.get("not_above"):
            for fname in pair:
                numeric_field(fname, f"deny_if[{i}]")

    for i, bound in enumerate(spec.get("auto_execute") or []):
        if not isinstance(bound, dict) or ("field" in bound) == ("ratio_pct" in bound):
            out.append(f"{name}: auto_execute[{i}] needs exactly one of 'field' or 'ratio_pct'.")
            continue
        tests = [k for k in ("max", "min", "equals") if k in bound]
        if len(tests) != 1:
            out.append(f"{name}: auto_execute[{i}] needs exactly one of 'max', 'min' or 'equals'.")
            continue
        if "ratio_pct" in bound:
            pair = bound["ratio_pct"]
            if not isinstance(pair, list) or len(pair) != 2:
                out.append(f"{name}: auto_execute[{i}] 'ratio_pct' needs two fields.")
            else:
                for fname in pair:
                    numeric_field(fname, f"auto_execute[{i}]")
        elif bound["field"] not in fields:
            out.append(f"{name}: auto_execute[{i}] refers to undeclared field '{bound['field']}'.")
        elif tests[0] != "equals":
            numeric_field(bound["field"], f"auto_execute[{i}]", required=False)
        if tests[0] != "equals" and _number(bound[tests[0]]) is None:
            out.append(f"{name}: auto_execute[{i}] has a non-numeric '{tests[0]}'.")

    total = spec.get("daily_total")
    if total is not None:
        if not isinstance(total, dict) or _number(total.get("max")) is None:
            out.append(f"{name}: 'daily_total' needs a field and a numeric max.")
        else:
            numeric_field(total.get("field"), "daily_total")
    count = spec.get("daily_count")
    if count is not None and (not isinstance(count, dict) or _number(count.get("max")) is None):
        out.append(f"{name}: 'daily_count' needs a numeric max.")
    duplicate = spec.get("duplicate")
    if duplicate is not None:
        same = duplicate.get("same") if isinstance(duplicate, dict) else None
        hours = _number(duplicate.get("within_hours")) if isinstance(duplicate, dict) else None
        if not isinstance(same, list) or not same or hours is None or hours <= 0:
            out.append(f"{name}: 'duplicate' needs 'same' (the fields that identify the target) and a positive 'within_hours'.")
        else:
            for fname in same:
                if not isinstance(fields.get(fname), dict) or fields[fname].get("optional"):
                    out.append(f"{name}: duplicate refers to '{fname}', which is not a declared required field.")
    return out


# --------------------------------------------------------------------------- #
# Repeats: the same action on the same thing is decided once
# --------------------------------------------------------------------------- #
OPEN, CLOSED = "open", "closed"


def _key(value: Any) -> Any:
    return value.strip().casefold() if isinstance(value, str) else value


def _standing(record: dict[str, Any], at: float) -> tuple[str, float, str] | None:
    """How an earlier decision stood at time ``at``: (open or closed, since when, in words).

    Open means a human has not ruled yet, or has approved and the agent has not
    carried it out. Closed means it ran or was rejected. None means it does not
    count: it was denied, or it failed and may be tried again. Rulings and
    outcomes later than ``at`` are ignored, so a replay sees what was known then.
    """
    if record.get("decision") == DENY:
        return None
    outcome = record.get("outcome") or {}
    if outcome and epoch(outcome["ts"]) <= at:
        if outcome.get("status") == "failed":
            return None
        return CLOSED, epoch(outcome["ts"]), f"was carried out at {outcome['ts']}"
    if record.get("decision") == AUTO_EXECUTE:
        return CLOSED, epoch(record["ts"]), f"was authorised at {record['ts']}"
    resolution = record.get("resolution") or {}
    if resolution and epoch(resolution["ts"]) <= at:
        if resolution.get("verdict") == "rejected":
            return CLOSED, epoch(resolution["ts"]), f"was rejected by {resolution.get('by')} at {resolution['ts']}"
        return OPEN, epoch(resolution["ts"]), f"was approved by {resolution.get('by')} at {resolution['ts']} and is waiting to be carried out"
    return OPEN, epoch(record["ts"]), f"has been waiting for a human since {record['ts']}"


def find_repeat(
    rule: dict[str, Any], identity: str, action: str, params: dict[str, Any],
    earlier: Iterable[dict[str, Any]], at: float,
) -> tuple[dict[str, Any], str, str] | None:
    """The earlier decision this proposal repeats: (record, open or closed, in words), or None.

    An earlier decision counts for as long as it is open, and for
    ``within_hours`` after it was carried out or rejected.
    """
    target = [_key(params.get(f)) for f in rule["same"]]
    window = float(rule["within_hours"]) * 3600
    found: tuple[dict[str, Any], str, str, float] | None = None
    for record in earlier:
        if record.get("action") != action or str(record.get("proposed_by", "")).lower() != identity.lower():
            continue
        if epoch(record["ts"]) > at or [_key((record.get("params") or {}).get(f)) for f in rule["same"]] != target:
            continue
        standing = _standing(record, at)
        if standing is None:
            continue
        state, since, words = standing
        if state == CLOSED and at - since > window:
            continue
        # The one whose standing changed most recently says the most about where things are.
        if found is None or since > found[3]:
            found = (record, state, words, since)
    return found[:3] if found else None


def _say(bound: dict[str, Any], default: str, **values: Any) -> str:
    template = bound.get("message")
    if not template:
        return default
    try:
        return str(template).format(**values)
    except (KeyError, IndexError, ValueError):
        return default


class PolicyEngine:
    def __init__(self, policy_dir: str, packs_dir: str | None = None) -> None:
        self._dir = Path(policy_dir)
        self._guards = EvidenceGuards(packs_dir)
        self._actions: dict[str, dict[str, Any]] = {}
        self._problems: dict[str, list[str]] = {}
        self._version = "none"
        self._stamp: tuple[tuple[str, float], ...] = ()
        # (identity, action, UTC day) -> [USD-or-unit total, count] auto-approved so far. In-memory.
        self._daily: dict[tuple[str, str, str], list[float]] = {}
        self._lock = threading.Lock()

    # -- loading ------------------------------------------------------------
    def _load_if_changed(self) -> None:
        files = sorted(self._dir.glob("*.yaml")) if self._dir.is_dir() else []
        stamp = tuple((f.name, f.stat().st_mtime) for f in files)
        if stamp == self._stamp:
            return
        actions: dict[str, dict[str, Any]] = {}
        problems: dict[str, list[str]] = {}
        digest = hashlib.sha256()
        for f in files:
            raw = f.read_bytes()
            digest.update(f.name.encode() + b"\0" + raw)
            doc = yaml.safe_load(raw) or {}
            for name, spec in (doc.get("actions") or {}).items():
                found = validate_action(str(name), spec)
                if found:
                    problems[str(name)] = found
                actions[str(name)] = spec if isinstance(spec, dict) else {}
        self._actions, self._problems, self._stamp = actions, problems, stamp
        self._version = digest.hexdigest()[:16] if files else "none"

    @property
    def version(self) -> str:
        self._load_if_changed()
        return self._version

    def describe(self) -> dict[str, Any]:
        self._load_if_changed()
        return {"policy_version": self._version, "actions": self._actions, "problems": self._problems}

    def action(self, name: str) -> dict[str, Any] | None:
        self._load_if_changed()
        return self._actions.get(name)

    def problems(self) -> dict[str, list[str]]:
        self._load_if_changed()
        return self._problems

    def may_approve(self, role: str, action: str) -> bool:
        spec = self.action(action) or {}
        return role in [str(r) for r in spec.get("approver_roles") or []]

    # -- evaluation ---------------------------------------------------------
    def evaluate(
        self, identity: str, role: str, action: str, params: dict[str, Any], now: float | None = None,
        earlier: Iterable[dict[str, Any]] = (),
    ) -> Decision:
        """Decide one proposal.

        ``now`` (epoch seconds) lets a replay use the original time. ``earlier``
        is what this identity has proposed before, as ledger records; without it
        a repeat cannot be recognised.
        """
        with self._lock:
            self._load_if_changed()
            spec = self._actions.get(action)
            if spec is None:
                return Decision(DENY, action, [f"No policy defines the action '{action}'."], self._version)
            if action in self._problems:
                return Decision(
                    DENY, action, [f"The policy for '{action}' is malformed: {self._problems[action][0]}"], self._version
                )
            mode = str(spec.get("mode", "enforce"))

            def deny(reason: str) -> Decision:
                return Decision(DENY, action, [reason], self._version, mode=mode)

            if role not in [str(r) for r in spec["allowed_roles"]]:
                return deny(f"Role '{role}' may not propose '{action}'.")

            fields: dict[str, dict[str, Any]] = spec["fields"]
            missing = [f for f, s in fields.items() if not s.get("optional") and params.get(f) in (None, "")]
            if missing:
                return deny(f"Missing required field(s): {', '.join(missing)}.")
            for fname, fspec in fields.items():
                if params.get(fname) is not None and not _field_ok(fspec, params[fname]):
                    return deny(_field_rule(fname, fspec))
            for rule in spec.get("deny_if") or []:
                if rule.get("differ"):
                    a, b = rule["differ"]
                    if params.get(a) == params.get(b):
                        return deny(_say(rule, f"{a} and {b} must differ."))
                else:
                    a, b = rule["not_above"]
                    if float(params[a]) > float(params[b]):
                        return deny(_say(rule, f"{a} must not exceed {b}."))

            rule = spec.get("duplicate")
            repeat = find_repeat(rule, identity, action, params, earlier, time.time() if now is None else now) if rule else None
            if repeat:
                record, state, words = repeat
                subject = ", ".join(f"{f} {params[f]}" for f in rule["same"])
                first = str(record["decision_id"])
                if state == OPEN:
                    return Decision(
                        ESCALATE, action,
                        [f"Already proposed: decision {first[:8]} for the same {subject} {words}. No new request was raised."],
                        self._version, escalate_to=spec.get("escalate_to"), mode=mode, tripped=["duplicate"], repeat_of=first,
                    )
                return Decision(
                    DENY, action,
                    [f"Already decided: decision {first[:8]} for the same {subject} {words}. "
                     f"The same action on the same target is decided once in {float(rule['within_hours']):g} hours."],
                    self._version, mode=mode, tripped=["duplicate"], repeat_of=first,
                )

            reasons, tripped = self._bounds(spec, params)

            evidence = spec.get("evidence") or {}
            if evidence.get("required", True) and params.get(EVIDENCE_FIELD) in (None, ""):
                reasons.append("No evidence SQL was attached, so the diagnosis cannot be audited.")
                tripped.append("evidence required")
            elif evidence.get("certified", True):
                broken = self._guards.violations(str(params.get(EVIDENCE_FIELD) or ""))
                reasons.extend(broken)
                tripped.extend(["evidence certified"] * bool(broken))

            day = time.strftime("%Y-%m-%d", time.gmtime(now))
            used = self._daily.get((identity, action, day), [0.0, 0.0])
            amount = 0.0
            total = spec.get("daily_total")
            if total:
                amount = float(params.get(total["field"]) or 0.0)
                if used[0] + amount > total["max"]:
                    reasons.append(_say(
                        total,
                        f"Would bring today's autonomous total of {total['field']} to {used[0] + amount:g}; "
                        f"the daily limit is {total['max']:g}.",
                        value=used[0] + amount, limit=total["max"],
                    ))
                    tripped.append("daily_total")
            count = spec.get("daily_count")
            if count and used[1] + 1 > count["max"]:
                reasons.append(_say(
                    count,
                    f"Would be autonomous action {used[1] + 1:g} today; the daily limit is {count['max']:g}.",
                    value=used[1] + 1, limit=count["max"],
                ))
                tripped.append("daily_count")

            if reasons:
                return Decision(
                    ESCALATE, action, reasons, self._version,
                    escalate_to=spec.get("escalate_to"), mode=mode, tripped=tripped,
                )
            # Counted in shadow mode too, so `would_have` stays faithful to what
            # enforcing the same policy would have done with the same proposals.
            self._daily[(identity, action, day)] = [used[0] + amount, used[1] + 1]
            if mode == "shadow":
                return Decision(
                    ESCALATE, action, [SHADOW_REASON], self._version,
                    escalate_to=spec.get("escalate_to"), mode=mode, would_have=AUTO_EXECUTE,
                )
            return Decision(AUTO_EXECUTE, action, ["Within every autonomous bound."], self._version, mode=mode)

    @staticmethod
    def _bounds(spec: dict[str, Any], params: dict[str, Any]) -> tuple[list[str], list[str]]:
        reasons: list[str] = []
        tripped: list[str] = []
        for index, bound in enumerate(spec.get("auto_execute") or []):
            if "ratio_pct" in bound:
                top, bottom = (float(params[f]) for f in bound["ratio_pct"])
                subject = " / ".join(bound["ratio_pct"])
                value: Any = top / bottom * 100 if bottom else float("inf")
            else:
                subject = bound["field"]
                value = params.get(subject)
                if value is None and spec["fields"][subject]["type"] == "boolean":
                    value = False
            if "equals" in bound:
                limit = bound["equals"]
                failed = value != limit
                default = f"{subject} must be {str(limit).lower() if isinstance(limit, bool) else limit} to run unattended."
            elif value is None:
                # An optional number that was not supplied cannot be shown to be inside a bound.
                limit = bound.get("max", bound.get("min"))
                failed, default = True, f"{subject} was not supplied, so its bound cannot be checked."
            elif "max" in bound:
                limit = bound["max"]
                failed = float(value) > limit
                default = f"{subject} is {float(value):g}; the autonomous limit is {limit:g}."
            else:
                limit = bound["min"]
                failed = float(value) < limit
                default = f"{subject} is {float(value):g}; the autonomous minimum is {limit:g}."
            if failed:
                reasons.append(_say(bound, default, value=value, limit=limit))
                tripped.append(_bound_id(index, bound))
        return reasons, tripped


# --------------------------------------------------------------------------- #
# Scenarios: the tests a policy carries with it
# --------------------------------------------------------------------------- #
# A fixed clock, so scenarios never straddle midnight and replays are repeatable.
SCENARIO_NOW = 1_700_000_000.0


def run_scenarios(policy_dir: str, packs_dir: str | None = None) -> list[dict[str, Any]]:
    """Run every action's ``example`` and ``scenarios``.

    Each action must ship an ``example`` proposal that is auto-executed, at least
    one scenario that escalates and one that is denied, a ``duplicate`` rule, and
    every bound it declares must be tripped by some scenario. Results are compared
    against the verdict *before* shadow mode, so switching ``mode`` never changes
    what passes.

    A scenario changes the example (``change``, ``remove``, ``role``) and may
    propose more than once: ``before`` lists changes proposed first, each as its
    own proposal; ``repeat`` proposes the scenario itself that many times; and
    ``after_hours`` makes the last proposal that much later.

    Returns one dict per check: {action, name, ok, detail}.
    """
    probe = PolicyEngine(policy_dir, packs_dir)
    results: list[dict[str, Any]] = []
    described = probe.describe()
    for action, problems in described["problems"].items():
        results.extend({"action": action, "name": "policy is well formed", "ok": False, "detail": p} for p in problems)

    for action, spec in described["actions"].items():
        if action in described["problems"]:
            continue
        example = spec.get("example")
        if not isinstance(example, dict):
            results.append({"action": action, "name": "example", "ok": False,
                            "detail": "No 'example' proposal. Every action needs one that is auto-executed."})
            continue
        role = str(spec["allowed_roles"][0])
        cases = [{"name": "example: " + str(spec.get("description") or action), "expect": AUTO_EXECUTE}]
        cases += [c for c in spec.get("scenarios") or [] if isinstance(c, dict)]
        seen: set[str] = set()
        tripped: set[str] = set()
        for case in cases:
            engine = PolicyEngine(policy_dir, packs_dir)   # fresh daily totals per scenario
            params = {**example, **(case.get("change") or {})}
            for gone in case.get("remove") or []:
                params.pop(gone, None)
            who, as_role = "scenario@example.com", str(case.get("role", role))
            earlier: list[dict[str, Any]] = []

            def propose(proposal: dict[str, Any], when: float) -> Decision:
                made = engine.evaluate(who, as_role, action, proposal, when, earlier)
                # Remembered as if enforcing, so the mode never changes what a scenario proves.
                earlier.append({"decision_id": made.decision_id, "ts": stamp(when), "proposed_by": who,
                                "action": action, "params": proposal, "decision": made.would_have})
                return made

            for prior in case.get("before") or []:
                propose({**params, **prior}, SCENARIO_NOW)
            times = int(case.get("repeat", 1))
            decision = None
            for turn in range(times):
                last = turn == times - 1
                decision = propose(params, SCENARIO_NOW + (float(case.get("after_hours", 0)) * 3600 if last else 0))
            assert decision is not None
            verdict, expect = decision.would_have, str(case.get("expect"))
            fragment = str(case.get("reason") or "")
            ok = verdict == expect and (not fragment or any(fragment in r for r in decision.reasons))
            seen.add(verdict)
            tripped.update(decision.tripped)
            shadowed = decision.mode == "shadow" and verdict == AUTO_EXECUTE
            detail = f"{verdict}: " + ("Within every autonomous bound (shadow mode sends it to a human)."
                                       if shadowed else decision.reasons[0])
            if not ok:
                detail = f"expected {expect}" + (f" with a reason containing '{fragment}'" if fragment else "") + f", got {detail}"
            results.append({"action": action, "name": str(case.get("name") or "unnamed scenario"), "ok": ok, "detail": detail})

        for needed in (ESCALATE, DENY):
            if needed not in seen:
                results.append({"action": action, "name": f"coverage: a scenario that ends in {needed}", "ok": False,
                                "detail": "No scenario shows this action being "
                                          + ("escalated." if needed == ESCALATE else "denied.")})
        if not spec.get("duplicate"):
            results.append({"action": action, "name": "duplicate", "ok": False,
                            "detail": "No 'duplicate' rule, so the same proposal made twice would be decided twice. "
                                      "Say which fields identify the target and for how long."})
        declared = [_bound_id(i, b) for i, b in enumerate(spec.get("auto_execute") or [])]
        declared += [k for k in ("daily_total", "daily_count", "duplicate") if spec.get(k)]
        evidence = spec.get("evidence") or {}
        declared += ["evidence required"] * bool(evidence.get("required", True))
        for bound in declared:
            if bound not in tripped:
                results.append({"action": action, "name": f"coverage: {bound}", "ok": False,
                                "detail": "No scenario trips this bound, so nothing shows it works."})
    return results

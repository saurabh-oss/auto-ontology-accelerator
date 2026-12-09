"""Policy-in-the-loop decisions for autonomous agent actions.

An agent that wants to *act* (move budget, pause a campaign) submits a proposal
here first. The decision is computed by this code from a YAML policy file, never
by a language model, and is one of:

    AUTO_EXECUTE  inside every bound: the agent may proceed without a human
    ESCALATE      well-formed but outside a bound: a human must approve
    DENY          not permitted at all (unknown action, wrong role, malformed)

Thresholds live in ``policies/*.yaml`` so they are reviewed and versioned like
code. Each decision carries the SHA-256 of the policy file that produced it.
"""

from __future__ import annotations

import hashlib
import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

AUTO_EXECUTE = "AUTO_EXECUTE"
ESCALATE = "ESCALATE"
DENY = "DENY"


@dataclass
class Decision:
    decision: str
    action: str
    reasons: list[str]
    policy_version: str
    decision_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    escalate_to: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "decision_id": self.decision_id,
            "decision": self.decision,
            "action": self.action,
            "reasons": self.reasons,
            "escalate_to": self.escalate_to,
            "policy_version": self.policy_version,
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


class PolicyEngine:
    def __init__(self, policy_dir: str, packs_dir: str | None = None) -> None:
        self._dir = Path(policy_dir)
        self._guards = EvidenceGuards(packs_dir)
        self._actions: dict[str, dict[str, Any]] = {}
        self._version = "none"
        self._stamp: tuple[tuple[str, float], ...] = ()
        # (identity, action, UTC day) -> USD auto-approved so far. In-memory.
        self._daily: dict[tuple[str, str, str], float] = {}
        self._lock = threading.Lock()

    # -- loading ------------------------------------------------------------
    def _load_if_changed(self) -> None:
        files = sorted(self._dir.glob("*.yaml")) if self._dir.is_dir() else []
        stamp = tuple((f.name, f.stat().st_mtime) for f in files)
        if stamp == self._stamp:
            return
        actions: dict[str, dict[str, Any]] = {}
        digest = hashlib.sha256()
        for f in files:
            raw = f.read_bytes()
            digest.update(f.name.encode() + b"\0" + raw)
            doc = yaml.safe_load(raw) or {}
            for name, spec in (doc.get("actions") or {}).items():
                if isinstance(spec, dict):
                    actions[str(name)] = spec
        self._actions, self._stamp = actions, stamp
        self._version = digest.hexdigest()[:16] if files else "none"

    @property
    def version(self) -> str:
        self._load_if_changed()
        return self._version

    def describe(self) -> dict[str, Any]:
        self._load_if_changed()
        return {"policy_version": self._version, "actions": self._actions}

    # -- evaluation ---------------------------------------------------------
    def evaluate(self, identity: str, role: str, action: str, params: dict[str, Any]) -> Decision:
        with self._lock:
            self._load_if_changed()
            spec = self._actions.get(action)
            if spec is None:
                return Decision(DENY, action, [f"No policy defines the action '{action}'."], self._version)

            allowed_roles = [str(r) for r in spec.get("allowed_roles") or []]
            if allowed_roles and role not in allowed_roles:
                return Decision(DENY, action, [f"Role '{role}' may not propose '{action}'."], self._version)

            missing = [f for f in spec.get("required_fields") or [] if params.get(f) in (None, "")]
            if missing:
                return Decision(DENY, action, [f"Missing required field(s): {', '.join(missing)}."], self._version)

            handler = getattr(self, f"_check_{spec.get('kind', action)}", None)
            if handler is None:
                return Decision(DENY, action, [f"No evaluator for action kind '{spec.get('kind', action)}'."], self._version)

            verdict, reasons = handler(identity, action, spec.get("auto_execute") or {}, params)
            return Decision(
                verdict, action, reasons, self._version,
                escalate_to=spec.get("escalate_to") if verdict == ESCALATE else None,
            )

    def _check_budget_shift(
        self, identity: str, action: str, limits: dict[str, Any], p: dict[str, Any]
    ) -> tuple[str, list[str]]:
        amount = _number(p.get("shift_amount_usd"))
        confidence = _number(p.get("confidence_score"))
        source_budget = _number(p.get("source_budget_usd"))
        if amount is None or amount <= 0:
            return DENY, ["shift_amount_usd must be a positive number."]
        if confidence is None or not 0 <= confidence <= 1:
            return DENY, ["confidence_score must be a number between 0 and 1."]
        if source_budget is None or source_budget <= 0:
            return DENY, ["source_budget_usd must be a positive number."]
        if p.get("source_campaign") == p.get("target_campaign"):
            return DENY, ["source_campaign and target_campaign must differ."]
        if amount > source_budget:
            return DENY, ["shift_amount_usd exceeds the source campaign's budget."]

        reasons: list[str] = []
        max_usd = _number(limits.get("max_shift_usd"))
        if max_usd is not None and amount > max_usd:
            reasons.append(f"Shift ${amount:,.2f} exceeds the autonomous cap of ${max_usd:,.2f}.")
        max_pct = _number(limits.get("max_shift_pct_of_source_budget"))
        pct = amount / source_budget * 100
        if max_pct is not None and pct > max_pct:
            reasons.append(f"Shift is {pct:.1f}% of the source budget; the autonomous limit is {max_pct:g}%.")
        min_conf = _number(limits.get("min_confidence"))
        if min_conf is not None and confidence < min_conf:
            reasons.append(f"Confidence {confidence:.2f} is below the required {min_conf:.2f}.")
        if p.get("touches_pii_segment") and limits.get("escalate_if_pii_segment", True):
            reasons.append("The action targets an audience segment built on restricted PII.")
        if p.get("evidence_sql") in (None, "") and limits.get("require_evidence_sql", True):
            reasons.append("No evidence SQL was attached, so the diagnosis cannot be audited.")
        elif limits.get("require_certified_evidence", True):
            reasons.extend(self._guards.violations(str(p.get("evidence_sql") or "")))

        day = time.strftime("%Y-%m-%d", time.gmtime())
        key = (identity, action, day)
        spent = self._daily.get(key, 0.0)
        max_daily = _number(limits.get("max_daily_total_usd"))
        if max_daily is not None and spent + amount > max_daily:
            reasons.append(
                f"Would bring today's autonomous total to ${spent + amount:,.2f}; the daily limit is ${max_daily:,.2f}."
            )

        if reasons:
            return ESCALATE, reasons
        self._daily[key] = spent + amount
        return AUTO_EXECUTE, ["Within every autonomous bound."]

    def _check_campaign_pause(
        self, identity: str, action: str, limits: dict[str, Any], p: dict[str, Any]
    ) -> tuple[str, list[str]]:
        confidence = _number(p.get("confidence_score"))
        daily_spend = _number(p.get("campaign_daily_spend_usd"))
        if confidence is None or not 0 <= confidence <= 1:
            return DENY, ["confidence_score must be a number between 0 and 1."]
        if daily_spend is None or daily_spend < 0:
            return DENY, ["campaign_daily_spend_usd must be a non-negative number."]

        reasons: list[str] = []
        max_spend = _number(limits.get("max_campaign_daily_spend_usd"))
        if max_spend is not None and daily_spend > max_spend:
            reasons.append(
                f"Campaign spends ${daily_spend:,.2f}/day; campaigns above ${max_spend:,.2f}/day need a human to pause."
            )
        min_conf = _number(limits.get("min_confidence"))
        if min_conf is not None and confidence < min_conf:
            reasons.append(f"Confidence {confidence:.2f} is below the required {min_conf:.2f}.")
        if p.get("evidence_sql") in (None, "") and limits.get("require_evidence_sql", True):
            reasons.append("No evidence SQL was attached, so the diagnosis cannot be audited.")
        elif limits.get("require_certified_evidence", True):
            reasons.extend(self._guards.violations(str(p.get("evidence_sql") or "")))
        return (ESCALATE, reasons) if reasons else (AUTO_EXECUTE, ["Within every autonomous bound."])

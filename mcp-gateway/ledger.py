"""The decision ledger: what was proposed, what policy said, who ruled, what happened.

Every proposal an agent submits is recorded with the policy decision it got.
An escalation then waits for a named approver; an auto-executed or approved
action waits for the agent to report what it did. That record is what an
enterprise needs in order to trust an agent with more:

    proposed -> (ESCALATE) -> resolved by a human -> outcome
    proposed -> (AUTO_EXECUTE) -------------------> outcome
    proposed -> (DENY)

A proposal that repeats one still waiting for a human does not get a second
record: the first one notes that it was asked for again (``repeated``).

``scorecard`` summarises it per action. ``replay`` re-runs the recorded
proposals against a *candidate* policy and reports which escalations would have
run unattended and how the approvers actually ruled on them - the evidence for
widening (or tightening) a bound before anyone edits a live threshold.

Storage is an append-only JSON-lines file of events, folded into memory at
start. One gateway process; a multi-replica deployment needs a shared store.

Proposals are stored redacted, so an e-mail address that names a target reads
``[redacted-email]``. Each proposal therefore also carries ``keys``: a keyed
digest of every declared field, made with a secret kept beside the ledger
(``decisions.key``), and repeats are recognised by those. The secret never
leaves the gateway, so the digests cannot be matched against guessed addresses.
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import threading
from pathlib import Path
from typing import Any, Callable, Iterable

from policy import AGREES, AUTO_EXECUTE, DENY, EVIDENCE_FIELD, ESCALATE, Decision, PolicyEngine, epoch, fingerprint
from policy import stamp as _stamp

logger = logging.getLogger("aoa.gateway")

PENDING, APPROVED, REJECTED = "pending", "approved", "rejected"
AUTHORISED, DENIED, EXECUTED, FAILED = "authorised", "denied", "executed", "failed"


class LedgerError(Exception):
    """A ledger operation that is not allowed in the record's current state."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def status_of(record: dict[str, Any]) -> str:
    if record.get("outcome"):
        return str(record["outcome"]["status"])
    if record["decision"] == DENY:
        return DENIED
    if record["decision"] == AUTO_EXECUTE:
        return AUTHORISED
    resolution = record.get("resolution")
    return str(resolution["verdict"]) if resolution else PENDING


def view(record: dict[str, Any]) -> dict[str, Any]:
    """A record as callers see it: with its status and whether it may be carried out now."""
    status = status_of(record)
    shown = {k: v for k, v in record.items() if k != "keys"}
    return {**shown, "status": status, "executable": status in (AUTHORISED, APPROVED)}


def _secret(path: Path | None) -> bytes:
    """The key the ledger's fingerprints are made with: read from beside the ledger, or
    created there once. Without a ledger file, one for this process only."""
    if path is None:
        return secrets.token_bytes(32)
    key_file = path.with_suffix(".key")
    try:
        fd = os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return bytes.fromhex(key_file.read_text(encoding="ascii").strip())
    with os.fdopen(fd, "w", encoding="ascii") as handle:
        key = secrets.token_bytes(32)
        handle.write(key.hex())
    return key


class DecisionLedger:
    def __init__(self, path: str | None) -> None:
        self._path = Path(path) if path else None
        self._lock = threading.Lock()
        self._records: dict[str, dict[str, Any]] = {}
        if self._path:
            try:
                self._path.parent.mkdir(parents=True, exist_ok=True)
                self._secret = _secret(self._path)
            except (OSError, ValueError) as exc:
                logger.error("ledger directory or key unavailable (%s); decisions are kept in memory only", exc)
                self._path = None
        if not self._path:
            self._secret = _secret(None)
            return
        self._records = load(self._path)

    def keys(self, params: dict[str, Any]) -> dict[str, str]:
        """Fingerprints of a proposal's fields, computed before redaction (see the module notes)."""
        return {str(f): fingerprint(self._secret, v) for f, v in params.items()
                if f != EVIDENCE_FIELD and isinstance(v, (str, int, float))}

    # -- writes -------------------------------------------------------------
    def _append(self, event: dict[str, Any]) -> None:
        apply(self._records, event)
        if not self._path:
            return
        try:
            with self._path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(event, separators=(",", ":"), default=str) + "\n")
        except OSError as exc:
            logger.error("ledger write failed: %s", exc)

    def propose(self, decision: Decision, identity: str, role: str, params: dict[str, Any],
                keys: dict[str, str] | None = None) -> dict[str, Any]:
        with self._lock:
            self._append({
                "event": "proposed", "ts": _stamp(), "decision_id": decision.decision_id,
                "proposed_by": identity, "role": role, "action": decision.action, "params": params,
                "keys": keys or {},
                "decision": decision.decision, "would_have": decision.would_have, "mode": decision.mode,
                "reasons": decision.reasons, "escalate_to": decision.escalate_to,
                "policy_version": decision.policy_version, "repeat_of": decision.repeat_of,
            })
            return view(self._records[decision.decision_id])

    def repeated(self, decision_id: str) -> dict[str, Any]:
        """Note that an open decision was proposed again. No new decision is made."""
        with self._lock:
            record = self._require(decision_id)
            self._append({"event": "repeated", "ts": _stamp(), "decision_id": decision_id})
            return view(record)

    def resolve(self, decision_id: str, by: str, verdict: str, note: str) -> dict[str, Any]:
        with self._lock:
            record = self._require(decision_id)
            if record["decision"] != ESCALATE:
                raise LedgerError(409, "not_escalated", "Only an escalated decision can be approved or rejected.")
            if record.get("resolution"):
                raise LedgerError(409, "already_resolved", f"Already {record['resolution']['verdict']} by {record['resolution']['by']}.")
            self._append({"event": "resolved", "ts": _stamp(), "decision_id": decision_id,
                          "by": by, "verdict": verdict, "note": note})
            return view(record)

    def outcome(self, decision_id: str, by: str, status: str, detail: str) -> dict[str, Any]:
        with self._lock:
            record = self._require(decision_id)
            if record.get("outcome"):
                raise LedgerError(409, "outcome_recorded", "An outcome has already been recorded for this decision.")
            if status_of(record) not in (AUTHORISED, APPROVED):
                raise LedgerError(
                    409, "not_executable",
                    f"This decision is {status_of(record)}; only an auto-executed or approved action may be carried out.",
                )
            self._append({"event": "outcome", "ts": _stamp(), "decision_id": decision_id,
                          "by": by, "status": status, "detail": detail})
            return view(record)

    # -- reads --------------------------------------------------------------
    def _require(self, decision_id: str) -> dict[str, Any]:
        record = self._records.get(decision_id)
        if record is None:
            raise LedgerError(404, "unknown_decision", "No decision with that id.")
        return record

    def get(self, decision_id: str) -> dict[str, Any]:
        with self._lock:
            return view(self._require(decision_id))

    def records(self, visible: Callable[[dict[str, Any]], bool], status: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            found = [view(r) for r in self._records.values() if visible(r)]
        return [r for r in found if status in (None, "", "all") or r["status"] == status]

    def earlier(self, identity: str, action: str) -> list[dict[str, Any]]:
        """What ``identity`` has proposed for ``action`` before, as stored, fingerprints included."""
        with self._lock:
            return [dict(r) for r in self._records.values()
                    if r["action"] == action and str(r["proposed_by"]).lower() == identity.lower()]


def apply(records: dict[str, dict[str, Any]], event: dict[str, Any]) -> None:
    """Fold one event into the in-memory records."""
    decision_id = str(event.get("decision_id") or "")
    kind = event.get("event")
    body = {k: v for k, v in event.items() if k not in ("event", "decision_id")}
    if kind == "proposed":
        records[decision_id] = {"decision_id": decision_id, **body}
    elif decision_id in records and kind == "resolved":
        records[decision_id]["resolution"] = body
    elif decision_id in records and kind == "outcome":
        records[decision_id]["outcome"] = body
    elif decision_id in records and kind == "repeated":
        records[decision_id]["repeats"] = int(records[decision_id].get("repeats", 0)) + 1
        records[decision_id]["last_repeated"] = event.get("ts")


def load(path: Path) -> dict[str, dict[str, Any]]:
    records: dict[str, dict[str, Any]] = {}
    if not path.exists():
        return records
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            apply(records, json.loads(line))
        except ValueError:
            logger.error("ledger %s line %d is not JSON; skipped", path, number)
    return records


# --------------------------------------------------------------------------- #
# Reading the record: how much autonomy has been earned
# --------------------------------------------------------------------------- #
def scorecard(records: Iterable[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Per action: what was proposed, what ran alone, and how humans ruled on the rest."""
    out: dict[str, dict[str, Any]] = {}
    for record in records:
        row = out.setdefault(record["action"], {
            "proposed": 0, "auto_executed": 0, "escalated": 0, "denied": 0,
            "approved": 0, "rejected": 0, "pending": 0, "executed": 0, "failed": 0,
            "shadowed": 0, "shadow_approved": 0, "shadow_rejected": 0,
            "repeats_refused": 0, "repeats_folded": 0,
        })
        row["proposed"] += 1
        row["repeats_refused"] += bool(record.get("repeat_of"))
        row["repeats_folded"] += int(record.get("repeats", 0))
        verdict = (record.get("resolution") or {}).get("verdict")
        if record["decision"] == AUTO_EXECUTE:
            row["auto_executed"] += 1
        elif record["decision"] == DENY:
            row["denied"] += 1
        else:
            row["escalated"] += 1
            row[verdict or PENDING] += 1
            if record.get("would_have") == AUTO_EXECUTE:
                # Shadow mode: policy would have let it run. Human rulings on
                # these are the direct measure of whether the bounds are right.
                row["shadowed"] += 1
                if verdict:
                    row[f"shadow_{verdict}"] += 1
        outcome = (record.get("outcome") or {}).get("status")
        if outcome in (EXECUTED, FAILED):
            row[outcome] += 1
    for row in out.values():
        ruled = row["approved"] + row["rejected"]
        row["approval_rate"] = round(row["approved"] / ruled, 3) if ruled else None
        shadow_ruled = row["shadow_approved"] + row["shadow_rejected"]
        row["shadow_agreement"] = round(row["shadow_approved"] / shadow_ruled, 3) if shadow_ruled else None
    return out


def _as_recorded(reasons: list[str]) -> Callable[[str, str, dict[str, Any]], Any]:
    def lookup(field: str, sql: str, args: dict[str, Any]) -> Any:
        doubted = any(r.startswith((f"{field} is ", f"{field} could not be checked", f"The warehouse has no {field} "))
                      for r in reasons)
        return None if doubted else AGREES
    return lookup


def replay(records: Iterable[dict[str, Any]], policy_dir: str, packs_dir: str | None = None) -> dict[str, dict[str, Any]]:
    """Re-decide every recorded proposal under the policy files in ``policy_dir``.

    Proposals are replayed in their original order and at their original time, so
    daily totals accumulate and repeats are recognised as they would have been.
    Compares the verdict before shadow mode on both sides, so the answer is about
    the bounds, not the mode: what the candidate would have run unattended is
    treated as done when it was proposed, and what it would have sent to a human
    keeps the ruling that human actually gave.

    The warehouse is not asked again: a verified field counts as confirmed
    unless the original decision recorded that the warehouse disagreed or could
    not be asked, in which case it still does.
    """
    engine = PolicyEngine(policy_dir, packs_dir)
    out: dict[str, dict[str, Any]] = {}
    history: list[dict[str, Any]] = []
    for record in sorted(records, key=lambda r: r["ts"]):
        was = record.get("would_have") or record["decision"]
        engine._lookup = _as_recorded(record.get("reasons") or [])
        now = engine.evaluate(
            record["proposed_by"], record["role"], record["action"], record.get("params") or {}, epoch(record["ts"]),
            history, record.get("keys") or {},
        ).would_have
        kept = ("resolution", "outcome") if now == ESCALATE and record["decision"] == ESCALATE else ()
        history.append({
            "decision_id": record["decision_id"], "ts": record["ts"], "proposed_by": record["proposed_by"],
            "action": record["action"], "params": record.get("params") or {}, "keys": record.get("keys") or {},
            "decision": now,
            **{k: record[k] for k in kept if record.get(k)},
        })
        row = out.setdefault(record["action"], {
            "replayed": 0, "unchanged": 0,
            "newly_autonomous": {"count": 0, "approved": 0, "rejected": 0, "pending": 0, "rejected_ids": []},
            "newly_escalated": 0, "newly_refused": 0, "other_changes": 0,
        })
        row["replayed"] += 1
        if now == was:
            row["unchanged"] += 1
        elif was == ESCALATE and now == AUTO_EXECUTE:
            verdict = (record.get("resolution") or {}).get("verdict") or PENDING
            widened = row["newly_autonomous"]
            widened["count"] += 1
            widened[verdict] += 1
            if verdict == REJECTED:
                widened["rejected_ids"].append(record["decision_id"])
        elif was == AUTO_EXECUTE and now == ESCALATE:
            row["newly_escalated"] += 1
        elif now == DENY:
            row["newly_refused"] += 1
        else:
            row["other_changes"] += 1
    return out

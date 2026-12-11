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

An escalation may need several approvers (``approvals_required``): each approval
is a ``resolved`` event, and the record is approved when enough different
people have approved; one rejection closes it. An escalation that names an
``expires`` time and is not ruled on by then is ``expired``: it can no longer be
approved, and the same proposal is decided afresh. An action the gateway carries
out through a connector is ``dispatched`` first, then gets its outcome.

The ledger also keeps the answers the gateway gave agents (``answered``): the SQL
and the rows, so a proposal can rest on an answer the gateway saw rather than
on what the agent says it was told.

``scorecard`` summarises it per action. ``replay`` re-runs the recorded
proposals against a *candidate* policy and reports which escalations would have
run unattended and how the approvers actually ruled on them - the evidence for
widening (or tightening) a bound before anyone edits a live threshold.

Storage is a sequence of append-only events, folded into memory: a JSON-lines
file for one gateway, or PostgreSQL for several sharing one record (see
``ledger_store``). A read-decide-write runs inside :meth:`DecisionLedger.deciding`,
which with Postgres holds a lock every gateway respects and first folds in what
the others wrote.

Proposals are stored redacted, so an e-mail address that names a target reads
``[redacted-email]``. Each proposal therefore also carries ``keys``: a keyed
digest of every declared field, made with a secret kept beside the ledger
(``decisions.key``), and repeats are recognised by those. The secret never
leaves the gateway, so the digests cannot be matched against guessed addresses.
"""

from __future__ import annotations

import logging
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator

from ledger_store import FileStore, PostgresStore, StoreError, read_events
from policy import (AGREES, AUTO_EXECUTE, DENY, ESCALATE, RESERVED_FIELDS, Decision, PolicyEngine, answer_kind, epoch,
                    fingerprint)
from policy import stamp as _stamp

logger = logging.getLogger("aoa.gateway")

PENDING, APPROVED, REJECTED, EXPIRED = "pending", "approved", "rejected", "expired"
AUTHORISED, DENIED, EXECUTED, FAILED, DISPATCHED = "authorised", "denied", "executed", "failed", "dispatched"
# Answers older than this are dropped from memory: no proposal may rest on one that old.
ANSWER_KEPT_S = 7 * 24 * 3600


class LedgerError(Exception):
    """A ledger operation that is not allowed in the record's current state."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def status_of(record: dict[str, Any], now: float | None = None) -> str:
    if record.get("outcome"):
        return str(record["outcome"]["status"])
    if record.get("dispatched"):
        return DISPATCHED
    if record["decision"] == DENY:
        return DENIED
    if record["decision"] == AUTO_EXECUTE:
        return AUTHORISED
    resolution = record.get("resolution")
    if resolution:
        return str(resolution["verdict"])
    if record.get("expires") and epoch(record["expires"]) <= (time.time() if now is None else now):
        return EXPIRED
    return PENDING


def view(record: dict[str, Any]) -> dict[str, Any]:
    """A record as callers see it: with its status and whether it may be carried out now."""
    status = status_of(record)
    shown = {k: v for k, v in record.items() if k != "keys"}
    shown.setdefault("approvals_required", 1)
    shown.setdefault("approvals", [])
    shown.setdefault("executed_by", "agent")
    return {**shown, "status": status, "executable": status in (AUTHORISED, APPROVED)}


UNAVAILABLE = "The decision ledger cannot be reached, so nothing was decided or recorded."


class DecisionLedger:
    def __init__(self, path: str | None, store: FileStore | PostgresStore | None = None) -> None:
        """``path`` is the file ledger; ``store`` replaces it (Postgres imports ``path`` once)."""
        self._store = store or FileStore(path)
        self._lock = threading.RLock()
        self._records: dict[str, dict[str, Any]] = {}
        self._answers: dict[str, dict[str, Any]] = {}
        self._secret, events = self._store.open()
        for event in events:
            apply(self._records, event, self._answers)
        self._forget_old_answers()

    @property
    def store(self) -> str:
        return self._store.kind

    def _catch_up(self) -> None:
        """Fold in what other gateways sharing the store have written."""
        for event in self._store.since():
            apply(self._records, event, self._answers)

    def _forget_old_answers(self) -> None:
        cutoff = time.time() - ANSWER_KEPT_S
        for answer_id in [a for a, r in self._answers.items() if epoch(r["ts"]) < cutoff]:
            del self._answers[answer_id]

    @contextmanager
    def deciding(self) -> Iterator[None]:
        """One read-decide-write at a time: in this process, and across every gateway
        sharing the store. Reentrant, so the gateway can hold it around a whole
        proposal while the writes inside take it again."""
        with self._lock:
            try:
                with self._store.exclusive():
                    self._catch_up()
                    yield
            except StoreError as exc:
                logger.error("ledger: %s", exc)
                if self._store.kind == "postgres":
                    # A write may have failed after memory was updated: read the record again.
                    self._store.rewind()
                    self._records = {}
                    try:
                        self._catch_up()
                    except StoreError:
                        pass
                raise LedgerError(503, "ledger_unavailable", UNAVAILABLE) from exc

    def _read(self) -> None:
        try:
            self._catch_up()
        except StoreError as exc:
            logger.error("ledger: %s", exc)
            raise LedgerError(503, "ledger_unavailable", UNAVAILABLE) from exc

    def keys(self, params: dict[str, Any]) -> dict[str, str]:
        """Fingerprints of a proposal's fields, computed before redaction (see the module notes)."""
        return {str(f): fingerprint(self._secret, v) for f, v in params.items()
                if f not in RESERVED_FIELDS and isinstance(v, (str, int, float))}

    # -- writes -------------------------------------------------------------
    def _append(self, event: dict[str, Any]) -> None:
        """Write first, then fold in: a write that fails leaves memory as it was."""
        self._store.append(event)
        apply(self._records, event, self._answers)

    def propose(self, decision: Decision, identity: str, role: str, params: dict[str, Any],
                keys: dict[str, str] | None = None) -> dict[str, Any]:
        with self.deciding():
            self._append({
                "event": "proposed", "ts": _stamp(), "decision_id": decision.decision_id,
                "proposed_by": identity, "role": role, "action": decision.action, "params": params,
                "keys": keys or {},
                "decision": decision.decision, "would_have": decision.would_have, "mode": decision.mode,
                "reasons": decision.reasons, "escalate_to": decision.escalate_to,
                "policy_version": decision.policy_version, "repeat_of": decision.repeat_of,
                "approvals_required": decision.approvals_required, "expires": decision.expires,
                "executed_by": decision.executed_by,
            })
            return view(self._records[decision.decision_id])

    def answered(self, answer_id: str, identity: str, source: str, sql: str, rows: list[dict[str, Any]],
                 truncated: bool, metric: str | None = None) -> None:
        """Keep an answer the gateway gave ``identity``, so a proposal can cite it."""
        with self.deciding():
            event = {"event": "answered", "ts": _stamp(), "answer_id": answer_id, "identity": identity,
                     "source": source, "sql": sql, "rows": rows, "truncated": truncated}
            if metric:
                event["metric"] = metric
            self._append(event)
            self._forget_old_answers()

    def answers_for(self, identity: str) -> dict[str, dict[str, Any]]:
        """The answers the gateway gave ``identity`` that a proposal may still cite."""
        with self._lock:
            self._read()
            return {a: dict(r) for a, r in self._answers.items() if str(r["identity"]).lower() == identity.lower()}

    def repeated(self, decision_id: str) -> dict[str, Any]:
        """Note that an open decision was proposed again. No new decision is made."""
        with self.deciding():
            record = self._require(decision_id)
            self._append({"event": "repeated", "ts": _stamp(), "decision_id": decision_id})
            return view(record)

    def resolve(self, decision_id: str, by: str, verdict: str, note: str) -> dict[str, Any]:
        with self.deciding():
            record = self._require(decision_id)
            if record["decision"] != ESCALATE:
                raise LedgerError(409, "not_escalated", "Only an escalated decision can be approved or rejected.")
            if record.get("resolution"):
                raise LedgerError(409, "already_resolved", f"Already {record['resolution']['verdict']} by {record['resolution']['by']}.")
            if status_of(record) == EXPIRED:
                raise LedgerError(409, "expired", f"This escalation expired at {record['expires']} without a ruling; "
                                                  "the agent's next proposal is decided afresh.")
            if any(str(a.get("by", "")).lower() == by.lower() for a in record.get("approvals") or []):
                raise LedgerError(409, "already_approved", "You have already approved this; it needs another approver.")
            self._append({"event": "resolved", "ts": _stamp(), "decision_id": decision_id,
                          "by": by, "verdict": verdict, "note": note})
            return view(record)

    def dispatch(self, decision_id: str, by: str) -> dict[str, Any]:
        """Mark an executable action as handed to its connector, so it is carried out once."""
        with self.deciding():
            record = self._require(decision_id)
            if status_of(record) not in (AUTHORISED, APPROVED):
                raise LedgerError(
                    409, "not_executable",
                    f"This decision is {status_of(record)}; only an auto-executed or approved action may be carried out.",
                )
            self._append({"event": "dispatched", "ts": _stamp(), "decision_id": decision_id, "by": by})
            return view(record)

    def outcome(self, decision_id: str, by: str, status: str, detail: str, dispatched: bool = False) -> dict[str, Any]:
        """Record what happened. ``dispatched`` is the gateway reporting its own connector's result."""
        with self.deciding():
            record = self._require(decision_id)
            if record.get("outcome"):
                raise LedgerError(409, "outcome_recorded", "An outcome has already been recorded for this decision.")
            if record.get("dispatched") and not dispatched:
                raise LedgerError(409, "dispatched", "The gateway carried this action out and records its outcome itself.")
            if status_of(record) not in ((DISPATCHED,) if dispatched else (AUTHORISED, APPROVED)):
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
            self._read()
            return view(self._require(decision_id))

    def records(self, visible: Callable[[dict[str, Any]], bool], status: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            self._read()
            found = [view(r) for r in self._records.values() if visible(r)]
        return [r for r in found if status in (None, "", "all") or r["status"] == status]

    def earlier(self, identity: str, action: str) -> list[dict[str, Any]]:
        """What ``identity`` has proposed for ``action`` before, as stored, fingerprints included."""
        with self._lock:
            self._read()
            return [dict(r) for r in self._records.values()
                    if r["action"] == action and str(r["proposed_by"]).lower() == identity.lower()]


def apply(records: dict[str, dict[str, Any]], event: dict[str, Any],
          answers: dict[str, dict[str, Any]] | None = None) -> None:
    """Fold one event into the in-memory records (and the answers, when given)."""
    decision_id = str(event.get("decision_id") or "")
    kind = event.get("event")
    body = {k: v for k, v in event.items() if k not in ("event", "decision_id")}
    if kind == "answered":
        if answers is not None and event.get("answer_id"):
            answers[str(event["answer_id"])] = body
    elif kind == "proposed":
        records[decision_id] = {"decision_id": decision_id, **body}
    elif decision_id in records and kind == "resolved":
        record = records[decision_id]
        if record.get("resolution"):
            return
        if body.get("verdict") == APPROVED:
            record["approvals"] = [*(record.get("approvals") or []), body]
        # Approved once enough different people have; rejected by anyone.
        if body.get("verdict") != APPROVED or len(record["approvals"]) >= int(record.get("approvals_required") or 1):
            record["resolution"] = body
    elif decision_id in records and kind == "dispatched":
        records[decision_id]["dispatched"] = body
    elif decision_id in records and kind == "outcome":
        records[decision_id]["outcome"] = body
    elif decision_id in records and kind == "repeated":
        records[decision_id]["repeats"] = int(records[decision_id].get("repeats", 0)) + 1
        records[decision_id]["last_repeated"] = event.get("ts")


def load(path: Path) -> dict[str, dict[str, Any]]:
    """The records in a file ledger."""
    records: dict[str, dict[str, Any]] = {}
    for event in read_events(path):
        apply(records, event)
    return records


def load_store(store: FileStore | PostgresStore) -> dict[str, dict[str, Any]]:
    """The records in any store, read without writing anything."""
    records: dict[str, dict[str, Any]] = {}
    events = store.since() if isinstance(store, PostgresStore) else read_events(store.path) if store.path else []
    for event in events:
        apply(records, event)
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
            "approved": 0, "rejected": 0, "pending": 0, "expired": 0, "executed": 0, "failed": 0,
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
            row[verdict or (EXPIRED if status_of(record) == EXPIRED else PENDING)] += 1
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
    not be asked, in which case it still does. Likewise the answers a proposal
    cited are not compared again: a problem the original decision found with
    them stands, and a proposal recorded without one counts as resting on answers
    that agreed (including those decided before answers were checked).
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
            # Answers are not compared again: what the original decision found stands.
            answers_as_recorded=[r for r in record.get("reasons") or [] if answer_kind(r)],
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

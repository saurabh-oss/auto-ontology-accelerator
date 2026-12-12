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

A field may also be *verified*: ``verify.sql`` reads the true value from the
warehouse (``%(field)s`` placeholders take the proposal's own fields), and a
proposal whose figure disagrees goes to a human. The engine calls a ``lookup``
it is given; without one a verified field cannot be checked, so it escalates.

A proposal may rest on *answers* (``evidence.answers``): it cites, by id, answers
the gateway itself passed to the agent (a question to Auto Ontology, or a
certified metric the gateway ran), one per certified metric. The engine checks
that each was given to this agent recently, that it has a row for the
proposal's target, and that its figures agree with the metric's certified SQL
from semantic-packs/ run against the warehouse (``certify``). A model that
paraphrased a definition, a time window or a grain gives other numbers, and
the proposal goes to a human. Two more parts of a declaration concern what
happens after a decision: ``escalation`` (when an escalation expires, how many
approvers it needs, whom to notify) and ``execute`` (a connector through which
the gateway, not the agent, carries out the action).

Thresholds live in ``policies/*.yaml`` so they are reviewed and versioned like
code. Each decision carries the SHA-256 of the policy files that produced it.
"""

from __future__ import annotations

import calendar
import hashlib
import hmac
import json
import os
import re
import threading
import time
import unicodedata
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable

import sqlglot
import yaml
from sqlglot import exp
from sqlglot.errors import SqlglotError

import warehouse as dw

AUTO_EXECUTE = "AUTO_EXECUTE"
ESCALATE = "ESCALATE"
DENY = "DENY"
VERDICTS = (AUTO_EXECUTE, ESCALATE, DENY)
MODES = ("enforce", "shadow")
EVIDENCE_FIELD = "evidence_sql"
# Answers the gateway gave the agent, cited as {certified metric name: answer id}.
ANSWERS_FIELD = "evidence_answers"
RESERVED_FIELDS = (EVIDENCE_FIELD, ANSWERS_FIELD)
MAX_CITED_ANSWERS = 10
FIELD_TYPES = ("string", "number", "boolean")
CONNECTORS = ("webhook",)
# A connector's address and secret come from the gateway's environment, and only
# from variables named for that purpose, so a policy file cannot read others.
_ENV_REF = re.compile(r"\$\{([A-Za-z0-9_]+)\}")
ENV_PREFIX = "AOA_ACTION_"
SHADOW_REASON = "Shadow mode: this would have been auto-executed. A human decides while the workflow earns autonomy."
TS_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
# The SQL dialect evidence is written in: AOA_SQL_DIALECT, or that of the warehouse (AOA_DW_KIND).
SQL_DIALECT = dw.sql_dialect()
# Evidence longer than this is not parsed; it goes to a human instead.
MAX_EVIDENCE_CHARS = 100_000
# ``verify.sql`` names the proposal fields it reads as %(field)s.
_PLACEHOLDER = re.compile(r"%\((\w+)\)s")


class _Agrees:
    """What a lookup returns when it has no record to compare with and takes the proposal's figure."""

    def __repr__(self) -> str:
        return "AGREES"


AGREES = _Agrees()
# lookup(field, sql, args) -> the warehouse's value, None when it has none, or AGREES.
Lookup = Callable[[str, str, dict[str, Any]], Any]

# A declared string longer than this is refused, unless its field sets its own ``max_length``.
MAX_STRING_CHARS = 4_000
# Line breaks and tabs are text; every other control or format character (zero-width
# spaces, direction marks) is refused, because it makes two targets look alike to a
# person while differing to a program.
_TEXT_WHITESPACE = {"\t", "\n", "\r"}
# Statements that change something. Evidence is what a number was read with, so none may appear.
_WRITES = (exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Create, exp.Drop, exp.Alter,
           exp.Command, exp.Into, exp.TruncateTable, exp.Copy, exp.Grant)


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
    # For an escalation: how many different approvers must approve, and when it lapses.
    approvals_required: int = 1
    expires: str | None = None
    # Who carries the action out once it may run: the agent, or the gateway through a connector.
    executed_by: str = "agent"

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
            "approvals_required": self.approvals_required,
            "expires": self.expires,
            "executed_by": self.executed_by,
        }


def _number(value: Any) -> float | None:
    # bool is an int subclass; a True/False amount is malformed, not 1/0.
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        number = float(value)
    except OverflowError:   # an integer too large for a float, such as 10**400
        return None
    return number if number == number and abs(number) != float("inf") else None


def _invisible(text: str) -> bool:
    """True when ``text`` holds a control or format character other than a line break or tab."""
    return any(unicodedata.category(c) in ("Cc", "Cf") and c not in _TEXT_WHITESPACE for c in text)


def _split_table(name: str) -> tuple[str, str]:
    """("schema", "table") from "schema.table" (schema "" when not given), lower-cased."""
    parts = str(name).strip().lower().split(".")
    return (parts[-2] if len(parts) > 1 else "", parts[-1])


def _conjuncts(node: exp.Expression | None) -> list[exp.Expression]:
    """The predicates joined by top-level AND. ``a AND (b AND c)`` gives three; ``a OR b`` gives one."""
    if node is None:
        return []
    if isinstance(node, exp.Where):
        return _conjuncts(node.this)
    if isinstance(node, exp.Paren):
        return _conjuncts(node.this)
    if isinstance(node, exp.And):
        return _conjuncts(node.left) + _conjuncts(node.right)
    return [node]


def _canonical(predicate: exp.Expression, aliases: set[str] | None) -> str | None:
    """A predicate as comparable text: column qualifiers removed, identifiers folded as
    the warehouse folds them (Postgres: unquoted ones to lower case; Databricks: all of
    them, quoted or not), literals left exactly as written, comments dropped.

    ``aliases`` are the names the guarded table goes by in this query; a column
    qualified by anything else belongs to another table, and None is returned.
    ``aliases=None`` accepts any qualifier (used for the pack's own predicates).
    """
    node = predicate.copy()
    for column in list(node.find_all(exp.Column)):
        qualifier = column.table.lower()
        if qualifier and aliases is not None and qualifier not in aliases:
            return None
        for part in ("table", "db", "catalog"):
            column.set(part, None)
    for ident in node.find_all(exp.Identifier):
        text = str(ident.this)
        if not ident.quoted or SQL_DIALECT == "databricks":
            ident.set("this", text.lower())
            ident.set("quoted", False)
        elif text == text.lower():
            ident.set("quoted", False)
    while isinstance(node, exp.Paren):
        node = node.this
    return node.sql(dialect=SQL_DIALECT, comments=False)


def _filtered_aggregates(select: exp.Select, aliases: set[str], needed: list[str]) -> bool:
    """Whether a query applies ``needed`` predicates to every figure it outputs from a table,
    in each aggregate's ``FILTER (WHERE ...)`` instead of its ``WHERE``.

    ``SUM(rev) FILTER (WHERE stage = 'WON')`` sums only won rows, just as the same
    condition in ``WHERE`` would. It counts only if every aggregate in the query's
    output (select list, ``HAVING``, ``QUALIFY``, ``ORDER BY``) carries all of
    ``needed`` as ``AND`` conditions of its filter, there is at least one, and
    every other column there is a ``GROUP BY`` key. An unfiltered aggregate, a
    bare column, ``*`` or a subquery there means it is not accepted. A group whose
    rows all fail the filter still appears, with empty totals.
    """
    group = select.args.get("group")
    keys: set[str | None] = set()
    for expression in (group.expressions if group else []):
        if isinstance(expression, exp.Literal) and expression.is_int:
            position = int(expression.this)
            if not 1 <= position <= len(select.expressions):
                return False
            expression = select.expressions[position - 1].unalias()
        keys.add(_canonical(expression, aliases))
    keys.discard(None)
    # HAVING, QUALIFY and ORDER BY may name an output by its alias: that output is checked where it is defined.
    outputs = {e.alias.lower() for e in select.expressions if isinstance(e, exp.Alias) and e.alias}
    wanted = set(needed)
    seen = [False]

    def only_filtered(node: exp.Expression, by_alias: bool) -> bool:
        if isinstance(node, (exp.Select, exp.Subquery)):
            return False                      # a subquery in the output: not accepted in place of WHERE
        if isinstance(node, exp.Filter) and isinstance(node.this, exp.AggFunc):
            seen[0] = True
            return wanted <= {_canonical(p, aliases) for p in _conjuncts(node.expression)}
        if isinstance(node, (exp.AggFunc, exp.Star)):
            return False                      # an unfiltered aggregate, or every column
        if isinstance(node, exp.Column):
            if isinstance(node.this, exp.Star):
                return False
            if by_alias and not node.table and node.name.lower() in outputs:
                return True
            return _canonical(node, aliases) in keys
        return all(only_filtered(child, by_alias) for child in node.iter_expressions())

    listed = all(only_filtered(e, False) for e in select.expressions)
    rest = all(only_filtered(select.args[k], True) for k in ("having", "qualify", "order") if select.args.get(k) is not None)
    return listed and rest and seen[0]


class EvidenceGuards:
    """Checks on the evidence SQL an agent attaches to a proposal.

    Two checks, both on parsed SQL rather than on text:

      reads    every statement is a read-only query, and together they read each
               table the action declares under ``evidence.reads``
      guards   the certified filters in semantic-packs/*.yaml (``guards:``): every
               query that reads a guarded table applies each required predicate as
               a top-level AND condition of its own WHERE clause (or of the ON
               clause of the join that brings the table in)

    Strict on purpose. A filter in a comment, a literal in another case, a filter
    weakened by OR, or an equivalent but differently written filter all fail, and
    the proposal goes to a human. What this cannot prove is that the query
    computes the metric: it checks what the SQL reads and filters, not its result.
    """

    def __init__(self, packs_dir: str | None) -> None:
        self._dir = Path(packs_dir) if packs_dir else None
        self._stamp: tuple[tuple[str, float], ...] = ()
        self._guards: list[dict[str, Any]] = []
        self._metrics: dict[str, dict[str, Any]] = {}

    def metric(self, name: str) -> dict[str, Any] | None:
        """A certified metric by name: {"sql": ..., "pack": file name}, or None."""
        self._load()
        return self._metrics.get(name)

    def _load(self) -> None:
        files = sorted(self._dir.glob("*.yaml")) if self._dir and self._dir.is_dir() else []
        stamp = tuple((f.name, f.stat().st_mtime) for f in files)
        if stamp == self._stamp:
            return
        guards = []
        metrics: dict[str, dict[str, Any]] = {}
        for f in files:
            doc = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
            for m in doc.get("metrics") or []:
                if isinstance(m, dict) and m.get("name") and isinstance(m.get("sql"), str):
                    metrics.setdefault(str(m["name"]), {"sql": m["sql"], "pack": f.name})
            for g in doc.get("guards") or []:
                if isinstance(g, dict) and g.get("table") and g.get("require"):
                    required = []
                    for text in g["require"]:
                        try:
                            required.append((str(text), _canonical(sqlglot.parse_one(str(text), read=SQL_DIALECT), None)))
                        except SqlglotError:
                            required.append((str(text), None))   # an unreadable rule can never be met
                    guards.append({**g, "pack": f.name, "required": required, "where": _split_table(g["table"])})
        self._guards, self._metrics, self._stamp = guards, metrics, stamp

    def violations(self, sql: str, reads: Iterable[str] = ()) -> list[str]:
        """The reasons evidence fails, as sentences. Empty when it passes."""
        return [message for _, message in self.check(sql, reads)]

    def check(self, sql: Any, reads: Iterable[str] = ()) -> list[tuple[str, str]]:
        """(kind, reason) for each failure; kind is "evidence reads" or "evidence certified"."""
        self._load()
        unreadable = "evidence reads"
        if not isinstance(sql, str) or not sql.strip():
            return [(unreadable, "Evidence SQL must be the text of the queries behind the proposal.")]
        if len(sql) > MAX_EVIDENCE_CHARS:
            return [(unreadable, f"Evidence SQL is longer than {MAX_EVIDENCE_CHARS:,} characters and was not checked.")]
        try:
            statements = [s for s in sqlglot.parse(sql, read=SQL_DIALECT) if s is not None]
        except (SqlglotError, RecursionError, ValueError) as exc:
            first = str(exc).strip().splitlines()[0][:160] if str(exc).strip() else type(exc).__name__
            return [(unreadable, f"Evidence SQL could not be parsed ({first}), so it cannot be checked "
                                 "against the certified definitions.")]
        if not statements:
            return [(unreadable, "Evidence SQL holds no query.")]

        found: list[tuple[str, str]] = []
        tables: list[exp.Table] = []
        for number, statement in enumerate(statements, 1):
            write = next((n for n in statement.walk() if isinstance(n, _WRITES)), None)
            if not isinstance(statement, exp.Query) or write is not None:
                kind = type(write or statement).__name__.upper()
                found.append((unreadable, f"Evidence SQL must be read-only queries; statement {number} contains {kind}."))
                continue
            tables += self._real_tables(statement)
            found += self._guard_failures(statement)

        for wanted in reads:
            schema, name = _split_table(wanted)
            if not any(self._is(t, schema, name) for t in tables):
                found.append((unreadable, f"Evidence SQL does not read {wanted}, which this decision rests on."))
        return list(dict.fromkeys(found))

    @staticmethod
    def _is(table: exp.Table, schema: str, name: str) -> bool:
        return table.name.lower() == name and (not schema or not table.db or table.db.lower() == schema)

    @staticmethod
    def _real_tables(statement: exp.Expression) -> list[exp.Table]:
        """Tables the statement reads, leaving out references to its own CTEs."""
        ctes = {c.alias_or_name.lower() for c in statement.find_all(exp.CTE)}
        return [t for t in statement.find_all(exp.Table)
                if t.name and not (not t.db and t.name.lower() in ctes)]

    def _guard_failures(self, statement: exp.Expression) -> list[tuple[str, str]]:
        found: list[tuple[str, str]] = []
        real = self._real_tables(statement)
        for g in self._guards:
            schema, name = g["where"]
            guarded = [t for t in real if self._is(t, schema, name)]
            if not guarded:
                continue
            missing: list[str] = []
            checked: set[int] = set()
            for select in statement.find_all(exp.Select):
                where = _conjuncts(select.args.get("where"))
                sources = []
                origin = select.args.get("from_") or select.args.get("from")
                if origin is not None:
                    sources.append((origin.this, []))
                for join in select.args.get("joins") or []:
                    sources.append((join.this, _conjuncts(join.args.get("on"))))
                for source, on in sources:
                    if not any(source is t for t in guarded):
                        continue
                    checked.add(id(source))
                    aliases = {source.alias_or_name.lower(), source.name.lower()}
                    have = {_canonical(p, aliases) for p in where + on} - {None}
                    lacking = [(text, canon) for text, canon in g["required"] if canon is None or canon not in have]
                    if lacking and all(canon is not None for _, canon in lacking) \
                            and _filtered_aggregates(select, aliases, [canon for _, canon in lacking]):
                        lacking = []          # applied in each aggregate's FILTER (WHERE ...) instead
                    missing += [text for text, _ in lacking]
            if any(id(t) not in checked for t in guarded):
                missing += [text for text, _ in g["required"]]
            if missing:
                unique = list(dict.fromkeys(missing))
                found.append(("evidence certified",
                              f"Evidence SQL reads {g['table']} without the certified filter(s) "
                              f"{', '.join(unique)} ({g.get('rule', g['pack'])})."))
        return found


# --------------------------------------------------------------------------- #
# Answers compared with certified results
# --------------------------------------------------------------------------- #
# Two figures closer than this agree whatever the tolerance: certified SQL rounds to cents.
ABSOLUTE_SLACK = 0.005


def _numeric(value: Any) -> float | None:
    """A cell as a number, when it is one (numbers may arrive as text in JSON)."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, str):
        try:
            return _number(float(value.strip()))
        except ValueError:
            return None
    try:
        return _number(float(value))
    except (TypeError, ValueError):
        return None


def _cell(value: Any) -> Any:
    """A cell as rows are matched on: numbers by value, text as a target is compared."""
    number = None if isinstance(value, str) else _numeric(value)
    if number is not None:
        return f"{number:.6g}"
    return None if value is None else _key(str(value))


def _lower(row: Any) -> dict[str, Any]:
    return {str(k).lower(): v for k, v in row.items()} if isinstance(row, dict) else {}


def compare_rows(answer: list[dict[str, Any]], certified: list[dict[str, Any]], keys: list[str],
                 tolerance_pct: float) -> list[str]:
    """How an answer's rows differ from the certified result, as short phrases; empty when they agree.

    Rows are matched on ``keys``. Every number in a column both sides have must
    agree within ``tolerance_pct`` of the certified value; a row on one side only
    is a difference too, so an answer that leaves something out disagrees. A
    column only the certified result has is not compared, but an answer must
    share at least one of its figures: one with none of them cannot agree.
    """
    def index(rows: list[dict[str, Any]]) -> dict[tuple[Any, ...], dict[str, Any]]:
        return {tuple(_cell(r.get(k)) for k in keys): r for r in map(_lower, rows)}

    mine, theirs = index(answer), index(certified)
    out: list[str] = []
    figures = {c for r in theirs.values() for c, v in r.items() if c not in keys and _numeric(v) is not None}
    shown = {c for r in mine.values() for c in r}
    if figures and not figures & shown:
        out.append(f"it has none of the certified figures ({', '.join(sorted(figures))})")
    for key, truth in theirs.items():
        label = " / ".join(str(truth.get(k)) for k in keys)
        given = mine.get(key)
        if given is None:
            out.append(f"it leaves out {label}")
            continue
        for column, value in truth.items():
            expected = _numeric(value)
            if column in keys or column not in given or expected is None:
                continue
            got = _numeric(given[column])
            if got is None or abs(got - expected) > max(abs(expected) * tolerance_pct / 100, ABSOLUTE_SLACK) + 1e-9:
                out.append(f"{column} for {label} is {given[column]}, certified {value}")
    for key, row in mine.items():
        if key not in theirs:
            out.append(f"it lists {' / '.join(str(row.get(k)) for k in keys)}, which the certified metric does not")
    return out


def _answers_problems(name: str, answers: Any, fields: dict[str, Any]) -> list[str]:
    where = f"{name}: evidence.answers"
    metrics = answers.get("metrics") if isinstance(answers, dict) else None
    if not isinstance(metrics, dict) or not metrics:
        return [f"{where} needs 'metrics': for each certified metric a proposal may rest on, "
                "the answer column that names the proposal's target and the field holding it."]
    out: list[str] = []
    for metric, link in metrics.items():
        if not isinstance(link, dict) or not link:
            out.append(f"{where}: '{metric}' must map answer columns to proposal fields, e.g. {{cmpgn_id: source_campaign}}.")
            continue
        for column, fname in link.items():
            if not isinstance(fields.get(fname), dict) or fields[fname].get("optional"):
                out.append(f"{where}: '{metric}' column '{column}' refers to '{fname}', which is not a declared required field.")
    for key in ("within_hours", "tolerance_pct"):
        if key in answers and (_number(answers[key]) is None or answers[key] < 0 or (key == "within_hours" and answers[key] == 0)):
            out.append(f"{where}: '{key}' must be a positive number.")
    return out


def _env_problems(where: str, value: Any, required: bool) -> list[str]:
    if value is None and not required:
        return []
    if not isinstance(value, str) or not value.strip():
        return [f"{where} must be text."]
    bad = [n for n in _ENV_REF.findall(value) if not n.startswith(ENV_PREFIX)]
    return [f"{where} may only name variables starting with {ENV_PREFIX} (not {', '.join(bad)})."] if bad else []


def _connector_problems(where: str, spec: Any) -> list[str]:
    if not isinstance(spec, dict) or spec.get("connector") not in CONNECTORS:
        return [f"{where} needs 'connector': one of {', '.join(CONNECTORS)}."]
    out = _env_problems(f"{where} 'url'", spec.get("url"), True) + _env_problems(f"{where} 'secret'", spec.get("secret"), False)
    url = str(spec.get("url") or "")
    if not _ENV_REF.fullmatch(url.strip()) and not url.startswith(("https://", "http://")):
        out.append(f"{where} 'url' must be an http(s) address or a ${{{ENV_PREFIX}...}} variable holding one.")
    if "dry_run" in spec and not isinstance(spec["dry_run"], bool):
        out.append(f"{where} 'dry_run' must be true or false.")
    return out


def _escalation_problems(name: str, spec: Any, fields: dict[str, Any]) -> list[str]:
    where = f"{name}: escalation"
    if not isinstance(spec, dict):
        return [f"{where} must be a mapping."]
    out: list[str] = []
    hours = spec.get("expires_after_hours")
    if hours is not None and (_number(hours) is None or hours <= 0):
        out.append(f"{where}: 'expires_after_hours' must be a positive number.")
    for i, rule in enumerate(spec.get("approvals") or []):
        required = rule.get("required") if isinstance(rule, dict) else None
        declared = fields.get(rule.get("field")) if isinstance(rule, dict) else None
        if not isinstance(declared, dict) or declared.get("type") != "number" or declared.get("optional"):
            out.append(f"{where}: approvals[{i}] needs 'field', a declared required number field.")
        elif _number(rule.get("above")) is None:
            out.append(f"{where}: approvals[{i}] needs a numeric 'above'.")
        if isinstance(required, bool) or not isinstance(required, int) or not 2 <= required <= 5:
            out.append(f"{where}: approvals[{i}] 'required' must be a whole number from 2 to 5.")
    if "notify" in spec:
        out += _connector_problems(f"{where}: notify", spec["notify"])
    return out


def resolve_env(text: str) -> str:
    """``${AOA_ACTION_...}`` references in a connector setting, from the environment ("" when unset)."""
    return _ENV_REF.sub(lambda m: os.environ.get(m.group(1), "") if m.group(1).startswith(ENV_PREFIX) else "", text)


def approvals_needed(spec: dict[str, Any], params: dict[str, Any]) -> tuple[int, list[str]]:
    """How many different approvers an escalation needs, and which approval rules applied."""
    needed, applied = 1, []
    for i, rule in enumerate((spec.get("escalation") or {}).get("approvals") or []):
        value = _number(params.get(rule["field"]))
        if value is not None and value > float(rule["above"]):
            needed = max(needed, int(rule["required"]))
            applied.append(f"approvals[{i}]")
    return needed, applied


# --------------------------------------------------------------------------- #
# Declared actions
# --------------------------------------------------------------------------- #
def _field_rule(name: str, spec: dict[str, Any]) -> str:
    """The sentence a proposal is denied with when a field has the wrong shape."""
    kind = spec.get("type")
    if kind == "string":
        limit = spec.get("max_length", MAX_STRING_CHARS)
        return f"{name} must be a non-empty string of at most {limit} characters, with no invisible characters."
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
        return (isinstance(value, str) and bool(value.strip())
                and len(value) <= spec.get("max_length", MAX_STRING_CHARS) and not _invisible(value))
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


def _verify_problems(action: str, fname: str, fspec: dict[str, Any], fields: dict[str, Any]) -> list[str]:
    where = f"{action}: field '{fname}' verify"
    verify = fspec["verify"]
    if fspec.get("type") not in ("number", "string"):
        return [f"{where}: only a number or a string can be verified."]
    if not isinstance(verify, dict) or not isinstance(verify.get("sql"), str) or not verify["sql"].strip():
        return [f"{where} needs 'sql' that reads the true value."]
    out: list[str] = []
    names = _PLACEHOLDER.findall(verify["sql"])
    if not names:
        out.append(f"{where}: 'sql' must name the proposal fields it reads, as %(field)s.")
    for n in names:
        if not isinstance(fields.get(n), dict) or fields[n].get("optional") or n == fname:
            out.append(f"{where}: %({n})s is not another declared required field.")
    try:
        statements = [s for s in sqlglot.parse(_PLACEHOLDER.sub("NULL", verify["sql"]), read=SQL_DIALECT) if s]
    except SqlglotError:
        statements = []
    if len(statements) != 1 or not isinstance(statements[0], exp.Query) or statements[0].find(*_WRITES):
        out.append(f"{where}: 'sql' must be one read-only query.")
    tolerance = verify.get("tolerance_pct", 0)
    if _number(tolerance) is None or tolerance < 0:
        out.append(f"{where}: 'tolerance_pct' must be a number of at least 0.")
    return out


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
        elif fspec["type"] == "string" and "max_length" in fspec:
            limit = fspec["max_length"]
            if isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0:
                out.append(f"{name}: field '{fname}' needs a positive whole 'max_length'.")
        if isinstance(fspec, dict) and "verify" in fspec:
            out.extend(_verify_problems(name, str(fname), fspec, fields))
    for reserved in RESERVED_FIELDS:
        if reserved in fields:
            out.append(f"{name}: '{reserved}' is not a field; it is the evidence every proposal may carry.")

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

    evidence = spec.get("evidence", {})
    if not isinstance(evidence, dict):
        out.append(f"{name}: 'evidence' must be a mapping.")
    else:
        if evidence.get("certified", True):
            reads = evidence.get("reads")
            if not isinstance(reads, list) or not reads or not all(isinstance(r, str) and r.strip() for r in reads):
                out.append(f"{name}: 'evidence.reads' must list the tables (schema.table) the evidence has to read.")
        if "answers" in evidence:
            out.extend(_answers_problems(name, evidence["answers"], fields))
    if "escalation" in spec:
        out.extend(_escalation_problems(name, spec["escalation"], fields))
    if "execute" in spec:
        out.extend(_connector_problems(f"{name}: execute", spec["execute"]))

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
OPEN, CLOSED, FAILED = "open", "closed", "failed"


def _key(value: Any) -> Any:
    """A value as a target is compared: one spelling for what a person would read as the same."""
    if not isinstance(value, str):
        return value
    text = unicodedata.normalize("NFKC", value)
    return "".join(c for c in text if unicodedata.category(c) not in ("Cc", "Cf")).strip().casefold()


def fingerprint(secret: bytes, value: Any) -> str:
    """A keyed digest of a target value, compared in place of a value the ledger stores redacted."""
    return hmac.new(secret, json.dumps(_key(value), default=str).encode(), hashlib.sha256).hexdigest()


def _same_target(fields: list[str], params: dict[str, Any], keys: dict[str, str],
                 record: dict[str, Any]) -> bool:
    """Whether ``record`` names the same target. A field both sides fingerprinted is compared
    by fingerprint, because the value in the ledger may be redacted; any other by its value."""
    theirs = record.get("keys") or {}
    for f in fields:
        if f in keys and f in theirs:
            if not hmac.compare_digest(str(keys[f]), str(theirs[f])):
                return False
        elif _key(params.get(f)) != _key((record.get("params") or {}).get(f)):
            return False
    return True


def _standing(record: dict[str, Any], at: float) -> tuple[str, float, str] | None:
    """How an earlier decision stood at time ``at``: (open or closed, since when, in words).

    Open means a human has not ruled yet, or has approved and the agent has not
    carried it out. Closed means it ran or was rejected. Failed means the agent
    reported that it did not happen: a retry is allowed, but a human decides it,
    because only the agent says it failed. None means it does not count: it was
    denied. Rulings and
    outcomes later than ``at`` are ignored, so a replay sees what was known then.
    """
    if record.get("decision") == DENY:
        return None
    outcome = record.get("outcome") or {}
    if outcome and epoch(outcome["ts"]) <= at:
        if outcome.get("status") == "failed":
            return FAILED, epoch(outcome["ts"]), f"was reported failed at {outcome['ts']}"
        return CLOSED, epoch(outcome["ts"]), f"was carried out at {outcome['ts']}"
    if record.get("decision") == AUTO_EXECUTE:
        return CLOSED, epoch(record["ts"]), f"was authorised at {record['ts']}"
    resolution = record.get("resolution") or {}
    if resolution and epoch(resolution["ts"]) <= at:
        if resolution.get("verdict") == "rejected":
            return CLOSED, epoch(resolution["ts"]), f"was rejected by {resolution.get('by')} at {resolution['ts']}"
        return OPEN, epoch(resolution["ts"]), f"was approved by {resolution.get('by')} at {resolution['ts']} and is waiting to be carried out"
    if record.get("expires") and epoch(record["expires"]) <= at:
        # Nobody ruled in time: it lapsed, and the same proposal is decided afresh.
        return None
    return OPEN, epoch(record["ts"]), f"has been waiting for a human since {record['ts']}"


def find_repeat(
    rule: dict[str, Any], identity: str, action: str, params: dict[str, Any],
    earlier: Iterable[dict[str, Any]], at: float, keys: dict[str, str] | None = None,
) -> tuple[dict[str, Any], str, str] | None:
    """The earlier decision this proposal repeats: (record, open or closed, in words), or None.

    An earlier decision counts for as long as it is open, and for
    ``within_hours`` after it was carried out or rejected. ``keys`` are this
    proposal's field fingerprints (see :func:`fingerprint`).
    """
    same = [str(f) for f in rule["same"]]
    window = float(rule["within_hours"]) * 3600
    found: tuple[dict[str, Any], str, str, float] | None = None
    for record in earlier:
        if record.get("action") != action or str(record.get("proposed_by", "")).lower() != identity.lower():
            continue
        if epoch(record["ts"]) > at or not _same_target(same, params, keys or {}, record):
            continue
        standing = _standing(record, at)
        if standing is None:
            continue
        state, since, words = standing
        if state in (CLOSED, FAILED) and at - since > window:
            continue
        # The one whose standing changed most recently says the most about where things are.
        if found is None or since > found[3]:
            found = (record, state, words, since)
    return found[:3] if found else None


def used_today(
    identity: str, action: str, field: str | None, earlier: Iterable[dict[str, Any]], at: float,
) -> tuple[float, int]:
    """What ``identity`` has already been allowed to do alone with ``action`` on the UTC day of ``at``:
    (sum of ``field``, count), from the record.

    Counted from the decisions policy would have auto-executed, shadow mode
    included, so that ``would_have`` stays faithful to what enforcing the same
    policy would have done. Read from the ledger rather than kept in memory, so
    it survives a restart and every gateway sharing the ledger sees the same total.
    """
    day = time.strftime("%Y-%m-%d", time.gmtime(at))
    total, count = 0.0, 0
    for record in earlier:
        if record.get("action") != action or str(record.get("proposed_by", "")).lower() != identity.lower():
            continue
        if (record.get("would_have") or record.get("decision")) != AUTO_EXECUTE:
            continue
        when = epoch(record["ts"])
        if when > at or time.strftime("%Y-%m-%d", time.gmtime(when)) != day:
            continue
        count += 1
        if field:
            try:
                total += float((record.get("params") or {}).get(field) or 0.0)
            except (TypeError, ValueError):
                continue
    return total, count


def _say(bound: dict[str, Any], default: str, **values: Any) -> str:
    template = bound.get("message")
    if not template:
        return default
    try:
        return str(template).format(**values)
    except (KeyError, IndexError, ValueError):
        return default


# certify(metric name, certified sql) -> the metric's rows now, or AGREES (scenarios: no warehouse to ask).
Certify = Callable[[str, str], Any]
ANSWER_REASONS = ("The proposal cites no answer", "Answer ", "The answer for ")


def answer_kind(reason: str) -> str | None:
    """Which answers check a recorded reason came from (replay re-uses them as they were)."""
    if reason.startswith("The answer for ") and "disagrees with the certified metric" in reason:
        return "evidence compared"
    if reason.startswith("Answer ") and " could not be compared " in reason:
        return "evidence compared"
    return "evidence answers" if reason.startswith(ANSWER_REASONS) else None


class PolicyEngine:
    def __init__(self, policy_dir: str, packs_dir: str | None = None, lookup: Lookup | None = None,
                 certify: Certify | None = None) -> None:
        self._dir = Path(policy_dir)
        self._guards = EvidenceGuards(packs_dir)
        self._lookup = lookup
        self._certify = certify
        self._actions: dict[str, dict[str, Any]] = {}
        self._problems: dict[str, list[str]] = {}
        self._version = "none"
        self._stamp: tuple[tuple[str, float], ...] = ()
        self._lock = threading.Lock()

    # -- loading ------------------------------------------------------------
    def _load_if_changed(self) -> None:
        files = sorted(self._dir.glob("*.yaml")) if self._dir.is_dir() else []
        stamp = tuple((f.name, f.stat().st_mtime) for f in files)
        if stamp == self._stamp:
            return
        actions: dict[str, dict[str, Any]] = {}
        problems: dict[str, list[str]] = {}
        defined_in: dict[str, str] = {}
        digest = hashlib.sha256()
        for f in files:
            raw = f.read_bytes()
            digest.update(f.name.encode() + b"\0" + raw)
            doc = yaml.safe_load(raw) or {}
            for name, spec in (doc.get("actions") or {}).items():
                name = str(name)
                found = validate_action(name, spec)
                if name in defined_in:
                    # Neither definition wins: which one applied would depend on file order.
                    found = [f"{name}: defined in both {defined_in[name]} and {f.name}."]
                defined_in.setdefault(name, f.name)
                if found:
                    problems[name] = found + problems.get(name, [])
                actions[name] = spec if isinstance(spec, dict) else {}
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

    def approver_only(self, role: str) -> bool:
        """Whether ``role`` approves at least one action and may propose none."""
        self._load_if_changed()
        specs = [s for s in self._actions.values() if isinstance(s, dict)]
        approves = any(role in [str(r) for r in s.get("approver_roles") or []] for s in specs)
        proposes = any(role in [str(r) for r in s.get("allowed_roles") or []] for s in specs)
        return approves and not proposes

    # -- evaluation ---------------------------------------------------------
    def metric(self, name: str) -> dict[str, Any] | None:
        return self._guards.metric(name)

    def evaluate(
        self, identity: str, role: str, action: str, params: dict[str, Any], now: float | None = None,
        earlier: Iterable[dict[str, Any]] = (), keys: dict[str, str] | None = None,
        answers: dict[str, dict[str, Any]] | None = None, answers_as_recorded: list[str] | None = None,
    ) -> Decision:
        """Decide one proposal.

        ``now`` (epoch seconds) lets a replay use the original time. ``earlier``
        is what this identity has proposed before, as ledger records; without it
        a repeat cannot be recognised and nothing counts towards a daily limit.
        ``keys`` are fingerprints of this proposal's fields, compared with those
        the earlier records carry. ``answers`` are the answers the gateway gave
        this identity, by id. A replay passes ``answers_as_recorded`` instead: the
        reasons the original decision gave from its answers, which stand as they were.
        """
        earlier = list(earlier)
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
            unknown = sorted(str(f) for f in params if f not in fields and f not in RESERVED_FIELDS)
            if unknown:
                shown = ", ".join(u[:40] for u in unknown[:5]) + (f" and {len(unknown) - 5} more" if len(unknown) > 5 else "")
                return deny(f"Undeclared field(s): {shown}. A proposal carries only the fields its action declares.")
            missing = [f for f, s in fields.items() if not s.get("optional") and params.get(f) in (None, "")]
            if missing:
                return deny(f"Missing required field(s): {', '.join(missing)}.")
            for fname, fspec in fields.items():
                if params.get(fname) is not None and not _field_ok(fspec, params[fname]):
                    return deny(_field_rule(fname, fspec))
            cited = params.get(ANSWERS_FIELD)
            if cited is not None and not (
                isinstance(cited, dict) and len(cited) <= MAX_CITED_ANSWERS
                and all(isinstance(k, str) and 0 < len(k) <= 200 and isinstance(v, str) and 0 < len(v) <= 64
                        for k, v in cited.items())
            ):
                return deny(f"{ANSWERS_FIELD} must map certified metric names to the answer ids the gateway "
                            f"gave (at most {MAX_CITED_ANSWERS}).")
            for rule in spec.get("deny_if") or []:
                if rule.get("differ"):
                    a, b = rule["differ"]
                    if _key(params.get(a)) == _key(params.get(b)):
                        return deny(_say(rule, f"{a} and {b} must differ."))
                else:
                    a, b = rule["not_above"]
                    if float(params[a]) > float(params[b]):
                        return deny(_say(rule, f"{a} must not exceed {b}."))

            rule = spec.get("duplicate")
            at = time.time() if now is None else now
            repeat = find_repeat(rule, identity, action, params, earlier, at, keys) if rule else None
            retry = ""
            if repeat:
                record, state, words = repeat
                subject = ", ".join(f"{f} {params[f]}" for f in rule["same"])
                first = str(record["decision_id"])
                if state == FAILED:
                    retry = (f"Retry: decision {first[:8]} for the same {subject} {words}. "
                             "Only the agent says it failed, so a human decides whether to try again.")
                    repeat = None
            if repeat:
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
            if retry:
                reasons.append(retry)
                tripped.append("retry")
            for fname, reason in self._verify(spec, params):
                reasons.append(reason)
                tripped.append(f"verify {fname}")

            evidence = spec.get("evidence") or {}
            if answers_as_recorded is not None:
                found, answered_sql = [(answer_kind(r) or "evidence answers", r) for r in answers_as_recorded], []
            else:
                found, answered_sql = self._answers(evidence.get("answers"), identity, params, at, answers or {})
            for kind, reason in found:
                reasons.append(reason)
                tripped.append(kind)
            # The evidence is what the agent attached plus the SQL of the answers it cites, as the gateway saw them.
            attached = params.get(EVIDENCE_FIELD)
            sql = attached
            if answered_sql:
                # Usually the agent attaches the very SQL its answer came from: check each query once.
                parts = ([attached] if isinstance(attached, str) and attached.strip() else []) + answered_sql
                sql = "\n;\n".join(dict.fromkeys(part.strip().rstrip(";").strip() for part in parts))
            if evidence.get("required", True) and sql in (None, ""):
                reasons.append("No evidence SQL was attached, so the diagnosis cannot be audited.")
                tripped.append("evidence required")
            elif evidence.get("certified", True):
                for kind, reason in self._guards.check(sql, evidence.get("reads") or []):
                    reasons.append(reason)
                    tripped.append(kind)

            total = spec.get("daily_total")
            used = used_today(identity, action, total["field"] if total else None, earlier, at)
            amount = 0.0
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

            executor = "gateway" if spec.get("execute") else "agent"
            if reasons or mode == "shadow":
                needed, applied = approvals_needed(spec, params)
                hours = (spec.get("escalation") or {}).get("expires_after_hours")
                return Decision(
                    ESCALATE, action, reasons or [SHADOW_REASON], self._version,
                    escalate_to=spec.get("escalate_to"), mode=mode, tripped=tripped + applied,
                    would_have=ESCALATE if reasons else AUTO_EXECUTE, approvals_required=needed,
                    expires=stamp(at + float(hours) * 3600) if hours else None, executed_by=executor,
                )
            return Decision(AUTO_EXECUTE, action, ["Within every autonomous bound."], self._version, mode=mode,
                            executed_by=executor)

    def _answers(self, rule: Any, identity: str, params: dict[str, Any], at: float,
                 seen: dict[str, dict[str, Any]]) -> tuple[list[tuple[str, str]], list[str]]:
        """Problems with the answers a proposal rests on, as (kind, reason), and their SQL."""
        if not rule:
            return [], []
        metrics: dict[str, dict[str, str]] = rule["metrics"]
        hours = float(rule.get("within_hours", 24))
        tolerance = float(rule.get("tolerance_pct", 1))
        cited = {m: str(a) for m, a in (params.get(ANSWERS_FIELD) or {}).items() if m in metrics}
        if not cited:
            named = " or ".join(metrics)
            return [("evidence answers", f"The proposal cites no answer to a certified metric ({named}), "
                                         "so the figures it rests on cannot be checked.")], []
        found: list[tuple[str, str]] = []
        sql: list[str] = []
        for metric, answer_id in cited.items():
            short = answer_id[:8]
            answer = seen.get(answer_id)
            if answer is None or str(answer.get("identity", "")).lower() != identity.lower():
                found.append(("evidence answers", f"Answer {short} cited for {metric} was not given to this agent by the gateway."))
                continue
            age = at - epoch(answer["ts"])
            if age < 0 or age > hours * 3600:
                found.append(("evidence answers", f"Answer {short} for {metric} is from {answer['ts']}; "
                                                  f"an answer a proposal rests on must be under {hours:g} hours old."))
                continue
            if answer.get("truncated"):
                found.append(("evidence answers", f"Answer {short} for {metric} was too large to keep, so it cannot be checked."))
                continue
            if answer.get("sql"):
                sql.append(str(answer["sql"]))
            rows = [_lower(r) for r in answer.get("rows") or []]
            link = metrics[metric]
            target = {str(c).lower(): params.get(f) for c, f in link.items()}
            if not any(all(_cell(r.get(c)) == _cell(v) for c, v in target.items()) for r in rows):
                where = ", ".join(f"{c} {v}" for c, v in target.items())
                found.append(("evidence answers", f"The answer for {metric} (answer {short}) has no row for {where}, "
                                                  "so the proposal does not rest on it."))
                continue
            problem = self._compare(metric, short, rows, list(target), tolerance)
            if problem:
                found.append(("evidence compared", problem))
        return found, sql

    def _compare(self, metric: str, short: str, rows: list[dict[str, Any]], keys: list[str], tolerance: float) -> str | None:
        definition = self._guards.metric(metric)
        if definition is None:
            return f"Answer {short} could not be compared with {metric}: no pack in semantic-packs defines it."
        if self._certify is None:
            return f"Answer {short} could not be compared with {metric}: the gateway has no warehouse connection."
        try:
            truth = self._certify(metric, str(definition["sql"]))
        except Exception as exc:  # noqa: BLE001 - an unreachable warehouse is a reason to ask a human
            return f"Answer {short} could not be compared with {metric} ({type(exc).__name__})."
        if truth is AGREES:
            return None
        differences = compare_rows(rows, list(truth or []), keys, tolerance)
        if not differences:
            return None
        shown = "; ".join(differences[:3]) + (f"; and {len(differences) - 3} more" if len(differences) > 3 else "")
        return f"The answer for {metric} (answer {short}) disagrees with the certified metric: {shown}."

    def _verify(self, spec: dict[str, Any], params: dict[str, Any]) -> list[tuple[str, str]]:
        """Fields whose proposed value the warehouse does not confirm: (field, reason)."""
        out: list[tuple[str, str]] = []
        for fname, fspec in spec["fields"].items():
            verify = fspec.get("verify")
            if not verify or params.get(fname) is None:
                continue
            sql = str(verify["sql"])
            args = {n: params.get(n) for n in _PLACEHOLDER.findall(sql)}
            where = ", ".join(f"{n} {v}" for n, v in args.items())
            if self._lookup is None:
                out.append((fname, f"{fname} could not be checked: the gateway has no warehouse connection."))
                continue
            try:
                truth = self._lookup(fname, sql, args)
            except Exception as exc:  # noqa: BLE001 - an unreachable warehouse is a reason to ask a human
                out.append((fname, f"{fname} could not be checked against the warehouse ({type(exc).__name__})."))
                continue
            if truth is AGREES:
                continue
            proposed = params[fname]
            if truth is None:
                out.append((fname, f"The warehouse has no {fname} for {where}."))
            elif fspec["type"] == "number":
                actual = _number(float(truth)) if isinstance(truth, (int, float)) or hasattr(truth, "__float__") else None
                tolerance = abs(actual or 0.0) * float(verify.get("tolerance_pct", 0)) / 100
                if actual is None or abs(float(proposed) - actual) > tolerance:
                    out.append((fname, f"{fname} is {float(proposed):g}, but the warehouse has {truth} for {where}."))
            elif _key(str(truth)) != _key(proposed):
                out.append((fname, f"{fname} is {proposed}, but the warehouse has {truth} for {where}."))
        return out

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
            if value is None:
                # Not supplied is not the same as false: an unanswered "does this touch
                # restricted data?" cannot be shown to be inside the bound.
                limit = bound.get("equals", bound.get("max", bound.get("min")))
                failed, default = True, f"{subject} was not supplied, so its bound cannot be checked."
            elif "equals" in bound:
                limit = bound["equals"]
                failed = value != limit
                default = f"{subject} must be {str(limit).lower() if isinstance(limit, bool) else limit} to run unattended."
            elif "max" in bound:
                limit = bound["max"]
                failed = float(value) > limit
                default = f"{subject} is {float(value):g}; the autonomous limit is {limit:g}."
            else:
                limit = bound["min"]
                failed = float(value) < limit
                default = f"{subject} is {float(value):g}; the autonomous minimum is {limit:g}."
            if failed:
                # A custom message describes a value outside the bound, not a missing one.
                reasons.append(default if value is None else _say(bound, default, value=value, limit=limit))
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

    A scenario changes the example (``change``, ``remove``, ``role``), may say
    what the warehouse holds for a verified field (``warehouse``; otherwise it
    agrees with the proposal), and may propose more than once: ``before`` lists changes proposed first, each as its
    own proposal; ``repeat`` proposes the scenario itself that many times; and
    ``after_hours`` makes the last proposal that much later.

    An action whose evidence rests on answers declares the answers the gateway
    gave the agent in ``example_answers`` (by id: ``rows``, ``sql`` and optionally
    ``age_hours`` or ``identity``). A scenario may change them (``answers``) and
    say what a metric's certified SQL returns (``certified``; otherwise it
    agrees with the answer). ``expect_approvals`` checks how many approvers an
    escalation needs.

    Returns one dict per check: {action, name, ok, detail}.
    """
    probe = PolicyEngine(policy_dir, packs_dir)
    results: list[dict[str, Any]] = []

    def warehouse(says: dict[str, Any]) -> Lookup:
        # What the warehouse holds in this scenario: by default whatever was proposed.
        return lambda field, sql, args: says.get(field, AGREES)

    def certified(says: dict[str, Any]) -> Certify:
        # What each metric's certified SQL returns in this scenario: by default what the answer said.
        return lambda metric, sql: says.get(metric, AGREES)

    def given(declared: Any, changed: Any, who: str, when: float) -> dict[str, dict[str, Any]]:
        # The answers the agent was given just before proposing at ``when`` (it asks, then proposes).
        out: dict[str, dict[str, Any]] = {}
        for answer_id, answer in {**(declared if isinstance(declared, dict) else {}),
                                  **(changed if isinstance(changed, dict) else {})}.items():
            base = (declared or {}).get(answer_id) if isinstance(declared, dict) else None
            merged = {**(base or {}), **(answer or {})}
            out[str(answer_id)] = {
                "answer_id": str(answer_id), "identity": merged.get("identity", who),
                "ts": stamp(when - float(merged.get("age_hours", 0)) * 3600),
                "sql": merged.get("sql", ""), "rows": merged.get("rows") or [], "truncated": bool(merged.get("truncated")),
            }
        return out

    described = probe.describe()
    for action, problems in described["problems"].items():
        results.extend({"action": action, "name": "policy is well formed", "ok": False, "detail": p} for p in problems)

    for action, spec in described["actions"].items():
        if action in described["problems"]:
            continue
        rule = (spec.get("evidence") or {}).get("answers") or {}
        undefined = [m for m in rule.get("metrics") or {} if packs_dir and probe.metric(m) is None]
        if undefined:
            results.extend({"action": action, "name": "policy is well formed", "ok": False,
                            "detail": f"evidence.answers names '{m}', which no pack in semantic-packs defines."}
                           for m in undefined)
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
            # A fresh record per scenario (daily totals start at zero), and the warehouse it describes.
            engine = PolicyEngine(policy_dir, packs_dir, warehouse(case.get("warehouse") or {}),
                                  certified(case.get("certified") or {}))
            params = {**example, **(case.get("change") or {})}
            for gone in case.get("remove") or []:
                params.pop(gone, None)
            who, as_role = "scenario@example.com", str(case.get("role", role))
            earlier: list[dict[str, Any]] = []
            def propose(proposal: dict[str, Any], when: float) -> Decision:
                answers = given(spec.get("example_answers"), case.get("answers"), who, when)
                made = engine.evaluate(who, as_role, action, proposal, when, earlier, answers=answers)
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
            wanted = case.get("expect_approvals")
            if wanted is not None and decision.approvals_required != wanted:
                ok = False
                fragment = (fragment + " " if fragment else "") + f"(needing {wanted} approvers, not {decision.approvals_required})"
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
        declared += [f"verify {f}" for f, s in spec["fields"].items() if isinstance(s, dict) and s.get("verify")]
        evidence = spec.get("evidence") or {}
        declared += ["evidence required"] * bool(evidence.get("required", True))
        declared += ["evidence reads"] * bool(evidence.get("certified", True))
        declared += ["evidence answers", "evidence compared"] * bool(evidence.get("answers"))
        declared += [f"approvals[{i}]" for i, _ in enumerate((spec.get("escalation") or {}).get("approvals") or [])]
        for bound in declared:
            if bound not in tripped:
                results.append({"action": action, "name": f"coverage: {bound}", "ok": False,
                                "detail": "No scenario trips this bound, so nothing shows it works."})
    return results

"""The decision ledger on PostgreSQL (AOA_LEDGER_STORE=postgres).

Needs a PostgreSQL server it may create databases and roles on; skipped without one:

    AOA_TEST_PG_HOST=127.0.0.1 AOA_TEST_PG_PASSWORD=... pytest -q tests/test_ledger_postgres.py

Each test gets a database of its own, prepared by sql/ledger_schema.sql exactly
as the stack's init job prepares the real one, and a login role that may only
read and append.
"""

from __future__ import annotations

import os
import secrets
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

psycopg = pytest.importorskip("psycopg")

from ledger import DecisionLedger, LedgerError  # noqa: E402
from ledger_store import PostgresStore  # noqa: E402
from policy import AUTO_EXECUTE, ESCALATE, Decision  # noqa: E402
from test_gateway import AGENT, APPROVER, gateway, shift  # noqa: E402,F401  (fixture)

HOST = os.environ.get("AOA_TEST_PG_HOST")
ADMIN = {
    "host": HOST, "port": int(os.environ.get("AOA_TEST_PG_PORT") or 5432),
    "user": os.environ.get("AOA_TEST_PG_USER") or "postgres", "password": os.environ.get("AOA_TEST_PG_PASSWORD"),
}
SCHEMA = (Path(__file__).resolve().parents[1] / "sql" / "ledger_schema.sql").read_text(encoding="utf-8")

pytestmark = pytest.mark.skipif(not HOST, reason="set AOA_TEST_PG_HOST (and _PASSWORD) to run the Postgres ledger tests")


@pytest.fixture()
def ledger_db(monkeypatch):
    """A fresh ledger database and its append-only role; yields the role's connection settings."""
    name = f"aoa_ledger_test_{secrets.token_hex(4)}"
    role, password = f"{name}_gw", secrets.token_hex(12)
    with psycopg.connect(**ADMIN, dbname="postgres", autocommit=True) as admin:
        admin.execute(f'CREATE ROLE "{role}" LOGIN PASSWORD \'{password}\'')
        admin.execute(f'CREATE DATABASE "{name}"')
        admin.execute(f'REVOKE ALL ON DATABASE "{name}" FROM PUBLIC')
        admin.execute(f'GRANT CONNECT ON DATABASE "{name}" TO "{role}"')
    with psycopg.connect(**ADMIN, dbname=name, autocommit=True) as owner:
        owner.execute(SCHEMA.replace(':"role"', f'"{role}"'))
    connect = {"host": HOST, "port": ADMIN["port"], "dbname": name, "user": role, "password": password}
    for key, value in (("HOST", HOST), ("PORT", str(ADMIN["port"])), ("DATABASE", name), ("USER", role),
                       ("PASSWORD", password)):
        monkeypatch.setenv(f"AOA_LEDGER_{key}", value)
    yield connect
    with psycopg.connect(**ADMIN, dbname="postgres", autocommit=True) as admin:
        admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        admin.execute(f'DROP ROLE IF EXISTS "{role}"')


def decision(kind: str = AUTO_EXECUTE) -> Decision:
    return Decision(kind, "act", ["because"], "v1")


def test_two_ledgers_share_one_record(ledger_db):
    a, b = DecisionLedger(None, PostgresStore(ledger_db)), DecisionLedger(None, PostgresStore(ledger_db))
    assert a.store == b.store == "postgres"
    made = a.propose(decision(ESCALATE), "agent@example.com", "agent", {"target": "T-1"}, a.keys({"target": "T-1"}))
    # The second gateway sees the first one's proposal, rules on it, and the first sees the ruling.
    assert b.get(made["decision_id"])["status"] == "pending"
    b.resolve(made["decision_id"], "approver@example.com", "approved", "fine")
    assert a.get(made["decision_id"])["status"] == "approved"
    with pytest.raises(LedgerError) as refused:
        a.resolve(made["decision_id"], "approver@example.com", "rejected", "changed my mind")
    assert refused.value.code == "already_resolved"
    # Fingerprints are made with one shared key, so either gateway recognises the same target.
    assert a.keys({"target": "T-1"}) == b.keys({"target": "T-1"})


def test_the_gateway_role_can_only_read_and_append(ledger_db):
    DecisionLedger(None, PostgresStore(ledger_db)).propose(decision(), "agent@example.com", "agent", {}, {})
    with psycopg.connect(**ledger_db, autocommit=True) as conn:
        assert conn.execute("SELECT count(*) FROM decision_events").fetchone()[0] == 1
        for statement in ("UPDATE decision_events SET event = '{}'::jsonb", "DELETE FROM decision_events",
                          "TRUNCATE decision_events", "UPDATE ledger_secret SET key_hex = '00'",
                          "DROP TABLE decision_events", "CREATE TABLE sneaky (id int)"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute(statement)


def test_a_file_ledger_is_imported_once_with_its_key(ledger_db, tmp_path):
    path = tmp_path / "decisions.jsonl"
    old = DecisionLedger(str(path))
    first = old.propose(decision(ESCALATE), "agent@example.com", "agent", {"target": "T-9"}, old.keys({"target": "T-9"}))
    moved = DecisionLedger(str(path), PostgresStore(ledger_db, import_from=str(path)))
    assert moved.get(first["decision_id"])["status"] == "pending"
    # Same key, so an earlier target is still recognised after the move.
    assert moved.keys({"target": "T-9"}) == old.keys({"target": "T-9"})
    # Not imported a second time.
    again = DecisionLedger(str(path), PostgresStore(ledger_db, import_from=str(path)))
    assert len(again.records(lambda r: True)) == 1


def test_read_decide_write_is_serialised_across_gateways(ledger_db):
    """Each gateway reads the record, thinks, then writes. Without the shared lock
    both would read an empty record; with it, the second sees the first."""
    seen: list[int] = []

    def gateway_turn() -> None:
        ledger = DecisionLedger(None, PostgresStore(ledger_db))
        with ledger.deciding():
            before = len(ledger.earlier("agent@example.com", "act"))
            time.sleep(0.3)
            ledger.propose(decision(), "agent@example.com", "agent", {"saw": before}, {})
            seen.append(before)

    threads = [threading.Thread(target=gateway_turn) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(seen) == [0, 1]


def test_a_dropped_connection_is_reopened(ledger_db):
    ledger = DecisionLedger(None, PostgresStore(ledger_db))
    with psycopg.connect(**ADMIN, dbname="postgres", autocommit=True) as admin:
        admin.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE usename = %s", (ledger_db["user"],))
    # The first use after the drop may fail (and is refused, nothing recorded); the next reconnects.
    try:
        ledger.propose(decision(), "agent@example.com", "agent", {}, {})
    except LedgerError as err:
        assert err.code == "ledger_unavailable"
    ledger.propose(decision(), "agent@example.com", "agent", {"second": True}, {})
    assert any(r["params"].get("second") for r in ledger.records(lambda r: True))


def test_gateways_sharing_the_ledger_decide_repeats_and_daily_limits_together(ledger_db, gateway, tmp_path):
    one, _, _ = gateway(ledger_store="postgres")
    two, _, _ = gateway(ledger_store="postgres")
    assert one.get("/health").json()["ledger"] == "postgres"
    # A repeat proposed to the other gateway is still a repeat.
    first = one.post("/policy/evaluate", json=shift(shift_amount_usd=4000.0), headers=AGENT).json()
    again = two.post("/policy/evaluate", json=shift(shift_amount_usd=4000.0), headers=AGENT).json()
    assert first["decision"] == "AUTO_EXECUTE"
    assert again["decision"] == "DENY" and again["repeat_of"] == first["decision_id"]
    # The daily total counts what ran unattended through either gateway.
    second = two.post("/policy/evaluate", json=shift(shift_amount_usd=4000.0, target_campaign="CMP-1002"), headers=AGENT).json()
    third = one.post("/policy/evaluate", json=shift(shift_amount_usd=1000.0, target_campaign="CMP-1003"), headers=AGENT).json()
    assert second["decision"] == "AUTO_EXECUTE"
    assert third["decision"] == "ESCALATE" and "daily limit" in third["reasons"][0]
    # Ruled on through one gateway, reported through the other.
    ruled = two.post(f"/decisions/{third['decision_id']}/resolve", json={"verdict": "approve"}, headers=APPROVER)
    assert ruled.status_code == 200
    done = one.post(f"/decisions/{third['decision_id']}/outcome", json={"status": "executed"}, headers=AGENT)
    assert done.status_code == 200 and done.json()["status"] == "executed"
    assert two.get(f"/decisions/{third['decision_id']}", headers=AGENT).json()["status"] == "executed"
    # Nothing was written to the file ledger.
    assert not (tmp_path / "decisions.jsonl").exists()


# -- phase 5: answers, several approvals and call budgets, shared --------------------
def test_an_answer_kept_by_one_gateway_can_be_cited_through_another(ledger_db):
    a, b = DecisionLedger(None, PostgresStore(ledger_db)), DecisionLedger(None, PostgresStore(ledger_db))
    a.answered("answer-1", "Agent@example.com", "question", "SELECT 1", [{"cmpgn_id": "CMP-1"}], False)
    seen = b.answers_for("agent@example.com")
    assert seen["answer-1"]["rows"] == [{"cmpgn_id": "CMP-1"}] and not b.answers_for("other@example.com")


def test_two_approvals_from_two_gateways_approve_an_escalation(ledger_db):
    a, b = DecisionLedger(None, PostgresStore(ledger_db)), DecisionLedger(None, PostgresStore(ledger_db))
    escalation = Decision(ESCALATE, "act", ["large"], "v1", approvals_required=2)
    made = a.propose(escalation, "agent@example.com", "agent", {"target": "T-1"})
    a.resolve(made["decision_id"], "first@example.com", "approved", "")
    with pytest.raises(LedgerError) as twice:
        b.resolve(made["decision_id"], "FIRST@example.com", "approved", "")
    assert twice.value.code == "already_approved"
    assert b.resolve(made["decision_id"], "second@example.com", "approved", "")["status"] == "approved"
    assert a.get(made["decision_id"])["executable"]


def test_call_budgets_are_shared_by_every_gateway(ledger_db):
    from guardrails import BudgetLedger, GuardrailError
    from ledger_store import SharedBudgets

    first = BudgetLedger(3600, 3, 1, SharedBudgets(ledger_db), "calls")
    second = BudgetLedger(3600, 3, 1, SharedBudgets(ledger_db), "calls")
    proposals = BudgetLedger(3600, 1, 1, SharedBudgets(ledger_db), "proposals")
    first.charge("agent@example.com", 1, 1)
    second.charge("Agent@example.com", 1, 0)
    with pytest.raises(GuardrailError) as questions:
        second.charge("agent@example.com", 1, 1)          # the one question was spent through the first gateway
    assert questions.value.code == "question_budget_exceeded"
    first.charge("agent@example.com", 1, 0)
    with pytest.raises(GuardrailError) as calls:
        second.charge("agent@example.com", 1, 0)
    assert calls.value.code == "call_budget_exceeded"
    assert second.usage("agent@example.com")["tool_calls_used"] == 3
    # Another meter and another identity are counted apart.
    proposals.charge("agent@example.com", 1, 0)
    first.charge("other@example.com", 1, 0)


def test_concurrent_charges_never_spend_more_than_the_budget(ledger_db):
    from guardrails import BudgetLedger, GuardrailError
    from ledger_store import SharedBudgets

    gateways = [BudgetLedger(3600, 10, 10, SharedBudgets(ledger_db), "calls") for _ in range(4)]
    spent: list[int] = []

    def spend(budget: BudgetLedger) -> None:
        for _ in range(6):
            try:
                budget.charge("agent@example.com", 1, 0)
                spent.append(1)
            except GuardrailError:
                pass

    threads = [threading.Thread(target=spend, args=(g,)) for g in gateways]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(spent) == 10


def test_the_gateway_role_may_prune_budgets_but_never_edit_the_record(ledger_db):
    with psycopg.connect(**ledger_db, autocommit=True) as conn:
        conn.execute("INSERT INTO budget_charges (meter, identity, calls, questions) VALUES ('calls', 'a', 1, 0)")
        conn.execute("DELETE FROM budget_charges WHERE identity = 'a'")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("DELETE FROM decision_events")


def test_a_gateway_on_the_postgres_ledger_shares_its_budgets(ledger_db, gateway):
    client, _, _ = gateway(ledger_store="postgres", max_tool_calls=2, max_questions=5)
    other, _, _ = gateway(ledger_store="postgres", max_tool_calls=2, max_questions=5)
    assert client.get("/api/terms", headers=AGENT).status_code == 200
    assert other.get("/api/terms", headers=AGENT).status_code == 200
    assert client.get("/api/terms", headers=AGENT).json()["error"] == "call_budget_exceeded"
    assert other.get("/usage", headers=AGENT).json()["tool_calls_used"] == 2

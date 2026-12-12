"""The warehouse reader (warehouse.py): Databricks SQL through a fake Statement
Execution API, PostgreSQL against a throwaway server when AOA_TEST_PG_HOST names
one, and the evidence guards in the Databricks SQL dialect."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
from datetime import date
from decimal import Decimal
from pathlib import Path

import httpx
import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

import warehouse  # noqa: E402
from warehouse import Databricks, QueryError, WarehouseLookup  # noqa: E402

HOST = "dbc-test.cloud.databricks.example"


class FakeDatabricks:
    """Answers /api/2.0/sql/statements like a SQL warehouse, and records each request."""

    def __init__(self, *responses: dict | httpx.Response, chunks: dict[str, dict] | None = None,
                 token_status: int = 200) -> None:
        self.responses, self.chunks, self.token_status = list(responses), chunks or {}, token_status
        self.requests: list[httpx.Request] = []
        self.tokens_issued = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.path == "/oidc/v1/token":
            self.tokens_issued += 1
            if self.token_status != 200:
                return httpx.Response(self.token_status, json={"error": "invalid_client"})
            return httpx.Response(200, json={"access_token": f"oauth-{self.tokens_issued}", "expires_in": 3600})
        if request.method == "GET" and request.url.path in self.chunks:
            return httpx.Response(200, json=self.chunks[request.url.path])
        answer = self.responses.pop(0)
        return answer if isinstance(answer, httpx.Response) else httpx.Response(200, json=answer)

    def bodies(self) -> list[dict]:
        return [json.loads(r.content) for r in self.requests if r.url.path == "/api/2.0/sql/statements"]


def succeeded(columns: list[tuple[str, str]], rows: list[list], link: str | None = None) -> dict:
    result: dict = {"data_array": rows}
    if link:
        result["next_chunk_internal_link"] = link
    return {"statement_id": "01ef", "status": {"state": "SUCCEEDED"},
            "manifest": {"schema": {"columns": [{"name": n, "type_name": t} for n, t in columns]}},
            "result": result}


def databricks(fake: FakeDatabricks, **credentials) -> Databricks:
    return Databricks(f"https://{HOST}/", "wh-1", "enterprise_dw", transport=httpx.MockTransport(fake),
                      **(credentials or {"token": "dapi-test"}))


def test_a_statement_runs_on_the_named_warehouse_and_catalog_with_typed_values():
    fake = FakeDatabricks(succeeded(
        [("SYS_SRC_CD", "STRING"), ("overdue_tasks", "LONG"), ("share", "DECIMAL"), ("ratio", "DOUBLE"),
         ("late", "BOOLEAN"), ("due_dt", "DATE"), ("note", "STRING")],
        [["IDP", "11", "0.5000", "1.25", "true", "2026-12-01", None]]))
    columns, rows = databricks(fake).query("SELECT 1", timeout_s=15)

    assert columns == ["sys_src_cd", "overdue_tasks", "share", "ratio", "late", "due_dt", "note"]
    assert rows == [("IDP", 11, Decimal("0.5000"), 1.25, True, date(2026, 12, 1), None)]
    (request,) = fake.requests
    assert request.url.host == HOST and request.headers["authorization"] == "Bearer dapi-test"
    body = json.loads(request.content)
    assert body["warehouse_id"] == "wh-1" and body["catalog"] == "enterprise_dw"
    assert body["wait_timeout"] == "15s" and body["on_wait_timeout"] == "CANCEL"
    assert body["disposition"] == "INLINE" and body["format"] == "JSON_ARRAY" and "parameters" not in body


def test_parameters_are_sent_as_named_parameters_never_spliced_into_the_text():
    fake = FakeDatabricks(succeeded([("bdgt_cap_usd", "DECIMAL")], [["60000.00"]]))
    sql = "SELECT bdgt_cap_usd FROM mktg_gold.dim_cmpgn_mstr WHERE cmpgn_id = %(source_campaign)s"
    _, rows = databricks(fake).query(sql, {"source_campaign": "CMP-1005' OR '1'='1"}, max_rows=1)

    body = fake.bodies()[0]
    assert body["statement"] == "SELECT bdgt_cap_usd FROM mktg_gold.dim_cmpgn_mstr WHERE cmpgn_id = :source_campaign"
    assert body["parameters"] == [{"name": "source_campaign", "value": "CMP-1005' OR '1'='1", "type": "STRING"}]
    assert body["row_limit"] == 1 and rows == [(Decimal("60000.00"),)]


@pytest.mark.parametrize("value, expected", [
    (5, {"value": "5", "type": "BIGINT"}), (2.5, {"value": "2.5", "type": "DOUBLE"}),
    (True, {"value": "true", "type": "BOOLEAN"}), (None, {"type": "STRING"}),
])
def test_parameter_types(value, expected):
    fake = FakeDatabricks(succeeded([("x", "LONG")], []))
    databricks(fake).query("SELECT %(v)s AS x WHERE %(v)s IS NOT NULL", {"v": value})
    assert fake.bodies()[0]["parameters"] == [{"name": "v", **expected}]


def test_a_large_result_is_read_chunk_by_chunk():
    fake = FakeDatabricks(
        succeeded([("n", "INT")], [["1"], ["2"]], link="/api/2.0/sql/statements/01ef/result/chunks/1"),
        chunks={"/api/2.0/sql/statements/01ef/result/chunks/1": {"data_array": [["3"]]}})
    _, rows = databricks(fake).query("SELECT n FROM t")
    assert rows == [(1,), (2,), (3,)]


def test_a_chunk_link_is_followed_as_given_and_never_to_another_host():
    fake = FakeDatabricks(
        succeeded([("n", "INT")], [["1"]], link="/api/2.0/sql/statements/01ef/result/chunks/1?row_offset=1"),
        chunks={"/api/2.0/sql/statements/01ef/result/chunks/1": {"data_array": [["2"]]}})
    _, rows = databricks(fake).query("SELECT n FROM t")
    assert rows == [(1,), (2,)]
    assert fake.requests[-1].url.params["row_offset"] == "1"
    for link in ("https://elsewhere.example/steal", "//elsewhere.example/steal"):
        fake = FakeDatabricks(succeeded([("n", "INT")], [["1"]], link=link))
        with pytest.raises(QueryError, match="outside the workspace"):
            databricks(fake).query("SELECT n FROM t")
        assert all(r.url.host != "elsewhere.example" for r in fake.requests)


@pytest.mark.parametrize("answer, fragment", [
    ({"status": {"state": "FAILED", "error": {"message": "[TABLE_OR_VIEW_NOT_FOUND] hr_gold.nope"}}},
     "FAILED: [TABLE_OR_VIEW_NOT_FOUND] hr_gold.nope"),
    ({"status": {"state": "CANCELED"}}, "CANCELED: did not finish in time"),
    (httpx.Response(403, json={"message": "User does not have USE CATALOG on Catalog 'enterprise_dw'"}),
     "HTTP 403: User does not have USE CATALOG"),
])
def test_a_statement_that_does_not_succeed_is_an_error_not_an_empty_result(answer, fragment):
    with pytest.raises(QueryError, match=fragment.replace("[", r"\[").replace("]", r"\]")):
        databricks(FakeDatabricks(answer)).query("SELECT 1")


def test_an_unreachable_workspace_is_an_error():
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route", request=request)
    reader = Databricks(HOST, "wh-1", "c", token="t", transport=httpx.MockTransport(down))
    with pytest.raises(QueryError, match="unreachable"):
        reader.query("SELECT 1")


def test_a_service_principal_signs_in_once_and_reuses_its_token():
    fake = FakeDatabricks(succeeded([("n", "INT")], [["1"]]), succeeded([("n", "INT")], [["2"]]))
    reader = databricks(fake, client_id="sp-id", client_secret="sp-secret")
    reader.query("SELECT 1")
    reader.query("SELECT 2")

    assert fake.tokens_issued == 1
    sign_in = fake.requests[0]
    assert sign_in.url.path == "/oidc/v1/token" and b"grant_type=client_credentials" in sign_in.content
    assert sign_in.headers["authorization"].startswith("Basic ")
    assert [r.headers["authorization"] for r in fake.requests[1:]] == ["Bearer oauth-1", "Bearer oauth-1"]


def test_refused_service_principal_credentials_are_an_error():
    with pytest.raises(QueryError, match="refused the service principal"):
        databricks(FakeDatabricks(token_status=401), client_id="sp", client_secret="wrong").query("SELECT 1")


def test_databricks_needs_a_credential():
    with pytest.raises(ValueError, match="TOKEN"):
        Databricks(HOST, "wh-1", "c")


@pytest.fixture
def clean_env(monkeypatch):
    for name in list(os.environ):
        if name.startswith(("AOA_DW_", "AOA_SQL_DIALECT", "PGHOST", "PGPORT")):
            monkeypatch.delenv(name)
    return monkeypatch


def test_settings_choose_the_warehouse_and_its_dialect(clean_env):
    assert warehouse.kind() == "postgres" and warehouse.sql_dialect() == "postgres"
    assert not warehouse.configured() and WarehouseLookup.from_env() is None

    clean_env.setenv("AOA_DW_KIND", "Databricks")
    assert warehouse.sql_dialect() == "databricks" and not warehouse.configured()
    clean_env.setenv("AOA_DW_DATABRICKS_HOST", HOST)
    clean_env.setenv("AOA_DW_DATABRICKS_HTTP_PATH", "/sql/1.0/warehouses/wh-from-path")
    clean_env.setenv("AOA_DW_DATABRICKS_CLIENT_ID", "sp-id")
    clean_env.setenv("AOA_DW_DATABRICKS_CLIENT_SECRET", "sp-secret")
    clean_env.setenv("AOA_DW_DATABASE", "main_catalog")
    assert warehouse.configured() and isinstance(WarehouseLookup.from_env(), WarehouseLookup)

    fake = FakeDatabricks(succeeded([("n", "INT")], [["1"]]))
    with warehouse.from_env("frozen_copy", transport=httpx.MockTransport(fake)) as reader:
        reader.query("SELECT 1")
    assert fake.bodies()[0]["catalog"] == "frozen_copy"      # AOA_FIXTURE_DATABASE is a catalog here
    assert fake.bodies()[0]["warehouse_id"] == "wh-from-path"
    clean_env.setenv("AOA_DW_DATABRICKS_WAREHOUSE_ID", "wh-1")  # named outright, it wins
    assert warehouse._warehouse_id() == "wh-1"

    clean_env.setenv("AOA_SQL_DIALECT", "spark")
    assert warehouse.sql_dialect() == "spark"
    clean_env.setenv("AOA_DW_KIND", "oracle")
    with pytest.raises(ValueError, match="AOA_DW_KIND"):
        warehouse.kind()


def test_the_gateway_lookups_read_databricks():
    fake = FakeDatabricks(succeeded([("bdgt_cap_usd", "DECIMAL")], [["60000.00"]]),
                          succeeded([("cmpgn_id", "STRING"), ("roas", "DECIMAL")], [["CMP-1005", "4.0500"]]),
                          succeeded([("n", "INT")], [[str(i)] for i in range(warehouse.MAX_ROWS + 1)]))
    lookup = WarehouseLookup(lambda: databricks(fake))

    assert lookup("source_budget_usd", "SELECT bdgt_cap_usd FROM t WHERE id = %(id)s", {"id": "CMP-1005"}) == 60000.0
    assert lookup.rows("ROAS", "SELECT cmpgn_id, roas FROM t") == [{"cmpgn_id": "CMP-1005", "roas": 4.05}]
    with pytest.raises(ValueError, match="more than"):
        lookup.rows("Too big", "SELECT n FROM t")
    assert [b.get("row_limit") for b in fake.bodies()] == [1, warehouse.MAX_ROWS + 1, warehouse.MAX_ROWS + 1]


GUARDED_PACK = """
domain: employee_experience
guards:
  - table: hr_gold.fct_onb_task
    rule: Overdue means PENDING and past its due date.
    require:
      - "task_stat_cd = 'PENDING'"
      - "due_dt < CURRENT_DATE"
metrics: []
"""


def guard_check(tmp_path: Path, sql: str, kind: str) -> list[str]:
    """EvidenceGuards in a fresh interpreter, because the dialect is read when policy.py loads."""
    (tmp_path / "pack.yaml").write_text(GUARDED_PACK, encoding="utf-8")
    script = textwrap.dedent(f"""
        import json, sys
        sys.path.insert(0, {str(HERE)!r})
        from policy import EvidenceGuards
        print(json.dumps(EvidenceGuards({str(tmp_path)!r}).violations({sql!r}, ["hr_gold.fct_onb_task"])))
    """)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("AOA_DW_", "AOA_SQL_DIALECT"))}
    out = subprocess.run([sys.executable, "-c", script], env={**env, "AOA_DW_KIND": kind},
                         capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def test_evidence_written_in_databricks_sql_is_checked_against_the_guards(tmp_path):
    good = ("SELECT `sys_src_cd`, COUNT(*) AS overdue_tasks FROM enterprise_dw.hr_gold.fct_onb_task t "
            "WHERE t.`TASK_STAT_CD` = 'PENDING' AND t.due_dt < current_date() GROUP BY ALL")
    assert guard_check(tmp_path, good, "databricks") == []

    every_pending = good.replace(" AND t.due_dt < current_date()", "")
    problems = guard_check(tmp_path, every_pending, "databricks")
    assert len(problems) == 1 and "due_dt < CURRENT_DATE" in problems[0]

    elsewhere = good.replace("enterprise_dw.hr_gold.fct_onb_task", "enterprise_dw.hr_gold.fct_other")
    assert any("does not read hr_gold.fct_onb_task" in p for p in guard_check(tmp_path, elsewhere, "databricks"))


PG_HOST = os.environ.get("AOA_TEST_PG_HOST")


@pytest.mark.skipif(not PG_HOST, reason="set AOA_TEST_PG_HOST (and _PASSWORD) to run against PostgreSQL")
def test_postgres_reads_and_refuses_to_write():
    pytest.importorskip("psycopg")
    reader = warehouse.Postgres(PG_HOST, int(os.environ.get("AOA_TEST_PG_PORT") or 5432), "postgres",
                                os.environ.get("AOA_TEST_PG_USER") or "postgres", os.environ["AOA_TEST_PG_PASSWORD"])
    with reader:
        columns, rows = reader.query("SELECT %(n)s::int AS N, 2.50::numeric AS share", {"n": 7})
        assert columns == ["n", "share"] and rows == [(7, Decimal("2.50"))]
        with pytest.raises(QueryError, match="read-only"):
            reader.query("CREATE TABLE aoa_should_not_exist (x int)")
        with pytest.raises(QueryError, match="statement timeout"):
            reader.query("SELECT pg_sleep(3)", timeout_s=1)

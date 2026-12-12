"""Read-only access to the warehouse, shared by everything that reads it itself.

Four parts of the accelerator run SQL against the warehouse without a model: the
gateway (policy fields declared with ``verify``, and certified metrics it runs
for ``POST /certified`` and to compare answers), the pack verifier, the workflow
rehearsal and agents in certified-SQL mode. They all connect through
``from_env()``, which reads ``AOA_DW_KIND``:

``postgres`` (the default)
    psycopg, as the warehouse's read-only role (``AOA_DW_READER_USER``), in a
    read-only transaction with a statement timeout.

``databricks``
    A Databricks SQL warehouse, through the Statement Execution API over HTTPS
    (``POST /api/2.0/sql/statements``), so no Databricks driver is installed.
    ``AOA_DW_DATABASE`` names the Unity Catalog catalog that unqualified
    ``schema.table`` names resolve in. The SQL warehouse is
    ``AOA_DW_DATABRICKS_WAREHOUSE_ID``, or the last part of its HTTP path
    (``AOA_DW_DATABRICKS_HTTP_PATH``, as the workspace shows it and as Auto
    Ontology's own connection takes it). The credential is a service principal's
    OAuth client (``AOA_DW_DATABRICKS_CLIENT_ID`` and ``_CLIENT_SECRET``,
    machine-to-machine) or a token (``AOA_DW_DATABRICKS_TOKEN``). Databricks has
    no read-only session: read-only is the principal's grants (USE CATALOG, USE
    SCHEMA and SELECT, nothing else), so never give it more.

Queries name their parameters as ``%(name)s`` for both kinds.
"""

from __future__ import annotations

import os
import re
import time
from datetime import date
from decimal import Decimal
from typing import Any

import httpx

# A certified result larger than this is not compared or handed out.
MAX_ROWS = 2_000
KINDS = ("postgres", "databricks")
_PARAM = re.compile(r"%\((\w+)\)s")


class QueryError(Exception):
    """A query that did not run: refused, failed, timed out, or the warehouse is unreachable."""


def kind() -> str:
    value = (os.environ.get("AOA_DW_KIND") or "postgres").strip().lower()
    if value not in KINDS:
        raise ValueError(f"AOA_DW_KIND must be one of {', '.join(KINDS)}, not {value!r}")
    return value


def sql_dialect() -> str:
    """The SQL dialect certified and evidence SQL is written in: AOA_SQL_DIALECT, or the warehouse's own."""
    return os.environ.get("AOA_SQL_DIALECT") or {"postgres": "postgres", "databricks": "databricks"}[kind()]


class Warehouse:
    """One read-only session. ``query`` returns the column names (lower case) and the rows."""

    def query(self, sql: str, params: dict[str, Any] | None = None, *, timeout_s: int = 15,
              max_rows: int | None = None) -> tuple[list[str], list[tuple[Any, ...]]]:
        raise NotImplementedError

    def close(self) -> None:
        pass

    def __enter__(self) -> "Warehouse":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()


class Postgres(Warehouse):
    def __init__(self, host: str, port: int, dbname: str, user: str, password: str) -> None:
        self._args = {"host": host, "port": port, "dbname": dbname, "user": user, "password": password}
        self._conn: Any = None

    def query(self, sql, params=None, *, timeout_s=15, max_rows=None):
        import psycopg

        try:
            if self._conn is None:
                self._conn = psycopg.connect(**self._args, connect_timeout=5, autocommit=True,
                                             options="-c default_transaction_read_only=on")
            with self._conn.cursor() as cur:
                cur.execute(f"SET statement_timeout = {int(timeout_s) * 1000}")
                cur.execute(sql, params)
                columns = [d[0].lower() for d in cur.description or []]
                rows = cur.fetchmany(max_rows) if max_rows else cur.fetchall()
            return columns, [tuple(r) for r in rows]
        except psycopg.Error as exc:
            raise QueryError(str(exc).splitlines()[0] if str(exc) else type(exc).__name__) from exc

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None


# Statement Execution API result types, converted to what psycopg would return.
_INTEGER = {"BYTE", "SHORT", "INT", "LONG"}
_FLOAT = {"FLOAT", "DOUBLE"}


def _convert(value: Any, type_name: str) -> Any:
    if value is None:
        return None
    if type_name in _INTEGER:
        return int(value)
    if type_name in _FLOAT:
        return float(value)
    if type_name == "DECIMAL":
        return Decimal(value)
    if type_name == "BOOLEAN":
        return str(value).lower() == "true"
    if type_name == "DATE":
        return date.fromisoformat(value)
    return value


def _parameter(name: str, value: Any) -> dict[str, Any]:
    if value is None:
        return {"name": name, "type": "STRING"}                       # no value: SQL NULL
    if isinstance(value, bool):
        return {"name": name, "value": "true" if value else "false", "type": "BOOLEAN"}
    if isinstance(value, int):
        return {"name": name, "value": str(value), "type": "BIGINT"}
    if isinstance(value, (float, Decimal)):
        return {"name": name, "value": str(value), "type": "DOUBLE"}
    return {"name": name, "value": str(value), "type": "STRING"}


class Databricks(Warehouse):
    """A Databricks SQL warehouse, through the Statement Execution API."""

    def __init__(self, host: str, warehouse_id: str, catalog: str, *, token: str | None = None,
                 client_id: str | None = None, client_secret: str | None = None,
                 transport: httpx.BaseTransport | None = None) -> None:
        host = host.strip().removeprefix("https://").removeprefix("http://").rstrip("/")
        if not token and not (client_id and client_secret):
            raise ValueError("Databricks needs AOA_DW_DATABRICKS_TOKEN, or a CLIENT_ID and CLIENT_SECRET")
        self._warehouse_id, self._catalog = warehouse_id, catalog
        self._token, self._client = token, (client_id, client_secret)
        self._expires = float("inf") if token else 0.0
        self._http = httpx.Client(base_url=f"https://{host}", transport=transport,
                                  timeout=httpx.Timeout(70.0, connect=10.0), follow_redirects=False)

    def _bearer(self) -> str:
        if time.monotonic() >= self._expires:                         # OAuth machine-to-machine
            response = self._http.post("/oidc/v1/token", auth=self._client,
                                       data={"grant_type": "client_credentials", "scope": "all-apis"})
            if response.status_code != 200:
                raise QueryError(f"Databricks refused the service principal's credentials (HTTP {response.status_code})")
            body = response.json()
            self._token = body["access_token"]
            self._expires = time.monotonic() + max(60, int(body.get("expires_in", 3600)) - 60)
        return f"Bearer {self._token}"

    def _call(self, method: str, url: str, **kwargs: Any) -> dict[str, Any]:
        try:
            response = self._http.request(method, url, headers={"Authorization": self._bearer()}, **kwargs)
        except httpx.HTTPError as exc:
            raise QueryError(f"Databricks is unreachable ({type(exc).__name__})") from exc
        if response.status_code != 200:
            try:
                message = response.json().get("message") or ""
            except ValueError:
                message = ""
            raise QueryError(f"Databricks answered HTTP {response.status_code}" + (f": {message}" if message else ""))
        return response.json()

    def query(self, sql, params=None, *, timeout_s=15, max_rows=None):
        names = _PARAM.findall(sql)
        body: dict[str, Any] = {
            "statement": _PARAM.sub(lambda m: ":" + m.group(1), sql),
            "warehouse_id": self._warehouse_id,
            "catalog": self._catalog,
            # The API waits 5 to 50 seconds; a statement still running then is cancelled.
            "wait_timeout": f"{min(50, max(5, int(timeout_s)))}s",
            "on_wait_timeout": "CANCEL",
            "disposition": "INLINE",
            "format": "JSON_ARRAY",
        }
        if names:
            body["parameters"] = [_parameter(n, (params or {}).get(n)) for n in dict.fromkeys(names)]
        if max_rows:
            body["row_limit"] = max_rows
        result = self._call("POST", "/api/2.0/sql/statements", json=body)
        state = (result.get("status") or {}).get("state")
        if state != "SUCCEEDED":
            error = (result.get("status") or {}).get("error") or {}
            detail = error.get("message") or ("did not finish in time" if state in ("CANCELED", "PENDING", "RUNNING") else "")
            raise QueryError(f"Databricks statement {state or 'failed'}" + (f": {detail}" if detail else ""))
        schema = (result.get("manifest") or {}).get("schema") or {}
        columns = [(c["name"].lower(), (c.get("type_name") or "STRING").upper()) for c in schema.get("columns") or []]
        rows: list[tuple[Any, ...]] = []
        chunk = result.get("result") or {}
        while True:
            for raw in chunk.get("data_array") or []:
                rows.append(tuple(_convert(v, t) for v, (_, t) in zip(raw, columns)))
            link = chunk.get("next_chunk_internal_link")
            if not link or (max_rows and len(rows) >= max_rows):
                break
            if not link.startswith("/") or link.startswith("//"):   # a path on this workspace, never another host
                raise QueryError("Databricks returned a result link outside the workspace")
            chunk = self._call("GET", link)                          # opaque: followed as given, query string kept
        return [c for c, _ in columns], rows[:max_rows] if max_rows else rows

    def close(self) -> None:
        self._http.close()


def _warehouse_id() -> str:
    """AOA_DW_DATABRICKS_WAREHOUSE_ID, or the id at the end of /sql/1.0/warehouses/<id>."""
    env = os.environ.get
    return (env("AOA_DW_DATABRICKS_WAREHOUSE_ID") or (env("AOA_DW_DATABRICKS_HTTP_PATH") or "").rstrip("/").rsplit("/", 1)[-1]).strip()


def configured() -> bool:
    """Whether AOA_DW_* settings name a warehouse this process can read."""
    env = os.environ.get
    if kind() == "databricks":
        return bool(env("AOA_DW_DATABRICKS_HOST") and _warehouse_id()
                    and (env("AOA_DW_DATABRICKS_TOKEN") or env("AOA_DW_DATABRICKS_CLIENT_SECRET")))
    return bool(env("AOA_DW_READER_PASSWORD"))


def from_env(database: str | None = None, transport: httpx.BaseTransport | None = None) -> Warehouse:
    """The warehouse AOA_DW_* settings name. ``database`` overrides AOA_DW_DATABASE: a
    frozen copy (AOA_FIXTURE_DATABASE) is another database on PostgreSQL, another
    catalog on Databricks."""
    env = os.environ.get
    name = database or env("AOA_DW_DATABASE") or "enterprise_dw"
    if not configured():
        raise QueryError(f"no {kind()} warehouse is configured (see AOA_DW_* in .env.example)")
    if kind() == "databricks":
        return Databricks(env("AOA_DW_DATABRICKS_HOST", ""), _warehouse_id(), name,
                          token=env("AOA_DW_DATABRICKS_TOKEN") or None,
                          client_id=env("AOA_DW_DATABRICKS_CLIENT_ID") or None,
                          client_secret=env("AOA_DW_DATABRICKS_CLIENT_SECRET") or None, transport=transport)
    return Postgres(env("AOA_DW_HOST") or env("PGHOST") or "postgres", int(env("AOA_DW_PORT") or env("PGPORT") or 5432),
                    name, env("AOA_DW_READER_USER") or "aoa_reader", env("AOA_DW_READER_PASSWORD", ""))


def _plain(value: Any) -> Any:
    """A value as JSON carries it: numbers as numbers, dates and the rest as text."""
    if isinstance(value, Decimal):
        return float(value)
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


class WarehouseLookup:
    """The gateway's reads: one short session per lookup."""

    def __init__(self, open_warehouse: Any = from_env) -> None:
        self._open = open_warehouse

    @classmethod
    def from_env(cls) -> "WarehouseLookup | None":
        """A lookup on the warehouse AOA_DW_* settings name, or None when none is configured."""
        return cls() if configured() else None

    def rows(self, metric: str, sql: str) -> list[dict[str, Any]]:
        """Every row a certified metric's SQL returns now, as plain values, to compare an answer with."""
        with self._open() as warehouse:
            columns, found = warehouse.query(sql, timeout_s=15, max_rows=MAX_ROWS + 1)
        if len(found) > MAX_ROWS:
            raise ValueError(f"{metric} returns more than {MAX_ROWS} rows")
        return [{c: _plain(v) for c, v in zip(columns, row)} for row in found]

    def __call__(self, field: str, sql: str, args: dict[str, Any]) -> Any:
        """The first column of the first row, or None when there is no row."""
        with self._open() as warehouse:
            _, found = warehouse.query(sql, args, timeout_s=5, max_rows=1)
        if not found:
            return None
        value = found[0][0]
        return float(value) if isinstance(value, Decimal) else value

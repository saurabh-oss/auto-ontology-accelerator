"""Read-only lookups in the warehouse, for policy fields declared with ``verify``.

An agent reports some facts about the world in its proposal, such as a
campaign's budget cap. A limit that rests on such a figure is only as good as
the figure, so a policy can ask the gateway to read the true value itself.
Each lookup opens a short connection as the warehouse's read-only role, in a
read-only transaction with a statement timeout.
"""

from __future__ import annotations

import os
from decimal import Decimal
from typing import Any

import psycopg

# A certified result larger than this is not compared or handed out.
MAX_ROWS = 2_000


def _plain(value: Any) -> Any:
    """A value as JSON carries it: numbers as numbers, dates and the rest as text."""
    if isinstance(value, Decimal):
        return float(value)
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


class WarehouseLookup:
    def __init__(self, host: str, port: int, dbname: str, user: str, password: str) -> None:
        self._connect = {"host": host, "port": port, "dbname": dbname, "user": user, "password": password}

    @classmethod
    def from_env(cls) -> "WarehouseLookup | None":
        """The warehouse named by AOA_DW_* (or PG*) settings, or None when none is configured."""
        env = os.environ.get
        host, password = env("AOA_DW_HOST") or env("PGHOST"), env("AOA_DW_READER_PASSWORD")
        if not host or not password:
            return None
        return cls(
            host, int(env("AOA_DW_PORT") or env("PGPORT") or 5432), env("AOA_DW_DATABASE") or "enterprise_dw",
            env("AOA_DW_READER_USER") or "aoa_reader", password,
        )

    def rows(self, metric: str, sql: str) -> list[dict[str, Any]]:
        """Every row a certified metric's SQL returns now, as plain values, to compare an answer with."""
        with psycopg.connect(
            **self._connect, connect_timeout=5,
            options="-c statement_timeout=15000 -c default_transaction_read_only=on",
        ) as conn, conn.cursor() as cur:
            cur.execute(sql)
            columns = [c.name.lower() for c in cur.description or []]
            found = cur.fetchmany(MAX_ROWS + 1)
        if len(found) > MAX_ROWS:
            raise ValueError(f"{metric} returns more than {MAX_ROWS} rows")
        return [{c: _plain(v) for c, v in zip(columns, row)} for row in found]

    def __call__(self, field: str, sql: str, args: dict[str, Any]) -> Any:
        """The first column of the first row, or None when there is no row."""
        with psycopg.connect(
            **self._connect, connect_timeout=5,
            options="-c statement_timeout=5000 -c default_transaction_read_only=on",
        ) as conn:
            row = conn.execute(sql, args).fetchone()
        if row is None:
            return None
        return float(row[0]) if isinstance(row[0], Decimal) else row[0]

"""Where the decision ledger's events are kept.

Two stores, chosen with AOA_LEDGER_STORE:

``file`` (default)
    An append-only JSON-lines file beside its fingerprint key
    (``decisions.jsonl`` and ``decisions.key``). One gateway process.

``postgres``
    Two tables in a database of their own (see ``ledger_schema.sql``). The
    gateway's role may only INSERT and SELECT, so the record cannot be edited
    or deleted through it. Every write takes one transaction-scoped advisory
    lock: several gateways can share the ledger, a read-decide-write sequence
    is never interleaved with another gateway's, and events are committed in
    the order of their ids, so a reader that has seen id N has seen everything
    before it. On first start against an empty table, the file ledger named by
    AOA_DECISION_LEDGER (and its key) is imported, so moving to Postgres keeps
    the history and still recognises repeats of earlier proposals.

Both expose the same small interface: ``open()`` returns the fingerprint key
and every event so far; ``exclusive()`` brackets a read-decide-write; ``since()``
returns events other gateways wrote; ``append()`` writes one.
"""

from __future__ import annotations

import json
import logging
import os
import secrets
from contextlib import contextmanager, nullcontext
from pathlib import Path
from typing import Any, ContextManager, Iterator

logger = logging.getLogger("aoa.gateway")

# Any constant will do; every gateway sharing a ledger must use the same one.
LEDGER_LOCK = 0x414F_415F_4C45_4447  # "AOA_LEDG"


class StoreError(Exception):
    """The ledger's store could not be read or written."""


def read_events(path: Path) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    if not path.exists():
        return events
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            events.append(json.loads(line))
        except ValueError:
            logger.error("ledger %s line %d is not JSON; skipped", path, number)
    return events


def file_key(path: Path, create: bool) -> bytes | None:
    """The fingerprint key kept beside a file ledger: read, or created once when ``create``."""
    key_file = path.with_suffix(".key")
    if not create:
        return bytes.fromhex(key_file.read_text(encoding="ascii").strip()) if key_file.exists() else None
    try:
        fd = os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return bytes.fromhex(key_file.read_text(encoding="ascii").strip())
    with os.fdopen(fd, "w", encoding="ascii") as handle:
        key = secrets.token_bytes(32)
        handle.write(key.hex())
    return key


class FileStore:
    kind = "file"

    def __init__(self, path: str | None) -> None:
        self._path = Path(path) if path else None

    @property
    def path(self) -> Path | None:
        return self._path

    def open(self) -> tuple[bytes, list[dict[str, Any]]]:
        if self._path:
            try:
                self._path.parent.mkdir(parents=True, exist_ok=True)
                key = file_key(self._path, create=True)
                assert key is not None
                return key, read_events(self._path)
            except (OSError, ValueError) as exc:
                logger.error("ledger directory or key unavailable (%s); decisions are kept in memory only", exc)
                self._path = None
        return secrets.token_bytes(32), []

    def exclusive(self) -> ContextManager[None]:
        return nullcontext()   # one process: the ledger's own lock is enough

    def since(self) -> list[dict[str, Any]]:
        return []              # nobody else writes this file

    def rewind(self) -> None:
        pass

    def append(self, event: dict[str, Any]) -> None:
        if not self._path:
            return
        try:
            with self._path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(event, separators=(",", ":"), default=str) + "\n")
        except OSError as exc:
            logger.error("ledger write failed: %s", exc)


class PostgresStore:
    kind = "postgres"

    def __init__(self, connect: dict[str, Any], import_from: str | None = None) -> None:
        self._connect = connect
        self._import = Path(import_from) if import_from else None
        self._conn: Any = None
        self._cursor = 0      # highest event id folded in
        self._depth = 0       # nesting of exclusive()

    @classmethod
    def from_env(cls, import_from: str | None = None) -> "PostgresStore":
        env = os.environ.get
        password = env("AOA_LEDGER_PASSWORD")
        if not password:
            raise StoreError("AOA_LEDGER_STORE=postgres needs AOA_LEDGER_PASSWORD.")
        return cls({
            "host": env("AOA_LEDGER_HOST") or "postgres", "port": int(env("AOA_LEDGER_PORT") or 5432),
            "dbname": env("AOA_LEDGER_DATABASE") or "aoa_ledger", "user": env("AOA_LEDGER_USER") or "aoa_ledger",
            "password": password,
        }, import_from)

    # -- connection -----------------------------------------------------------
    def _db(self) -> Any:
        import psycopg

        if self._conn is None or self._conn.closed or self._conn.broken:
            try:
                self._conn = psycopg.connect(**self._connect, connect_timeout=5, autocommit=True,
                                             options="-c statement_timeout=15000")
            except psycopg.Error as exc:
                raise StoreError(f"ledger database unreachable: {str(exc).splitlines()[0] if str(exc) else type(exc).__name__}") from exc
        return self._conn

    @contextmanager
    def exclusive(self) -> Iterator[None]:
        if self._depth:
            self._depth += 1
            try:
                yield
            finally:
                self._depth -= 1
            return
        import psycopg

        conn = self._db()
        try:
            with conn.transaction():
                conn.execute("SELECT pg_advisory_xact_lock(%s)", (LEDGER_LOCK,))
                self._depth = 1
                try:
                    yield
                finally:
                    self._depth = 0
        except psycopg.Error as exc:
            raise StoreError(f"ledger database error: {str(exc).splitlines()[0] if str(exc) else type(exc).__name__}") from exc

    # -- events ---------------------------------------------------------------
    def open(self) -> tuple[bytes, list[dict[str, Any]]]:
        with self.exclusive():
            conn = self._db()
            row = conn.execute("SELECT key_hex FROM ledger_secret WHERE id = 1").fetchone()
            if row is None:
                key = (file_key(self._import, create=False) if self._import else None) or secrets.token_bytes(32)
                conn.execute("INSERT INTO ledger_secret (id, key_hex) VALUES (1, %s)", (key.hex(),))
            else:
                key = bytes.fromhex(row[0])
            empty = conn.execute("SELECT NOT EXISTS (SELECT 1 FROM decision_events)").fetchone()[0]
            if empty and self._import and self._import.exists():
                imported = read_events(self._import)
                for event in imported:
                    self._insert(event)
                logger.info("ledger: imported %d event(s) from %s into Postgres", len(imported), self._import)
            self._cursor = 0
            return key, self.since()

    def rewind(self) -> None:
        """Read everything again on the next ``since()``: after a failed write, memory may be ahead."""
        self._cursor = 0

    def since(self) -> list[dict[str, Any]]:
        import psycopg

        try:
            rows = self._db().execute(
                "SELECT id, event FROM decision_events WHERE id > %s ORDER BY id", (self._cursor,)
            ).fetchall()
        except psycopg.Error as exc:
            raise StoreError(f"ledger database error: {str(exc).splitlines()[0] if str(exc) else type(exc).__name__}") from exc
        if rows:
            self._cursor = rows[-1][0]
        return [r[1] if isinstance(r[1], dict) else json.loads(r[1]) for r in rows]

    def _insert(self, event: dict[str, Any]) -> None:
        # Moves the cursor past this gateway's own event, which is already folded
        # in. Safe because every insert happens under the lock, after since().
        self._cursor = self._db().execute(
            "INSERT INTO decision_events (event) VALUES (%s::jsonb) RETURNING id",
            (json.dumps(event, separators=(",", ":"), default=str),),
        ).fetchone()[0]

    def append(self, event: dict[str, Any]) -> None:
        if not self._depth:
            raise StoreError("ledger write outside a transaction")
        self._insert(event)


# Lock class for budget rows, apart from the ledger's lock: a budget charge never waits on a decision.
BUDGET_LOCK_CLASS = 0x414F_4142  # "AOAB"


class SharedBudgets:
    """Call budgets kept in the ledger's database, so every gateway sharing it counts the same calls.

    One row per charge in ``budget_charges``; a charge counts the rows in the
    window and inserts its own under a lock per (meter, identity), so two
    gateways cannot both spend the last call. Rows older than a day past the
    window are deleted now and then: the only table the gateway may delete from.
    """

    def __init__(self, connect: dict[str, Any]) -> None:
        import threading

        self._connect = connect
        self._conn: Any = None
        self._lock = threading.Lock()
        self._charges = 0

    @classmethod
    def from_env(cls) -> "SharedBudgets":
        return cls(PostgresStore.from_env()._connect)

    def _db(self) -> Any:
        import psycopg

        if self._conn is None or self._conn.closed or self._conn.broken:
            try:
                self._conn = psycopg.connect(**self._connect, connect_timeout=5, autocommit=True,
                                             options="-c statement_timeout=5000")
            except psycopg.Error as exc:
                raise StoreError(f"budget database unreachable: {type(exc).__name__}") from exc
        return self._conn

    def _used(self, conn: Any, meter: str, identity: str, window_s: int) -> tuple[int, int]:
        row = conn.execute(
            "SELECT COALESCE(SUM(calls), 0), COALESCE(SUM(questions), 0) FROM budget_charges "
            "WHERE meter = %s AND identity = %s AND at > now() - make_interval(secs => %s)",
            (meter, identity, window_s),
        ).fetchone()
        return int(row[0]), int(row[1])

    def charge(self, meter: str, identity: str, calls: int, questions: int, window_s: int,
               allowed: Any) -> None:
        """Count a charge, or raise what ``allowed(calls_used, questions_used)`` raises when it would exceed the budget."""
        import psycopg

        identity = identity.lower()
        with self._lock:
            try:
                conn = self._db()
                with conn.transaction():
                    conn.execute("SELECT pg_advisory_xact_lock(%s, hashtext(%s))", (BUDGET_LOCK_CLASS, f"{meter}:{identity}"))
                    allowed(*self._used(conn, meter, identity, window_s))
                    conn.execute("INSERT INTO budget_charges (meter, identity, calls, questions) VALUES (%s, %s, %s, %s)",
                                 (meter, identity, calls, questions))
                self._charges += 1
                if self._charges % 500 == 1:
                    conn.execute("DELETE FROM budget_charges WHERE at < now() - make_interval(secs => %s)",
                                 (window_s + 86_400,))
            except psycopg.Error as exc:
                raise StoreError(f"budget database error: {type(exc).__name__}") from exc

    def used(self, meter: str, identity: str, window_s: int) -> tuple[int, int]:
        import psycopg

        with self._lock:
            try:
                return self._used(self._db(), meter, identity.lower(), window_s)
            except psycopg.Error as exc:
                raise StoreError(f"budget database error: {type(exc).__name__}") from exc


def open_store(kind: str | None, path: str | None) -> FileStore | PostgresStore:
    """The store AOA_LEDGER_STORE names. ``path`` is the file ledger (imported by Postgres once)."""
    if (kind or "file").lower() == "postgres":
        return PostgresStore.from_env(import_from=path)
    return FileStore(path)

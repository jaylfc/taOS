from __future__ import annotations

import asyncio
import logging
import sqlite3
import weakref
from enum import Enum
from pathlib import Path

logger = logging.getLogger(__name__)

# Every BaseStore that successfully opens a connection registers itself here so
# the controller shutdown backstop can close them all, including stores that
# were never attached to app.state. WeakSet lets short-lived stores drop out
# once they are garbage collected; close() is idempotent so a store that was
# already closed is a harmless no-op here.
_REGISTERED_STORES: "weakref.WeakSet[BaseStore]" = weakref.WeakSet()


def open_stores() -> list["BaseStore"]:
    """Snapshot of every BaseStore that opened a connection and has not been
    garbage collected. Used by the lifespan shutdown backstop."""
    return list(_REGISTERED_STORES)


class Engine(Enum):
    """Database engine selection."""
    SQLITE = "sqlite"
    POSTGRES = "postgres"


class PendingCapExceeded(Exception):
    """A store refused an insert because a per-key pending cap is already full.

    Raised by a ``create()`` that enforces the cap INSIDE its INSERT statement
    rather than leaving the caller to count first.  A count-then-insert cap is
    bypassable by exactly the traffic caps exist to stop: every request in a
    concurrent burst reads the same pre-insert count, every one of them passes
    the check, and every one of them inserts.

    ``pending`` is read back after the refusal, so it is a description for the
    error message, not the value the decision was made on -- that comparison
    happened atomically in SQL.  Routes map this to 429.
    """

    def __init__(self, *, key: str, cap: int, pending: int):
        self.key = key
        self.cap = cap
        self.pending = pending
        super().__init__(f"{pending} pending at cap {cap} for {key!r}")


class BaseStore:
    """Base class for all SQLite-backed stores.

    Subclasses set ``SCHEMA`` (applied once on first open) and may set
    ``MIGRATIONS`` to a list of ``(version, sql_or_callable)`` pairs that
    will be tracked and applied in order by the migration runner.

    WARNING: init order is SCHEMA -> MIGRATIONS -> _post_init.  Never
    reference a column inside SCHEMA that is introduced by a migration —
    the SCHEMA executescript runs first and will crash on any existing
    database that lacks the column.  This applies to CREATE INDEX too:
    any CREATE INDEX in SCHEMA that references a column added by _post_init
    will brick boot on existing databases — the column won't exist yet when
    the index is created.  The fix is to move such indexes into _post_init
    after the ALTER TABLE that introduces the column.

    The migration runner uses baseline-at-latest semantics: pre-existing
    databases are stamped at the latest version without executing any SQL,
    so retrofit migrations are silently skipped.  Use a guarded _post_init
    coroutine (PRAGMA table_info check + ALTER TABLE only when absent) for
    columns added after initial release.  See db_migrations.py module
    docstring and tests/test_store_upgrades.py for the regression gate.
    """
    SCHEMA: str = ""
    # List of (version: int, sql_or_callable) pairs. See db_migrations.py.
    MIGRATIONS: list = []
    # Database engine: SQLITE (default) or POSTGRES
    ENGINE: Engine = Engine.SQLITE
    # Open the sqlite connection in autocommit mode (isolation_level=None), so
    # the driver never opens an implicit transaction that an error path could
    # leave dangling on the connection.  A store that sets this MUST wrap every
    # multi-statement write in an explicit transaction -- see
    # tinyagentos/projects/tx.py, which does exactly that for the eight stores
    # sharing projects.db.
    AUTOCOMMIT: bool = False

    def __init__(self, db_path: Path, engine: Engine | None = None):
        self.db_path = db_path
        self.engine = engine if engine is not None else self.ENGINE
        self._db = None
        # Serialises the explicit BEGIN IMMEDIATE transactions of this store on
        # its single connection: a sqlite connection can only be inside one
        # transaction at a time, so two coroutines writing through the same
        # store must queue rather than hit "cannot start a transaction within a
        # transaction" (same rule as tinyagentos/projects/tx.py).
        self._tx_lock = asyncio.Lock()
        try:
            from tinyagentos.store_lifecycle import get_current_store_registry

            _reg = get_current_store_registry()
            if _reg is not None:
                _reg.register(self)
        except Exception:  # noqa: BLE001
            pass

    async def init(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

        if self.engine == Engine.POSTGRES:
            await self._init_postgres()
        else:
            await self._init_sqlite()

    async def _init_sqlite(self) -> None:
        import aiosqlite

        from tinyagentos.data_permissions import create_private
        from tinyagentos.db_migrations import apply_wal_pragmas_async, run_migrations_async

        create_private(self.db_path)
        connect_kwargs = {"isolation_level": None} if self.AUTOCOMMIT else {}
        self._db = await aiosqlite.connect(str(self.db_path), **connect_kwargs)
        _REGISTERED_STORES.add(self)
        await apply_wal_pragmas_async(self._db)
        if self.SCHEMA:
            await self._db.executescript(self.SCHEMA)
            await self._db.commit()
        if self.MIGRATIONS:
            await run_migrations_async(self._db, self.MIGRATIONS,
                                       namespace=self.__class__.__name__)
        await self._post_init()

    async def _init_postgres(self) -> None:
        raise NotImplementedError("Postgres engine not yet implemented")

    async def _post_init(self) -> None:
        """Override in subclasses for seeding data after schema creation."""
        pass

    async def close(self) -> None:
        if self._db:
            await self._db.close()
            self._db = None
        try:
            from tinyagentos.store_lifecycle import get_current_store_registry

            _reg = get_current_store_registry()
            if _reg is not None and self in getattr(_reg, "_stores", []):
                _reg._stores.remove(self)
        except Exception:  # noqa: BLE001
            pass
        try:
            _REGISTERED_STORES.discard(self)
        except Exception:  # noqa: BLE001
            pass

    async def _immediate_write(self, work, *, what: str, attempts: int = 5):
        """Run *work* inside an explicit ``BEGIN IMMEDIATE`` transaction.

        The driver's implicit DEFERRED transaction takes a read snapshot first
        and upgrades to a write later; when another connection committed in
        between, SQLite refuses the upgrade at once with ``SQLITE_BUSY`` --
        ``PRAGMA busy_timeout`` does NOT retry that refusal (see
        ``tinyagentos/projects/tx.py``).  ``BEGIN IMMEDIATE`` takes the write
        lock up front, so the wait happens where the busy handler applies.
        On any failure the transaction is rolled back, so the connection never
        keeps an open transaction the way the projects.db wedge did.

        ``work`` is a zero-argument coroutine performing the writes on
        ``self._db`` (execute/commit included); it must not call
        ``self._db.commit()`` outside its own scope.  A ``database is locked``
        error is retried with bounded exponential backoff and logged; any other
        error is logged and re-raised.  Returns whatever *work* returns.
        """
        last_exc: sqlite3.Error | None = None
        assert self._db is not None, f"{what}: store not initialised"
        # One transaction per connection at a time: queue behind any other
        # writer on this store instead of nesting BEGIN IMMEDIATE.
        async with self._tx_lock:
            for attempt in range(attempts):
                try:
                    begin = asyncio.ensure_future(self._db.execute("BEGIN IMMEDIATE"))
                    try:
                        await asyncio.shield(begin)
                    except asyncio.CancelledError:
                        # The statement still runs. Wait for its answer: a
                        # transaction it opened is undone, or the connection
                        # stays in it for good; when it failed, the open
                        # transaction is another writer's and is left alone.
                        while not begin.done():
                            try:
                                await asyncio.wait({begin})
                            except asyncio.CancelledError:
                                continue
                        if not begin.cancelled() and begin.exception() is None:
                            await self._rollback_safe(what)
                        raise
                    try:
                        result = await work()
                        await self._db.commit()
                        return result
                    except BaseException:
                        await self._rollback_safe(what)
                        raise
                except sqlite3.OperationalError as exc:
                    if "database is locked" not in str(exc):
                        logger.error("%s write failed: %s", what, exc, exc_info=True)
                        raise
                    last_exc = exc
                    if attempt < attempts - 1:
                        await asyncio.sleep(0.05 * (2 ** attempt))
        logger.error(
            "%s write still locked after %d attempts: %s",
            what, attempts, last_exc,
        )
        assert last_exc is not None
        raise last_exc

    async def _rollback_safe(self, what: str) -> None:
        """Roll back the open transaction, never masking the original error."""
        assert self._db is not None, f"{what}: store not initialised"
        try:
            await self._db.rollback()
        except Exception:  # pragma: no cover - rollback must not mask
            logger.error("%s: rollback failed", what, exc_info=True)

    async def _insert_with_retry(
        self,
        sql: str,
        params: tuple,
        id_index: int,
        new_id_fn,
        max_attempts: int = 5,
    ) -> str:
        params_list = list(params)
        for attempt in range(max_attempts):
            try:
                await self._db.execute(sql, params_list)
                return params_list[id_index]
            except sqlite3.IntegrityError as exc:
                msg = str(exc)
                # Only retry on UNIQUE constraint failures against the id
                # column (the column we can regenerate via new_id_fn).  A
                # collision on any other UNIQUE index (e.g. a compound key
                # on non-id columns) cannot be resolved by retrying with a
                # new id, so those IntegrityErrors propagate unchanged.
                if (
                    "UNIQUE constraint failed:" in msg
                    # The sqlite3 error message appends the column name;
                    # ".id" catches every PRIMARY KEY / UNIQUE index whose
                    # name ends in ".id".  This is deliberate: loosening
                    # it would retry collisions we cannot fix, silently
                    # masking data-integrity bugs.
                    and msg.rstrip().endswith(".id")
                ):
                    params_list[id_index] = new_id_fn()
                    continue
                raise
        raise sqlite3.IntegrityError("unique id collision after max retries")


try:
    from tinyagentos.store_lifecycle import StoreRegistry as StoreRegistry
except Exception:  # noqa: BLE001
    pass

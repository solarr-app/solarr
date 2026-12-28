"""One database transaction per host write.

``WriteCoordinator.run`` opens a write scope for the calling thread. Every store
session opened inside it (``store_session``) binds to the scope's one connection
per engine, each as a SAVEPOINT, so a store call that fails undoes only its own
statements, as when it had its own transaction, while the writes of the whole
operation commit or roll back together.

The scope's transaction starts at its first write. Until then store
calls run on the scope's connection with pysqlite's lazy transaction control:
each read sees the latest commit and holds no lock, and the first INSERT,
UPDATE or DELETE opens a deferred transaction with no read snapshot behind it,
so it waits ``busy_timeout`` for SQLite's write lock instead of failing with
``SQLITE_BUSY_SNAPSHOT``. A run that only reads never takes the write lock, so
writers outside the coordinator (provider back-off, the CLI) are not held by
it. A store call before the first write joins without a SAVEPOINT: if it
fails, rolling back the whole transaction undoes only its own statements,
since nothing earlier was written. pysqlite begins only before a statement
that starts with INSERT, UPDATE, DELETE or REPLACE: a write spelled otherwise
(a ``WITH`` prefix, DDL) would commit on its own before the first write.

``commit_pending`` commits the scope so far. It runs before every irreversible
filesystem effect, so a database write that precedes a file placement or unlink
is durable before it, as it was when each store committed alone, and no
transaction stays open across a slow copy. Callbacks registered with
``after_commit`` (event delivery) run once what they describe is committed and
are dropped when it rolls back.
"""

from __future__ import annotations

from collections.abc import Callable, Generator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import override

from sqlalchemy import Connection, Engine, event
from sqlalchemy.orm import Session


class LostTransactionError(RuntimeError):
    """SQLite ended a host write's transaction under it; its writes are gone."""


def _driver_in_transaction(connection: Connection) -> bool:
    """Whether SQLite itself has the transaction open.

    SQLAlchemy's own flag stays set when a failed ``BEGIN`` or an error SQLite
    answers by rolling back (``SQLITE_FULL``, ``IOERR``) ends the transaction,
    and every later SAVEPOINT would then commit on its own release.
    """

    return bool(getattr(connection.connection.driver_connection, "in_transaction", False))


class _FirstWriteSession(Session):
    """A store call before its scope's first write, joined without a SAVEPOINT.

    Closed with its work uncommitted, it rolls the scope's transaction back, as
    a SAVEPOINT session undoes its own statements: nothing precedes them.
    """

    def __init__(self, connection: Connection, release: Callable[[], None]) -> None:
        super().__init__(connection, join_transaction_mode="rollback_only")
        self._release = release

    @override
    def close(self) -> None:
        try:
            if self.in_transaction():
                self.rollback()
        finally:
            self._release()
            super().close()


class _Scope:
    def __init__(self, before_commit: Callable[[], None] | None = None) -> None:
        # Keyed by database: two engines over one file must share the scope's
        # connection, or the second's write waits on the first's lock.
        self.connections: dict[str, Connection] = {}
        #: Databases this scope has written to since its last commit.
        self.open: set[str] = set()
        self.callbacks: list[Callable[[], None]] = []
        #: Databases with a store call open before their first write.
        self.first_calls: set[str] = set()
        self._before_commit = before_commit
        self._running_before_commit = False

    def connection(self, engine: Engine) -> Connection:
        key = _database(engine)
        connection = self.connections.get(key)
        if connection is None:
            connection = engine.connect()
            self.connections[key] = connection
            self._track(key, connection)
        if key in self.open and not _driver_in_transaction(connection):
            raise LostTransactionError(
                "the database rolled this write back; nothing of it was stored"
            )
        return connection

    def _track(self, key: str, connection: Connection) -> None:
        """Mark ``key`` written once SQLite opens its transaction.

        Marked at the statement, not at the next store call, so a loss SQLite
        causes inside the first writing call is still detected. A rollback
        SQLAlchemy issues itself clears the mark; one SQLite makes alone
        does not, and the next store call or commit reports it.
        """

        def executed(conn: Connection, *_args: object) -> None:
            if _driver_in_transaction(conn):
                self.open.add(key)

        def rolled_back(_conn: Connection) -> None:
            self.open.discard(key)

        event.listen(connection, "after_cursor_execute", executed)
        event.listen(connection, "rollback", rolled_back)

    def session(self, engine: Engine) -> Session:
        key = _database(engine)
        connection = self.connection(engine)
        if not self.holds(engine) and key in self.first_calls:
            # A store call nested in one that has not written yet. Its own
            # rollback or close would end the outer call's transaction under
            # it, so the write lock is taken now and it joins as a SAVEPOINT.
            # The outer call's reads ran unlocked: no snapshot precedes this.
            # The lock then lasts to the run's next checkpoint or end even if
            # neither call writes; the one such caller writes right after.
            connection.exec_driver_sql("BEGIN IMMEDIATE")
        if self.holds(engine):
            return Session(connection, join_transaction_mode="create_savepoint")
        if not connection.in_transaction():
            # Emits nothing: pysqlite begins before the first DML statement.
            connection.begin()
        # No SAVEPOINT: one would open a read snapshot before the first write.
        # Nothing precedes this call's writes, so a failure may roll back all.
        self.first_calls.add(key)
        return _FirstWriteSession(connection, lambda: self.first_calls.discard(key))

    def holds(self, engine: Engine) -> bool:
        return _database(engine) in self.open

    def commit(self) -> None:
        if self.open and self._before_commit is not None and not self._running_before_commit:
            self._running_before_commit = True
            try:
                self._before_commit()
            finally:
                self._running_before_commit = False
        for key, connection in sorted(self.connections.items()):
            if key in self.open and not _driver_in_transaction(connection):
                raise LostTransactionError(
                    "the database rolled this write back; nothing of it was stored"
                )
            if connection.in_transaction():
                connection.commit()
        self.open.clear()
        callbacks = self.callbacks
        self.callbacks = []
        # Delivered outside the scope: a subscriber's reads must not reopen the
        # write lock before the effect a checkpoint precedes, and its writes
        # are its own, not part of a write that may still roll back.
        token = _scope.set(None)
        try:
            for callback in callbacks:
                callback()
        finally:
            _scope.reset(token)

    def close(self, *, commit: bool) -> None:
        try:
            if commit:
                self.commit()
        finally:
            self.callbacks.clear()
            self.open.clear()
            self.first_calls.clear()
            for connection in self.connections.values():
                try:
                    if connection.in_transaction():
                        connection.rollback()
                finally:
                    connection.close()
            self.connections.clear()


def _database(engine: Engine) -> str:
    return engine.url.render_as_string(hide_password=False)


_scope: ContextVar[_Scope | None] = ContextVar("solarr_write_scope", default=None)


@contextmanager
def write_scope(*, before_commit: Callable[[], None] | None = None) -> Generator[None]:
    """One transaction for everything stored until the block ends.

    A nested scope joins the outer one. The outermost commits when the block
    returns and rolls back when it raises. ``before_commit``, when supplied on
    the outermost scope, runs inside the same transaction right before commit
    whenever the scope has written to at least one database.
    """

    if _scope.get() is not None:
        yield
        return
    scope = _Scope(before_commit=before_commit)
    token = _scope.set(scope)
    committed = False
    try:
        yield
        committed = True
    finally:
        try:
            if committed:
                scope.commit()
        finally:
            _scope.reset(token)
            scope.close(commit=False)


def store_session(engine: Engine) -> Session:
    """A session for one store call: inside a write scope, a SAVEPOINT of it."""

    scope = _scope.get()
    if scope is None:
        return Session(engine)
    return scope.session(engine)


def in_write_scope() -> bool:
    """Whether this thread is inside a write scope."""

    return _scope.get() is not None


def scope_connection(engine: Engine) -> Connection | None:
    """The current write scope's connection to ``engine``, if one is open."""

    scope = _scope.get()
    return None if scope is None else scope.connection(engine)


def holds_uncommitted(engine: Engine) -> bool:
    """Whether this thread's write scope has an open transaction on ``engine``.

    A value read through it may reflect writes that are later rolled back, so
    it must not be kept under the change counter it was read at.
    """

    scope = _scope.get()
    return scope is not None and scope.holds(engine)


def acquire_write_lock(session: Session) -> None:
    """Acquire SQLite's write lock before reading so checks and writes share one snapshot."""

    connection = session.connection()
    if not _driver_in_transaction(connection):
        connection.exec_driver_sql("BEGIN IMMEDIATE")


def commit_pending() -> None:
    """Commit the current write scope so far; nothing outside one."""

    scope = _scope.get()
    if scope is not None:
        scope.commit()


def after_commit(callback: Callable[[], None]) -> bool:
    """Queue ``callback`` for the current scope's next commit.

    Returns False outside a write scope, where the caller runs it now.
    """

    scope = _scope.get()
    if scope is None:
        return False
    scope.callbacks.append(callback)
    return True

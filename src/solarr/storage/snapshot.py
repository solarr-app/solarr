"""One WAL snapshot for a read that spans several statements."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from solarr.transaction import holds_uncommitted, scope_connection


@contextmanager
def read_snapshot(engine: Engine) -> Generator[Session]:
    """A session whose every SELECT sees the same committed state, and no write.

    pysqlite emits ``BEGIN`` only before DML, so a reader's statements each see
    the latest commit and a write landing between them yields a mixed value.
    An explicit deferred ``BEGIN`` pins one WAL snapshot at the first SELECT.

    The snapshot ends when the block does: an open read transaction holds back
    WAL checkpointing, so callers read and return. ``query_only`` refuses every
    write, because a snapshot that later writes after another writer committed
    fails at once with ``SQLITE_BUSY_SNAPSHOT``, ignoring ``busy_timeout``.
    That is also why this is not an engine-wide ``BEGIN``: read-then-write
    sessions keep pysqlite's lazy write transaction.

    It relies on pysqlite's legacy (non-autocommit) transaction control, the
    engine's default: an explicit ``BEGIN`` is honoured and nothing commits
    behind it. Do not catch a statement error and keep reading inside the
    block; SQLite may have rolled the transaction back, and later statements
    would run outside any snapshot.

    Inside a host write that has stored something the read joins that
    write's transaction, which is already one snapshot and holds the write
    lock, so the operation reads its own uncommitted writes.
    """

    if holds_uncommitted(engine):
        connection = scope_connection(engine)
        assert connection is not None
        with Session(connection, join_transaction_mode="create_savepoint") as session:
            yield session
        return
    with engine.connect() as connection:
        connection.exec_driver_sql("PRAGMA query_only = ON")
        try:
            connection.exec_driver_sql("BEGIN")
            with Session(connection) as session:
                yield session
        finally:
            try:
                connection.rollback()
                connection.exec_driver_sql("PRAGMA query_only = OFF")
            except BaseException:
                # A connection that could not be reset must not go back to
                # the pool read-only or mid-transaction; discard it.
                connection.invalidate()
                raise

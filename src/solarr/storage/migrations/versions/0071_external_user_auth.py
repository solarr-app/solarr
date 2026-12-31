"""Allow non-admin accounts to authenticate through a media server (ADR-0101).

Rebuilds ``users`` so ``password_hash`` is nullable and adds
``auth_server_key`` and ``external_user_id`` with a CHECK constraint enforcing
exactly one auth source (and no external admins) plus a partial unique index on
``(auth_server_key, external_user_id)``.

Revision ID: 0071_external_user_auth
Revises: 0070_request_cancellation
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0071_external_user_auth"
down_revision: str | None = "0070_request_cancellation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "users"
_REBUILD = "users_new"
_EXTERNAL_INDEX = "uq_users_external_identity"
_AUTH_CHECK = (
    "(password_hash IS NOT NULL AND auth_server_key IS NULL AND external_user_id IS NULL) "
    "OR (password_hash IS NULL AND auth_server_key IS NOT NULL "
    "AND external_user_id IS NOT NULL AND role != 'admin')"
)


def _has_auth_check(connection: sa.Connection) -> bool:
    ddl = connection.execute(
        sa.text("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = :name"),
        {"name": _TABLE},
    ).scalar_one_or_none()
    return isinstance(ddl, str) and "ck_users_auth_source" in ddl


def _create_upgraded_table(name: str) -> None:
    op.create_table(
        name,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("username_key", sa.String(), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(), nullable=True),
        sa.Column("auth_server_key", sa.String(), nullable=True),
        sa.Column("external_user_id", sa.String(), nullable=True),
        sa.Column("role", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(_AUTH_CHECK, name="ck_users_auth_source"),
    )


def _create_original_table(name: str) -> None:
    op.create_table(
        name,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("username_key", sa.String(), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(), nullable=False),
        sa.Column("role", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )


def upgrade() -> None:
    connection = op.get_bind()
    inspector = sa.inspect(connection)
    tables = set(inspector.get_table_names())

    # Recover cleanly from an interrupted earlier run (SQLite commits DDL on its own).
    if _REBUILD in tables:
        if _TABLE in tables:
            op.drop_table(_REBUILD)
        else:
            op.rename_table(_REBUILD, _TABLE)
        inspector = sa.inspect(connection)

    columns = {column["name"] for column in inspector.get_columns(_TABLE)}
    needs_rebuild = (
        "auth_server_key" not in columns
        or "external_user_id" not in columns
        or not _has_auth_check(connection)
    )
    if needs_rebuild:
        _create_upgraded_table(_REBUILD)
        server_expr = "auth_server_key" if "auth_server_key" in columns else "NULL"
        ext_id_expr = "external_user_id" if "external_user_id" in columns else "NULL"
        connection.execute(
            sa.text(
                f"INSERT INTO {_REBUILD} ("
                "id, username, username_key, password_hash, auth_server_key, "
                "external_user_id, role, created_at, updated_at"
                ") SELECT "
                f"id, username, username_key, password_hash, {server_expr}, "
                f"{ext_id_expr}, role, created_at, updated_at "
                f"FROM {_TABLE}"
            )
        )
        op.drop_table(_TABLE)
        op.rename_table(_REBUILD, _TABLE)

    connection.execute(sa.text(f"DROP INDEX IF EXISTS {_EXTERNAL_INDEX}"))
    op.create_index(
        _EXTERNAL_INDEX,
        _TABLE,
        ["auth_server_key", "external_user_id"],
        unique=True,
        sqlite_where=sa.text("auth_server_key IS NOT NULL"),
        if_not_exists=True,
    )


def downgrade() -> None:
    connection = op.get_bind()
    inspector = sa.inspect(connection)
    columns = {column["name"] for column in inspector.get_columns(_TABLE)}
    connection.execute(sa.text(f"DROP INDEX IF EXISTS {_EXTERNAL_INDEX}"))
    if "auth_server_key" not in columns and "external_user_id" not in columns:
        return
    # External accounts have no local password hash, so they cannot exist in the older schema.
    tables = set(inspector.get_table_names())
    for child in ("user_sessions", "user_interface_preferences", "request_allowances", "requests"):
        if child in tables:
            connection.execute(
                sa.text(
                    f"DELETE FROM {child} "
                    f"WHERE user_id IN (SELECT id FROM {_TABLE} WHERE password_hash IS NULL)"
                )
            )
    connection.execute(sa.text(f"DELETE FROM {_TABLE} WHERE password_hash IS NULL"))
    _create_original_table(_REBUILD)
    connection.execute(
        sa.text(
            f"INSERT INTO {_REBUILD} ("
            "id, username, username_key, password_hash, role, created_at, updated_at"
            ") SELECT "
            "id, username, username_key, password_hash, role, created_at, updated_at "
            f"FROM {_TABLE}"
        )
    )
    op.drop_table(_TABLE)
    op.rename_table(_REBUILD, _TABLE)

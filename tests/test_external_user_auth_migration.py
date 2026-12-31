"""Migration 0071_external_user_auth upgrade, constraint, restart, and downgrade tests."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config

import solarr.storage.database as db_mod


def _config(database: Path) -> Config:
    config = Config()
    config.set_main_option("script_location", str(Path(db_mod.__file__).with_name("migrations")))
    config.set_main_option("sqlalchemy.url", f"sqlite+pysqlite:///{database.resolve()}")
    return config


def test_migration_0071_preserves_child_rows_and_enforces_invariants(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    cfg = _config(database)
    command.upgrade(cfg, "0070_request_cancellation")

    with sqlite3.connect(database) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute(
            "INSERT INTO users (id, username, username_key, password_hash, role, created_at, updated_at) "
            "VALUES (7, 'Admin', 'admin', 'scrypt$hash', 'admin', '2026-01-01', '2026-01-01')"
        )
        conn.execute(
            "INSERT INTO user_sessions (token_digest, user_id, created_at, last_used_at) "
            "VALUES ('tok-1', 7, '2026-01-01', '2026-01-01')"
        )
        conn.execute(
            "INSERT INTO user_interface_preferences (user_id, document, updated_at) "
            "VALUES (7, '{}', '2026-01-01')"
        )
        conn.execute(
            "INSERT INTO request_allowances (user_id, kind, allowed, weekly_limit) "
            "VALUES (7, 'movie', 1, 5)"
        )
        conn.execute(
            "INSERT INTO requests (user_id, owner, target_key, kind, identifiers, title, part, requested_at) "
            "VALUES (7, 'movie', 'arrival', 'movie', '[]', 'Arrival', '', '2026-01-01')"
        )
        conn.commit()

    command.upgrade(cfg, "0071_external_user_auth")

    with sqlite3.connect(database) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        assert conn.execute(
            "SELECT id, username, password_hash, auth_server_key, external_user_id, role FROM users"
        ).fetchall() == [(7, "Admin", "scrypt$hash", None, None, "admin")]
        assert conn.execute("SELECT user_id FROM user_sessions").fetchall() == [(7,)]
        assert conn.execute("SELECT user_id FROM user_interface_preferences").fetchall() == [(7,)]
        assert conn.execute("SELECT user_id FROM request_allowances").fetchall() == [(7,)]
        assert conn.execute("SELECT user_id FROM requests").fetchall() == [(7,)]

        # Valid external account with child rows succeeds.
        cursor = conn.execute(
            "INSERT INTO users (username, username_key, password_hash, auth_server_key, external_user_id, role, created_at, updated_at) "
            "VALUES ('Alice', 'alice', NULL, 'jf', 'jf-1', 'requester', '2026-01-01', '2026-01-01')"
        )
        alice_id = cursor.lastrowid
        conn.execute(
            "INSERT INTO user_sessions (token_digest, user_id, created_at, last_used_at) "
            "VALUES ('tok-alice', ?, '2026-01-01', '2026-01-01')",
            (alice_id,),
        )
        conn.execute(
            "INSERT INTO requests (user_id, owner, target_key, kind, identifiers, title, part, requested_at) "
            "VALUES (?, 'movie', 'dune', 'movie', '[]', 'Dune', '', '2026-01-01')",
            (alice_id,),
        )

        # Duplicate external identity is rejected.
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO users (username, username_key, password_hash, auth_server_key, external_user_id, role, created_at, updated_at) "
                "VALUES ('Alice2', 'alice2', NULL, 'jf', 'jf-1', 'viewer', '2026-01-01', '2026-01-01')"
            )

        # External admin is forbidden by CHECK constraint.
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO users (username, username_key, password_hash, auth_server_key, external_user_id, role, created_at, updated_at) "
                "VALUES ('Evil', 'evil', NULL, 'jf', 'jf-2', 'admin', '2026-01-01', '2026-01-01')"
            )

        # Both local hash and external identity is forbidden.
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO users (username, username_key, password_hash, auth_server_key, external_user_id, role, created_at, updated_at) "
                "VALUES ('Both', 'both', 'scrypt$h', 'jf', 'jf-3', 'viewer', '2026-01-01', '2026-01-01')"
            )

        # Neither local hash nor external identity is forbidden.
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO users (username, username_key, password_hash, auth_server_key, external_user_id, role, created_at, updated_at) "
                "VALUES ('None', 'none', NULL, NULL, NULL, 'viewer', '2026-01-01', '2026-01-01')"
            )

    # Downgrade drops external rows and their dependent rows, and restores NOT NULL password_hash.
    command.downgrade(cfg, "0070_request_cancellation")
    with sqlite3.connect(database) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        assert conn.execute("SELECT id, username, password_hash FROM users").fetchall() == [
            (7, "Admin", "scrypt$hash")
        ]
        assert conn.execute("SELECT user_id FROM user_sessions").fetchall() == [(7,)]
        assert conn.execute("SELECT user_id FROM requests").fetchall() == [(7,)]
        cols = {row[1]: row[3] for row in conn.execute("PRAGMA table_info('users')")}
        assert "auth_server_key" not in cols
        assert cols["password_hash"] == 1  # NOT NULL

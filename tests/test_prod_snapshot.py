"""The production snapshot scrubber keeps the library and drops the credentials."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from tools import prod_snapshot

from solarr.storage.database import migrate


def _seed(database: Path) -> None:
    migrate(database)
    with sqlite3.connect(database) as connection:
        connection.execute(
            "INSERT INTO library_targets (id, owner, target_key) VALUES (1, 'movie', 'arrival')"
        )
        connection.execute(
            "INSERT INTO plugin_instances (instance_key, kind, name, plugin_id,"
            " config_schema_version, configuration_json, enabled)"
            " VALUES ('indexer-1', 'indexer', 'Indexer', 'newznab', 1, ?, 1)",
            (json.dumps({"url": "https://indexer.invalid", "api_key": "PLUGIN-SECRET-1"}),),
        )
        # The settings kept from before a plugin changed them hold secrets too.
        connection.execute(
            "INSERT INTO plugin_configuration_history (instance_id, plugin_id,"
            " config_schema_version, configuration_json, saved_at)"
            " VALUES (1, 'newznab', 0, ?, '2026-01-01')",
            (json.dumps({"address": "https://indexer.invalid", "api_key": "KEPT-SECRET-9"}),),
        )
        connection.execute(
            "INSERT INTO compat_indexer_resources (surface, remote_id, instance_key,"
            " document_json) VALUES ('sonarr', 1, 'indexer-1', ?)",
            (
                json.dumps(
                    {"fields": [{"name": "apiKey", "value": "COMPAT-SECRET-2"}], "name": "Idx"}
                ),
            ),
        )
        connection.execute(
            "INSERT INTO users (id, username, username_key, password_hash, role, created_at,"
            " updated_at) VALUES (1, 'admin', 'admin', 'HASH-SECRET-3', 'admin',"
            " '2026-01-01', '2026-01-01')"
        )
        connection.execute(
            "INSERT INTO users (id, username, username_key, password_hash, auth_server_key,"
            " external_user_id, role, created_at, updated_at)"
            " VALUES (2, 'alice', 'alice', NULL, 'jf', 'EXT-SECRET-10', 'requester',"
            " '2026-01-01', '2026-01-01')"
        )
        connection.execute(
            "INSERT INTO user_sessions (token_digest, user_id, created_at, last_used_at)"
            " VALUES ('SESSION-SECRET-4', 1, '2026-01-01', '2026-01-01')"
        )
        connection.execute(
            "INSERT INTO acquisitions (owner, target_key, state, query, message, profile_key,"
            " format_score, release_title, release_download_url)"
            " VALUES ('movie', 'arrival', 'failed', 'Arrival',"
            " 'GET https://indexer.invalid/api?t=search&apikey=PARAM-SECRET-5&q=Arrival',"
            " 'default', 0, 'Arrival.2016.1080p',"
            " 'https://tracker.invalid/download/1?passkey=DOWNLOAD-SECRET-6')"
        )
        # A passkey in the path, with the client's info hash beside it: the
        # passkey goes wherever it was copied, the hash is a library fact.
        connection.execute(
            "INSERT INTO acquisitions (owner, target_key, state, query, message, profile_key,"
            " format_score, release_title, release_download_url, handle)"
            " VALUES ('movie', 'arrival', 'grabbed', 'Arrival', 'grabbed', 'default', 0,"
            " 'Arrival.2016.2160p',"
            " 'https://tracker.invalid/rss/PATHPASSKEY0123456789/ABCDEF0123456789ABCD',"
            " 'abcdef0123456789abcd')"
        )
        connection.execute(
            "INSERT INTO acquisition_history (acquisition_id, state, message) VALUES (2,"
            " 'grabbed', 'sent PATHPASSKEY0123456789 for ABCDEF0123456789ABCD')"
        )
        # A copy of the download URL elsewhere, with credentials the URL's own
        # masking would not name: it must go too.
        connection.execute(
            "INSERT INTO acquisition_history (acquisition_id, state, message) VALUES (1, 'failed',"
            " 'client refused https://tracker.invalid/download/1?passkey=DOWNLOAD-SECRET-6"
            " and https://t.invalid/rss/0123456789abcdefABCDEF/feed?authkey=AUTH-SECRET-7"
            "&torrent_pass=TORRENT-SECRET-8')"
        )


def test_a_scrubbed_snapshot_keeps_the_library_and_no_credentials(tmp_path: Path) -> None:
    source = tmp_path / "source.db"
    _seed(source)
    scrubbed = tmp_path / "out" / "solarr.db"

    prod_snapshot.scrub(source, scrubbed)

    content = scrubbed.read_bytes()
    for secret in (
        "PLUGIN",
        "KEPT",
        "COMPAT",
        "HASH",
        "SESSION",
        "PARAM",
        "DOWNLOAD",
        "AUTH",
        "TORRENT",
        "EXT",
    ):
        assert f"{secret}-SECRET".encode() not in content
    with sqlite3.connect(scrubbed) as connection:
        assert connection.execute("SELECT owner, target_key FROM library_targets").fetchall() == [
            ("movie", "arrival")
        ]
        assert connection.execute(
            "SELECT configuration_json, enabled FROM plugin_instances"
        ).fetchall() == [("{}", 0)]
        assert connection.execute(
            "SELECT count(*) FROM plugin_configuration_history"
        ).fetchone() == (0,)
        assert connection.execute("SELECT count(*) FROM user_sessions").fetchone() == (0,)
        assert connection.execute(
            "SELECT id, password_hash, auth_server_key, external_user_id FROM users ORDER BY id"
        ).fetchall() == [
            (1, "!scrubbed", None, None),
            (2, None, "jf", "scrubbed-2"),
        ]
        message, url, title = connection.execute(
            "SELECT message, release_download_url, release_title FROM acquisitions WHERE id = 1"
        ).fetchone()
    assert message == "GET https://indexer.invalid/api?t=search&apikey=scrubbed&q=Arrival"
    assert url == "https://scrubbed.invalid/acquisition/1"
    assert title == "Arrival.2016.1080p"
    assert b"PATHPASSKEY0123456789" not in content
    with sqlite3.connect(scrubbed) as connection:
        assert connection.execute("SELECT handle FROM acquisitions WHERE id = 2").fetchone() == (
            "abcdef0123456789abcd",
        )
        assert connection.execute(
            "SELECT message FROM acquisition_history WHERE acquisition_id = 2"
        ).fetchone() == ("sent scrubbed for ABCDEF0123456789ABCD",)


def test_a_snapshot_that_still_holds_a_removed_value_is_refused(tmp_path: Path) -> None:
    """The byte check is the last line: a copy the replacement cannot reach fails.

    Copies in text columns are replaced; SQLite also stores text in a column
    declared otherwise, which only the byte check sees.
    """

    source = tmp_path / "source.db"
    _seed(source)
    with sqlite3.connect(source) as connection:
        connection.execute("UPDATE acquisitions SET format_score = 'PLUGIN-SECRET-1'")
    scrubbed = tmp_path / "out" / "solarr.db"

    with pytest.raises(SystemExit, match="scrub check failed"):
        prod_snapshot.scrub(source, scrubbed)
    assert not scrubbed.exists()


def test_a_snapshot_that_still_holds_kept_settings_is_refused(tmp_path: Path) -> None:
    source = tmp_path / "source.db"
    _seed(source)
    with sqlite3.connect(source) as connection:
        connection.execute("UPDATE acquisitions SET format_score = 'KEPT-SECRET-9'")
    scrubbed = tmp_path / "out" / "solarr.db"

    with pytest.raises(SystemExit, match="scrub check failed"):
        prod_snapshot.scrub(source, scrubbed)
    assert not scrubbed.exists()

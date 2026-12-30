"""Host subscriptions preserve credentials and filter before adapter delivery."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from solarr.api.app import create_app
from solarr.host import WriteCoordinator
from solarr.plugins.channel import ScriptedCall, ScriptedPluginChannel
from solarr.plugins.notifications import NotifierService
from solarr.plugins.registry import discover_notifiers
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.plugins import PluginInstance, PluginInstanceStore
from solarr_plugin_api import NotificationEvent
from tests.test_storage import _migrate_to


def test_upgrade_preserves_existing_notifier(tmp_path: Path) -> None:
    original = tmp_path / "old.db"
    _migrate_to(original, "0018_compat_tags")
    config = json.dumps({"url": "https://example.test", "secret": "private"})
    with sqlite3.connect(original) as connection:
        connection.execute(
            "INSERT INTO plugin_instances (instance_key,kind,name,plugin_id,config_schema_version,"
            "configuration_json,enabled,provenance) VALUES (?,?,?,?,?,?,?,?)",
            ("old", "notifier", "Old", "org.solarr.webhook", 1, config, 1, "legacy"),
        )
        copied = tmp_path / "copy.db"
    # Copy only after the original write commits.
    with sqlite3.connect(original) as connection, sqlite3.connect(copied) as backup:
        connection.backup(backup)
    migrate(copied)
    engine = create_library_engine(copied)
    stored = PluginInstanceStore(engine, kind="notifier").get("old")
    assert stored.notification_events is None
    assert stored.configuration == json.loads(config)
    assert (stored.key, stored.name, stored.enabled, stored.provenance) == (
        "old",
        "Old",
        True,
        "legacy",
    )
    engine.dispose()


def test_dispatch_selection_restart_and_invalid_writes(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    store = PluginInstanceStore(engine, kind="notifier")
    calls: list[str] = []

    def record(call: ScriptedCall) -> None:
        calls.append(call.generation.instance)

    def channel() -> ScriptedPluginChannel:
        scripted = ScriptedPluginChannel()
        scripted.scripts[("*", "notify")] = record
        return scripted

    service = NotifierService(discover_notifiers(), store, WriteCoordinator(), channel=channel())
    base = PluginInstance(
        None,
        "all",
        "All",
        "org.solarr.webhook",
        1,
        {"url": "https://example.test", "surface": "radarr"},
    )
    for key, selection, enabled in (
        ("all", None, True),
        ("selected", ("download.imported",), True),
        ("none", (), True),
        ("disabled", None, False),
    ):
        service.add(replace(base, key=key, notification_events=selection, enabled=enabled))
    assert service.broadcast(NotificationEvent("download.imported", datetime.now(UTC), None)) == (
        "all",
        "selected",
    )
    assert calls == ["all", "selected"]
    with pytest.raises(ValueError, match="unknown notification event"):
        service.replace(replace(base, notification_events=("unknown",)))
    assert store.get("all").notification_events is None
    service.replace(replace(base, notification_events=()))
    service.shutdown()
    service = NotifierService(discover_notifiers(), store, WriteCoordinator(), channel=channel())
    calls.clear()
    assert service.broadcast(NotificationEvent("download.imported", datetime.now(UTC), None)) == (
        "selected",
    )
    assert calls == ["selected"]
    service.shutdown()
    engine.dispose()


def test_native_subscription_write_semantics_and_secret_retention(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    headers = {"X-Api-Key": "api-secret"}
    body = {
        "key": "web",
        "name": "Web",
        "plugin_id": "org.solarr.webhook",
        "configuration": {"url": "https://example.test", "surface": "radarr", "secret": "private"},
    }
    with TestClient(create_app(database, "api-secret")) as client:
        created = client.post("/api/v1/notifiers", headers=headers, json=body)
        assert created.status_code == 200
        assert created.json()["notification_events"] is None
        retained = {
            **body,
            "configuration": {"url": "https://example.test", "surface": "radarr"},
            "retain_secret_fields": ["secret"],
        }
        selections: tuple[list[str] | None, ...] = ([], ["download.imported"], None, [])
        for selection in selections:
            saved = client.put(
                "/api/v1/notifiers/web",
                headers=headers,
                json={**retained, "notification_events": selection},
            )
            assert saved.status_code == 200, saved.text
            assert saved.json()["notification_events"] == selection
            assert saved.json()["configuration"]["secret"] == "********"
            assert "private" not in saved.text
        omitted = client.put("/api/v1/notifiers/web", headers=headers, json=retained)
        assert omitted.json()["notification_events"] == []
        rejected = client.put(
            "/api/v1/notifiers/web",
            headers=headers,
            json={**retained, "notification_events": ["typo"]},
        )
        assert rejected.status_code == 422
        invalid_kind = client.post(
            "/api/v1/indexers",
            headers=headers,
            json={**body, "key": "invalid", "notification_events": []},
        )
        assert invalid_kind.status_code == 422
    with TestClient(create_app(database, "api-secret")) as client:
        assert (
            client.get("/api/v1/notifiers/web", headers=headers).json()["notification_events"] == []
        )
    engine = create_library_engine(database)
    assert (
        PluginInstanceStore(engine, kind="notifier").get("web").configuration["secret"] == "private"
    )
    engine.dispose()

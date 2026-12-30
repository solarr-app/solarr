from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace as replace_instance
from datetime import UTC, datetime
from pathlib import Path
from threading import Event
from typing import Any, cast, override

import pytest
from fastapi.testclient import TestClient

from solarr.api.app import create_app
from solarr.api.kernel import Runtime
from solarr.plugins.channel import Generation, InProcessPluginChannel
from solarr.plugins.registry import HostPlugins
from solarr.policy.profiles import name_slug
from solarr.system.jobs import JobState
from solarr_plugin_api import NotificationEvent


def test_indexer_crud_redacts_the_stored_secret(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")

    with TestClient(app) as client:
        headers = {"X-Api-Key": "api-secret"}
        # The external package is separately exercised in the installed-artifact test;
        # this API test uses a built-in to cover persistence and secret projection.
        body = {
            "key": "local",
            "name": "Local",
            "plugin_id": "org.solarr.torznab",
            "configuration": {
                "url": "http://127.0.0.1:1",
                "api_key": "top-secret",
                "timeout": "0.01",
            },
        }
        created = client.post("/api/v1/indexers", headers=headers, json=body)
        listed = client.get("/api/v1/indexers", headers=headers)
        body["name"] = "Updated Local"
        updated = client.put("/api/v1/indexers/local", headers=headers, json=body)
        removed = client.delete("/api/v1/indexers/local", headers=headers)
        empty = client.get("/api/v1/indexers", headers=headers)

    assert created.status_code == 200
    assert created.json()["configuration"]["api_key"] == "********"
    assert "top-secret" not in listed.text
    assert updated.status_code == 200 and updated.json()["name"] == "Updated Local"
    assert removed.status_code == 200
    assert empty.json() == []


def test_native_plugin_edit_preserves_omitted_provenance(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")
    headers = {"X-Api-Key": "api-secret"}
    body = {
        "key": "local",
        "name": "Local",
        "plugin_id": "org.solarr.torznab",
        "configuration": {"url": "http://127.0.0.1:1", "api_key": "test-only"},
    }
    path = "/api/v1/indexers/local"
    with TestClient(app) as client:
        created = client.post(
            "/api/v1/indexers", headers=headers, json={**body, "provenance": "sonarr"}
        )
        assert created.status_code == 200
        # Web settings omit provenance when saving an existing instance.
        edit = {**body, "name": "Renamed"}
        assert client.put(path, headers=headers, json=edit).status_code == 200
        stored = client.get(path, headers=headers).json()
        assert stored["name"] == "Renamed"
        assert stored["provenance"] == "sonarr"

        for provenance in ("radarr", None):
            result = client.put(path, headers=headers, json={**edit, "provenance": provenance})
            assert result.status_code == 200
            assert client.get(path, headers=headers).json()["provenance"] == provenance


class ShutdownChannel(InProcessPluginChannel):
    def __init__(self) -> None:
        super().__init__()
        self.closed = Event()

    @override
    def shutdown(self) -> None:
        super().shutdown()
        self.closed.set()


def test_host_drains_jobs_before_closing_plugin_channel(tmp_path: Path) -> None:
    channel = ShutdownChannel()
    app = create_app(tmp_path / "library.db", "api-secret", plugins=HostPlugins(channel=channel))
    entered = Event()

    def operation() -> dict[str, object]:
        entered.set()
        assert not channel.closed.wait(1), "plugin channel closed while a job was running"
        return {}

    with TestClient(app):
        runtime = cast(Runtime, app.state.runtime)
        job = runtime.jobs.submit("shutdown-test", {}, operation)
        assert entered.wait(30)

    assert channel.closed.is_set()
    assert runtime.jobs.get(job.id or "").state is JobState.COMPLETED


class NotificationShutdownChannel(ShutdownChannel):
    def __init__(self) -> None:
        super().__init__()
        self.notification_started = Event()
        self.notification_completed = Event()
        self.notification_interrupted = Event()

    @override
    def call(
        self,
        generation: Generation,
        method: str,
        arguments: tuple[object, ...] = (),
        *,
        timeout: float | None = None,
        keywords: dict[str, object] | None = None,
        on_late: Callable[[object], None] | None = None,
    ) -> object:
        if method == "notify":
            self.notification_started.set()
            if self.closed.wait(0.25):
                self.notification_interrupted.set()
            else:
                self.notification_completed.set()
            return None
        return super().call(
            generation,
            method,
            arguments,
            timeout=timeout,
            keywords=keywords,
            on_late=on_late,
        )


def test_host_drains_notifications_before_closing_plugin_channel(tmp_path: Path) -> None:
    channel = NotificationShutdownChannel()
    app = create_app(tmp_path / "library.db", "api-secret", plugins=HostPlugins(channel=channel))
    headers = {"X-Api-Key": "api-secret"}
    body = {
        "key": "webhook",
        "name": "Webhook",
        "plugin_id": "org.solarr.webhook",
        "configuration": {"url": "https://example.test", "surface": "radarr"},
    }

    with TestClient(app) as client:
        assert client.post("/api/v1/notifiers", headers=headers, json=body).status_code == 200
        runtime = cast(Runtime, app.state.runtime)
        runtime.notifiers.dispatch(NotificationEvent("download.imported", datetime.now(UTC), None))
        assert channel.notification_started.wait(30)

    assert channel.notification_completed.is_set()
    assert not channel.notification_interrupted.is_set()
    assert channel.closed.is_set()


def test_host_closes_plugin_channel_if_startup_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    channel = ShutdownChannel()

    def fail_before_runtime(_redact: object) -> None:
        raise OSError("startup fault")

    # Inject a startup failure after the plugin services have been constructed.
    monkeypatch.setattr("solarr.api.services.DiagnosticLog", fail_before_runtime)
    app = create_app(tmp_path / "library.db", "api-secret", plugins=HostPlugins(channel=channel))
    with pytest.raises(OSError, match="startup fault"), TestClient(app):
        pytest.fail("startup should not succeed")
    assert channel.closed.is_set()


def test_a_provider_name_is_distinct_within_its_kind(tmp_path: Path) -> None:
    """Two indexers both called "Newznab" are rows nobody can tell apart.

    The rule is the one formats and profiles follow: case, padding and
    composition aside, within one kind. A duplicate stored before the rule (or
    by a compatibility surface) stays editable under its name; only a new
    clash or a rename into one is refused.
    """

    app = create_app(tmp_path / "library.db", "api-secret")
    headers = {"X-Api-Key": "api-secret"}
    indexer = {
        "name": "Newznab",
        "plugin_id": "org.solarr.torznab",
        "configuration": {"url": "http://127.0.0.1:1", "api_key": "secret", "timeout": "0.01"},
    }
    notifier = {
        "name": "Newznab",
        "plugin_id": "org.solarr.webhook",
        "configuration": {"url": "https://example.test", "surface": "radarr"},
    }
    with TestClient(app) as client:
        first = client.post("/api/v1/indexers", headers=headers, json=indexer)
        assert first.status_code == 200, first.text
        for name in ("Newznab", " NEWZNAB ", "Ｎｅｗｚｎａｂ"):
            twin = client.post("/api/v1/indexers", headers=headers, json={**indexer, "name": name})
            assert twin.status_code == 422
            # Structured, so the form can say it at the name field.
            assert twin.json()["detail"] == {
                "code": "name_taken",
                "name": name.strip(),
                "message": f"another indexer is already called {name.strip()!r}",
            }
        # Another kind is another list.
        assert client.post("/api/v1/notifiers", headers=headers, json=notifier).status_code == 200

        second = client.post(
            "/api/v1/indexers", headers=headers, json={**indexer, "name": "Newznab 2"}
        )
        assert second.status_code == 200
        key = second.json()["key"]
        onto = client.put(
            f"/api/v1/indexers/{key}",
            headers=headers,
            json={**indexer, "key": key, "name": "newznab"},
        )
        assert onto.status_code == 422
        assert onto.json()["detail"] == {
            "code": "name_taken",
            "name": "newznab",
            "message": "another indexer is already called 'newznab'",
        }
        recased = client.put(
            f"/api/v1/indexers/{key}",
            headers=headers,
            json={**indexer, "key": key, "name": "NEWZNAB 2"},
        )
        assert recased.status_code == 200

        # A duplicate the rule did not stop (the compatibility surfaces do not
        # apply it) is left alone, and stays editable under its own name.
        runtime: Any = cast(Any, client.app).state.runtime
        stored = runtime.indexers.get(first.json()["key"]).instance
        runtime.indexers.add(replace_instance(stored, id=None, key="legacy", provenance="sonarr:9"))
        kept = client.put(
            "/api/v1/indexers/legacy",
            headers=headers,
            json={**indexer, "key": "legacy", "enabled": False},
        )
        assert kept.status_code == 200, kept.text
        names = [row["name"] for row in client.get("/api/v1/indexers", headers=headers).json()]
        assert sorted(names) == ["NEWZNAB 2", "Newznab", "Newznab"]


def test_indexer_tag_scope_update_preserves_omission_and_validates_replacement(
    tmp_path: Path,
) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")
    headers = {"X-Api-Key": "api-secret"}
    body = {
        "key": "local",
        "name": "Local",
        "plugin_id": "org.solarr.torznab",
        "configuration": {
            "url": "http://127.0.0.1:1",
            "api_key": "top-secret",
            "timeout": "0.01",
        },
    }

    with TestClient(app) as client:
        tag_id = client.post("/api/v1/tags", headers=headers, json={"label": "Private"}).json()[
            "id"
        ]
        created = client.post(
            "/api/v1/indexers", headers=headers, json={**body, "tag_ids": [tag_id]}
        )
        omitted = client.put(
            "/api/v1/indexers/local", headers=headers, json={**body, "name": "Renamed"}
        )
        rejected = client.put(
            "/api/v1/indexers/local", headers=headers, json={**body, "tag_ids": [999999]}
        )
        unchanged = client.get("/api/v1/indexers/local", headers=headers)
        cleared = client.put(
            "/api/v1/indexers/local", headers=headers, json={**body, "tag_ids": []}
        )

    assert created.status_code == 200 and created.json()["tag_ids"] == [tag_id]
    assert omitted.status_code == 200 and omitted.json()["tag_ids"] == [tag_id]
    assert rejected.status_code == 404
    assert unchanged.json()["tag_ids"] == [tag_id]
    assert cleared.status_code == 200 and cleared.json()["tag_ids"] == []


def test_provider_update_and_test_retain_only_explicit_stored_secrets(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")
    headers = {"X-Api-Key": "api-secret"}
    created_body = {
        "key": "local",
        "name": "Local",
        "plugin_id": "org.solarr.torznab",
        "configuration": {
            "url": "http://127.0.0.1:1",
            "api_key": "top-secret",
            "timeout": "0.01",
        },
    }

    with TestClient(app) as client:
        created = client.post("/api/v1/indexers", headers=headers, json=created_body)
        updated = client.put(
            "/api/v1/indexers/local",
            headers=headers,
            json={
                **created_body,
                "name": "Retained Local",
                "configuration": {"url": "http://127.0.0.1:1"},
                "retain_secret_fields": ["api_key"],
            },
        )
        tested = client.post(
            "/api/v1/indexers/test",
            headers=headers,
            json={
                "plugin_id": "org.solarr.torznab",
                "configuration": {"url": "http://127.0.0.1:1", "timeout": "0.01"},
                "instance_key": "local",
                "retain_secret_fields": ["api_key"],
            },
        )
        invalid = client.put(
            "/api/v1/indexers/local",
            headers=headers,
            json={
                **created_body,
                "configuration": {"api_key": "replacement", "url": "http://127.0.0.1:1"},
                "retain_secret_fields": ["api_key"],
            },
        )
        redirected_body = {
            **created_body,
            "configuration": {"url": "http://127.0.0.1:2"},
            "retain_secret_fields": ["api_key"],
        }
        redirected_save = client.put(
            "/api/v1/indexers/local", headers=headers, json=redirected_body
        )
        redirected_test = client.post(
            "/api/v1/indexers/test",
            headers=headers,
            json={**redirected_body, "instance_key": "local"},
        )
        read_back = client.get("/api/v1/indexers/local", headers=headers)

    assert created.status_code == 200
    assert updated.status_code == 200
    assert updated.json()["name"] == "Retained Local"
    assert updated.json()["configuration"]["api_key"] == "********"
    assert "timeout" not in updated.json()["configuration"]
    assert tested.status_code == 200
    assert tested.json()["ok"] is False
    assert invalid.status_code == 422
    assert redirected_save.status_code == redirected_test.status_code == 422
    assert read_back.json()["configuration"]["url"] == "http://127.0.0.1:1"
    assert "top-secret" not in updated.text + tested.text + invalid.text + read_back.text
    assert read_back.json()["name"] == "Retained Local"


def test_provider_update_can_replace_or_clear_secrets_without_inheriting_omissions(
    tmp_path: Path,
) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")
    headers = {"X-Api-Key": "api-secret"}

    with TestClient(app) as client:
        created = client.post(
            "/api/v1/metadata-providers",
            headers=headers,
            json={
                "key": "tmdb",
                "name": "TMDB",
                "plugin_id": "org.solarr.tmdb",
                "configuration": {
                    "api_token": "old-token",
                    "base_url": "http://127.0.0.1:1",
                },
            },
        )
        missing = client.put(
            "/api/v1/metadata-providers/tmdb",
            headers=headers,
            json={
                "key": "tmdb",
                "name": "TMDB",
                "plugin_id": "org.solarr.tmdb",
                "configuration": {"base_url": "http://127.0.0.1:1"},
                "retain_secret_fields": ["api_key"],
            },
        )
        switched = client.put(
            "/api/v1/metadata-providers/tmdb",
            headers=headers,
            json={
                "key": "tmdb",
                "name": "TMDB key auth",
                "plugin_id": "org.solarr.tmdb",
                "configuration": {
                    "api_key": "new-key",
                    "base_url": "http://127.0.0.1:2",
                },
                "retain_secret_fields": [],
            },
        )

    assert created.status_code == 200
    assert missing.status_code == 422
    assert "stored secret is missing: api_key" in missing.text
    assert "old-token" not in missing.text
    assert switched.status_code == 200
    assert switched.json()["configuration"] == {
        "api_key": "********",
        "base_url": "http://127.0.0.1:2",
    }
    assert "api_token" not in switched.json()["configuration"]
    assert "old-token" not in switched.text
    assert "new-key" not in switched.text


def test_quality_profiles_are_managed_and_assigned_over_the_native_api(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")
    headers = {"X-Api-Key": "api-secret"}
    profile: dict[str, object] = {
        "key": "web",
        "name": "Web",
        "groups": [["webdl-720p", "webrip-720p"], ["webdl-1080p"]],
        "language": "english",
        "format_scores": {"hevc": 120},
        "min_format_score": 50,
        "cutoff": "webdl-720p",
        "cutoff_format_score": 25,
        "upgrade_allowed": False,
    }
    assignment = "/api/v1/quality-profile-assignments"
    with TestClient(app) as client:
        assert (
            client.post(
                "/api/v1/movies",
                headers=headers,
                json={
                    "key": "blade-runner",
                    "title": "Blade Runner",
                    "editions": [{"key": "default", "is_default": True}],
                },
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/api/v1/custom-formats",
                headers=headers,
                json={
                    "key": "hevc",
                    "name": "HEVC",
                    "specifications": [
                        {"kind": "release-title", "parameters": {"pattern": "x265"}}
                    ],
                },
            ).status_code
            == 201
        )
        definitions = client.get("/api/v1/quality-definitions", headers=headers)
        assert [item["id"] for item in definitions.json()][:2] == ["unknown", "workprint"]
        created = client.post("/api/v1/quality-profiles", headers=headers, json=profile)
        assert created.status_code == 201
        saved = created.json()
        assert saved["id"] is not None
        assert {key: saved[key] for key in profile} == profile
        assert client.get("/api/v1/quality-profiles/web", headers=headers).json() == saved

        unknown = client.post(
            "/api/v1/quality-profiles",
            headers=headers,
            json={"key": "bad", "name": "Bad", "groups": [["bluray-4320p"]]},
        )
        assert unknown.status_code == 404
        assert "bluray-4320p" in unknown.json()["detail"]
        unranked = client.post(
            "/api/v1/quality-profiles",
            headers=headers,
            json={"key": "bad", "name": "Bad", "groups": [["webdl-720p"]], "cutoff": "webdl-1080p"},
        )
        assert unranked.status_code == 422
        assert client.get("/api/v1/quality-profiles", headers=headers).json() == [saved]

        inherited = client.get(f"{assignment}/movie/blade-runner", headers=headers).json()
        assert inherited["assigned"] is None
        assert inherited["effective"]["key"] == "default"
        assert inherited["effective"]["id"] is None
        missing = client.put(
            assignment, headers=headers, json={"target": "movie/blade-runner", "profile": "absent"}
        )
        assert missing.status_code == 404
        assert "absent" in missing.json()["detail"]
        assert client.get(f"{assignment}/movie/blade-runner", headers=headers).json() == inherited
        assigned = client.put(
            assignment, headers=headers, json={"target": "movie/blade-runner", "profile": "web"}
        ).json()
        assert assigned["assigned"] == "web"
        assert assigned["effective"] == saved
        assert client.delete("/api/v1/quality-profiles/web", headers=headers).status_code == 409

        replacement = {
            **profile,
            "name": "Web HD",
            "groups": [["webdl-1080p", "bluray-1080p"]],
            "cutoff": "webdl-1080p",
        }
        updated = client.put("/api/v1/quality-profiles/web", headers=headers, json=replacement)
        assert updated.status_code == 200
        assert updated.json()["id"] == saved["id"]
        assert {key: updated.json()[key] for key in replacement} == replacement
        assert client.get("/api/v1/quality-profiles/web", headers=headers).json() == updated.json()
        cleared = client.put(
            assignment, headers=headers, json={"target": "movie/blade-runner", "profile": None}
        )
        assert cleared.status_code == 200
        assert cleared.json() == inherited
        assert client.get(f"{assignment}/movie/blade-runner", headers=headers).json() == inherited
        assert (
            client.put(
                assignment, headers=headers, json={"target": "movie/blade-runner"}
            ).status_code
            == 422
        )
        assert client.delete("/api/v1/quality-profiles/web", headers=headers).status_code == 200
        assert client.get("/api/v1/quality-profiles", headers=headers).json() == []


def test_a_profile_or_format_created_by_name_alone_gets_a_key_from_it(tmp_path: Path) -> None:
    """The web UI asks only for a name; the host derives a free key from it."""

    app = create_app(tmp_path / "library.db", "api-secret")
    headers = {"X-Api-Key": "api-secret"}
    profile = {"name": "HD — 1080p!", "groups": [["webdl-1080p"]]}
    with TestClient(app) as client:
        first = client.post("/api/v1/quality-profiles", headers=headers, json=profile)
        # A different name that slugs the same way: the key, not the name, collides.
        second = client.post(
            "/api/v1/quality-profiles", headers=headers, json={**profile, "name": "HD 1080p"}
        )
        reserved = client.post(
            "/api/v1/quality-profiles", headers=headers, json={**profile, "name": "Default"}
        )
        assert [first.status_code, second.status_code, reserved.status_code] == [201, 201, 201]
        assert [first.json()["key"], second.json()["key"]] == ["hd-1080p", "hd-1080p-2"]
        # The built-in default profile's key is never handed to a stored one.
        assert reserved.json()["key"] == "default-2"

        renamed = client.put(
            "/api/v1/quality-profiles/hd-1080p",
            headers=headers,
            json={**profile, "name": "Full HD"},
        )
        assert renamed.status_code == 200
        assert (renamed.json()["key"], renamed.json()["name"]) == ("hd-1080p", "Full HD")

        format_body = {
            "name": "x265",
            "specifications": [{"kind": "release-title", "parameters": {"pattern": "x265"}}],
        }
        created = client.post("/api/v1/custom-formats", headers=headers, json=format_body)
        assert created.status_code == 201
        assert created.json()["key"] == "x265"
        unnamed = client.post(
            "/api/v1/custom-formats", headers=headers, json={**format_body, "name": "???"}
        )
        assert unnamed.json()["key"] == "format"


@pytest.mark.parametrize(
    ("name", "slug"),
    [("Série", "serie"), ("Straße 4K", "strasse-4k"), ("Ｆｕｌｌ ＨＤ", "full-hd"), ("???", "x")],
)
def test_a_derived_key_transliterates_accents_rather_than_dropping_them(
    name: str, slug: str
) -> None:
    assert name_slug(name, "x") == slug


def test_a_format_name_is_distinct_whatever_its_case_or_padding(tmp_path: Path) -> None:
    """Two formats of one name are two score rows a reader cannot tell apart."""

    app = create_app(tmp_path / "library.db", "api-secret")
    headers = {"X-Api-Key": "api-secret"}
    body = {
        "name": "x265",
        "specifications": [{"kind": "release-title", "parameters": {"pattern": "x265"}}],
    }
    with TestClient(app) as client:
        assert client.post("/api/v1/custom-formats", headers=headers, json=body).status_code == 201
        for name in ("x265", " X265 "):
            twin = client.post(
                "/api/v1/custom-formats", headers=headers, json={**body, "name": name}
            )
            assert twin.status_code == 422
            assert twin.json()["detail"] == (
                f"another custom format is already called {name.strip()!r}"
            )
        keyed = client.post("/api/v1/custom-formats", headers=headers, json={**body, "key": "mine"})
        assert keyed.status_code == 422
        other = client.post(
            "/api/v1/custom-formats", headers=headers, json={**body, "name": "HEVC"}
        )
        assert other.status_code == 201
        onto = client.put(
            "/api/v1/custom-formats/hevc", headers=headers, json={**body, "name": "X265"}
        )
        assert onto.status_code == 422
        # Its own name in another case is still its own name.
        recased = client.put(
            "/api/v1/custom-formats/hevc", headers=headers, json={**body, "name": "hevc"}
        )
        assert recased.status_code == 200
        assert [
            item["name"] for item in client.get("/api/v1/custom-formats", headers=headers).json()
        ] == [
            "x265",
            "hevc",
        ]


def test_a_profile_name_is_distinct_whatever_its_case_or_padding(tmp_path: Path) -> None:
    """The editor refused a duplicate name; a concurrent create or a script did not."""

    app = create_app(tmp_path / "library.db", "api-secret")
    headers = {"X-Api-Key": "api-secret"}
    profile = {"name": "HD", "groups": [["webdl-1080p"]]}
    with TestClient(app) as client:
        assert (
            client.post("/api/v1/quality-profiles", headers=headers, json=profile).status_code
            == 201
        )
        twin = client.post(
            "/api/v1/quality-profiles", headers=headers, json={**profile, "name": " hd "}
        )
        assert twin.status_code == 422
        assert twin.json()["detail"] == "another quality profile is already called 'hd'"
        assert (
            client.post(
                "/api/v1/quality-profiles", headers=headers, json={**profile, "name": "UHD"}
            ).status_code
            == 201
        )
        onto = client.put("/api/v1/quality-profiles/uhd", headers=headers, json=profile)
        assert onto.status_code == 422
        recased = client.put(
            "/api/v1/quality-profiles/uhd", headers=headers, json={**profile, "name": "uhd"}
        )
        assert recased.status_code == 200


def _stale_once(read: Any) -> Any:
    """``read``, answering its first call as if nothing were stored yet."""

    calls: list[None] = []

    def stale() -> Any:
        calls.append(None)
        return () if len(calls) == 1 else read()

    return stale


def test_a_lost_race_for_a_derived_key_derives_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A conflict over a key nobody typed is the host's to resolve.

    The race is staged by answering the route's first read of the taken keys
    from before the other create landed: the write then finds the key it
    derived already stored, as the loser of two concurrent creates does.
    """

    app = create_app(tmp_path / "library.db", "api-secret")
    headers = {"X-Api-Key": "api-secret"}
    profile = {"name": "HD", "groups": [["webdl-1080p"]]}
    format_body = {
        "name": "x265",
        "specifications": [{"kind": "release-title", "parameters": {"pattern": "x265"}}],
    }
    with TestClient(app) as client:
        runtime: Any = cast(Any, client.app).state.runtime
        assert (
            client.post("/api/v1/quality-profiles", headers=headers, json=profile).status_code
            == 201
        )
        assert (
            client.post("/api/v1/custom-formats", headers=headers, json=format_body).status_code
            == 201
        )
        # A race (docs/development.md#test-seams): no parameter reaches the window between
        # the route's read and its write, so the read answers as it did before the other
        # create committed.
        for service in (runtime.profiles, runtime.formats):
            monkeypatch.setattr(service, "list", _stale_once(service.list))

        second = client.post(
            "/api/v1/quality-profiles", headers=headers, json={**profile, "name": "HD!"}
        )
        assert second.status_code == 201
        assert second.json()["key"] == "hd-2"

        # The retry then meets the format the other create stored, and the
        # refusal is about the name that was typed, not the key derived from it.
        twin = client.post("/api/v1/custom-formats", headers=headers, json=format_body)
        assert twin.status_code == 422
        assert twin.json()["detail"] == "another custom format is already called 'x265'"


def test_reading_a_name_answers_both_how_it_parses_and_what_could_claim_it(
    tmp_path: Path,
) -> None:
    """The declared shape of ``/resolve``, over a name the library knows and one
    it does not.

    Both answers matter and they are different answers. A name that parses and
    claims nothing is the informative case — the parser understood it and no
    target here matches — so the two lists are asserted apart rather than
    together, and the response model has to accept both without the payload
    builder and the schema drifting from each other.
    """

    app = create_app(tmp_path / "library.db", "api-secret")
    headers = {"X-Api-Key": "api-secret"}

    with TestClient(app) as client:
        created = client.post(
            "/api/v1/movies",
            headers=headers,
            json={
                "key": "blade-runner",
                "title": "Blade Runner",
                "year": 1982,
                "editions": [
                    {"key": "default", "is_default": True},
                    {"key": "directors-cut", "aliases": ["Director's Cut"]},
                    {"key": "final-cut", "aliases": ["Final Cut"]},
                ],
            },
        )
        assert created.status_code == 200
        assert client.get("/api/v1/movies/blade-runner", headers=headers).json() == created.json()
        assert client.get("/api/v1/movies").status_code == 401
        detail = client.get("/api/v1/library/movie/blade-runner", headers=headers).json()
        assert [item["key"] for item in detail["items"]] == [
            "default",
            "directors-cut",
            "final-cut",
        ]
        neutral = client.post(
            "/api/v1/resolve",
            headers=headers,
            json={"input": "Blade.Runner.1982.1080p.BluRay-GROUP"},
        )
        directors = client.post(
            "/api/v1/resolve",
            headers=headers,
            json={"input": "Blade.Runner.1982.Directors.Cut.1080p.BluRay-GROUP"},
        )
        unknown_edition = client.post(
            "/api/v1/resolve",
            headers=headers,
            json={"input": "Blade.Runner.1982.IMAX.1080p.BluRay-GROUP"},
        )
        assert [claim["items"] for claim in neutral.json()["claims"]] == [["default"]]
        assert [claim["items"] for claim in directors.json()["claims"]] == [["directors-cut"]]
        assert unknown_edition.json()["claims"] == []
        claimed = client.post(
            "/api/v1/resolve",
            headers=headers,
            json={"input": "Blade.Runner.1982.Final.Cut.1080p.BluRay-GROUP"},
        )
        unclaimed = client.post(
            "/api/v1/resolve",
            headers=headers,
            json={"input": "Some.Other.Film.2019.2160p.WEB-DL-GROUP"},
        )
        from_path = client.post(
            "/api/v1/resolve-path",
            headers=headers,
            json={"input": "/downloads/Blade.Runner.1982.Final.Cut.1080p.BluRay-GROUP/file.mkv"},
        )

    body = claimed.json()
    assert body["mode"] == "name"
    assert body["input"] == "Blade.Runner.1982.Final.Cut.1080p.BluRay-GROUP"
    assert body["claims"][0]["target"] == "movie/blade-runner"
    assert body["claims"][0]["items"] == ["final-cut"]
    # The claim names what it claimed, so the page never shows the keys alone.
    assert body["claims"][0]["title"] == "Blade Runner"
    assert body["claims"][0]["item_labels"] == ["Final Cut"]
    reading = body["claims"][0]["interpretation"]
    assert reading["title"] == "Blade Runner"
    assert reading["year"] == 1982
    assert reading["quality"]["resolution"] == 1080
    assert reading["quality"]["revision"] == {"version": 1, "real": 0, "is_repack": False}
    assert reading["release_group"] == "GROUP"
    # A movie name carries no TV structure, so the numbering document is null
    # rather than a set of empty lists.
    assert reading["episodes"] is None
    assert body["neutral_interpretations"] != []

    # The parser understood the name; the library simply holds nothing it fits.
    other = unclaimed.json()
    assert other["claims"] == []
    assert other["neutral_interpretations"][0]["title"] == "Some Other Film"

    assert from_path.json()["mode"] == "path"
    assert from_path.json()["claims"][0]["target"] == "movie/blade-runner"


def test_refusals_name_nothing_by_its_internal_key(tmp_path: Path) -> None:
    """A host refusal a page shows as-is carries no target or item key."""

    app = create_app(tmp_path / "library.db", "api-secret")
    headers = {"X-Api-Key": "api-secret"}
    with TestClient(app) as client:
        created = client.post(
            "/api/v1/movies",
            headers=headers,
            json={
                "key": "blade-runner",
                "title": "Blade Runner",
                "year": 1982,
                "editions": [{"key": "default", "is_default": True}],
            },
        )
        assert created.status_code == 200
        unknown = client.get("/api/v1/library/movie/not-here/tags", headers=headers)
        missing = client.get("/api/v1/item-files/movie/blade-runner/default", headers=headers)

    assert unknown.status_code == 404
    assert unknown.json()["detail"] == "this title is not in the library"
    assert missing.status_code == 404
    assert missing.json()["detail"] == "no file is recorded for this item"
    for refusal in (unknown, missing):
        assert "not-here" not in refusal.text
        assert "default" not in refusal.text


def test_custom_formats_are_managed_over_the_native_api(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")
    headers = {"X-Api-Key": "api-secret"}
    body: dict[str, object] = {
        "key": "hevc",
        "name": "HEVC",
        "specifications": [
            {"kind": "release-title", "parameters": {"pattern": "x265"}, "required": True},
            {"kind": "size", "parameters": {"minimum": "1", "maximum": "999"}},
        ],
    }
    with TestClient(app) as client:
        created = client.post("/api/v1/custom-formats", headers=headers, json=body)
        assert created.status_code == 201
        assert created.json()["id"] is not None
        specs = created.json()["specifications"]
        assert [(item["kind"], item["parameters"], item["required"]) for item in specs] == [
            ("release-title", {"pattern": "x265"}, True),
            ("size", {"minimum": "1", "maximum": "999"}, False),
        ]
        assert client.get("/api/v1/custom-formats", headers=headers).json() == [created.json()]
        assert client.get("/api/v1/custom-formats/hevc", headers=headers).json() == created.json()
        assert client.post("/api/v1/custom-formats", headers=headers, json=body).status_code == 409
        unknown_kind = client.post(
            "/api/v1/custom-formats",
            headers=headers,
            json={
                "key": "bad",
                "name": "Bad",
                "specifications": [{"kind": "vibe", "parameters": {}}],
            },
        )
        assert unknown_kind.status_code == 422
        replacement = {
            **body,
            "name": "HEVC only",
            "enabled": False,
            "specifications": [{"kind": "source", "parameters": {"source": "webdl"}}],
        }
        renamed = client.put("/api/v1/custom-formats/hevc", headers=headers, json=replacement)
        assert renamed.status_code == 200
        assert renamed.json()["name"] == "HEVC only"
        assert renamed.json()["id"] == created.json()["id"]
        assert renamed.json()["enabled"] is False
        assert renamed.json()["specifications"] == [
            {
                "kind": "source",
                "parameters": {"source": "webdl"},
                "required": False,
                "negate": False,
                "label": "",
            }
        ]
        assert client.get("/api/v1/custom-formats/hevc", headers=headers).json() == renamed.json()
        assert (
            client.put("/api/v1/custom-formats/other", headers=headers, json=body).status_code
            == 422
        )
        assert client.get("/api/v1/custom-formats/missing", headers=headers).status_code == 404
        assert (
            client.put(
                "/api/v1/custom-formats/missing", headers=headers, json={**body, "key": "missing"}
            ).status_code
            == 404
        )
        assert client.delete("/api/v1/custom-formats/missing", headers=headers).status_code == 404
        assert client.delete("/api/v1/custom-formats/hevc", headers=headers).status_code == 200
        assert client.get("/api/v1/custom-formats", headers=headers).json() == []


def test_item_files_and_the_cutoff_unmet_sweep_are_readable_over_the_native_api(
    tmp_path: Path,
) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")
    headers = {"X-Api-Key": "api-secret"}

    with TestClient(app) as client:
        client.post(
            "/api/v1/movies",
            headers=headers,
            json={
                "key": "blade-runner",
                "title": "Blade Runner",
                "year": 1982,
                "editions": [{"key": "default", "is_default": True}],
            },
        )
        unmet = client.get("/api/v1/cutoff-unmet", headers=headers)
        empty = client.get("/api/v1/item-files", headers=headers)
        missing = client.get("/api/v1/item-files/movie/blade-runner/default", headers=headers)
        forgotten = client.delete("/api/v1/item-files/movie/blade-runner/default", headers=headers)
        # No indexer is configured, so the loop finds the same unmet item and
        # records why nothing could be grabbed for it.
        started = client.post("/api/v1/upgrades", headers=headers)

    assert [(item["item"], item["reason"]) for item in unmet.json()] == [
        ("default", "no file is present")
    ]
    assert unmet.json()[0]["present"] is None
    assert empty.json() == []
    assert missing.status_code == 404
    assert forgotten.status_code == 404
    assert started.status_code == 201
    assert [item["items"] for item in started.json()] == [["default"]]
    # Declared rows, not an unnamed array of records: a sweep that started work
    # has to be readable field by field rather than merely countable. The
    # response model validates every row, so this also pins the payload builder
    # against the schema the generated client is built from.
    row = started.json()[0]
    assert set(row) == {
        "id",
        "target",
        "owner",
        "key",
        "items",
        "state",
        "profile",
        "quality",
        "format_score",
        "matched_formats",
        "query",
        "message",
        "release",
        "indexer",
        "download_client",
        "rejections",
        "files",
        "title",
        "item_labels",
        "item_summary",
        "import_failures",
        "superseded_by",
        "superseded_at",
        "superseded_reason",
    }
    assert row["item_labels"] == []
    assert row["target"] == "movie/blade-runner"
    assert row["owner"] == "movie"
    assert row["key"] == "blade-runner"
    assert row["state"] == "failed"
    # Joined only where the host had a title to join; the sweep does not.
    assert row["title"] is None


def test_installed_plugins_and_their_fields_are_discoverable(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")

    with TestClient(app) as client:
        headers = {"X-Api-Key": "api-secret"}
        assert client.get("/api/v1/plugins").status_code == 401
        every = client.get("/api/v1/plugins", headers=headers)
        clients = client.get("/api/v1/plugins", headers=headers, params={"kind": "download-client"})
        unknown = client.get("/api/v1/plugins", headers=headers, params={"kind": "metadata"})

    listed = {item["plugin_id"]: item for item in every.json()}
    assert {"org.solarr.torznab", "org.solarr.qbittorrent"} <= set(listed)
    assert {item["kind"] for item in clients.json()} == {"download-client"}
    # A caller can configure an instance from what this says, not from the
    # docs: a standard JSON Schema in the plugin's own words (ADR-0065).
    qbittorrent = listed["org.solarr.qbittorrent"]
    assert qbittorrent["display_name"] == "qBittorrent"
    assert "download" in qbittorrent["capabilities"]
    schema = qbittorrent["configuration_schema"]
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert schema["type"] == "object"
    assert schema["additionalProperties"] is False
    assert schema["required"] == ["url", "username", "password"]
    assert list(schema["properties"]) == ["url", "username", "password", "category", "timeout"]
    assert schema["properties"]["url"] == {
        "type": "string",
        "minLength": 1,
        "pattern": r"\S",
        "title": "Web UI URL",
        "description": "The address of qBittorrent's Web UI.",
        "examples": ["http://localhost:8080"],
    }
    assert schema["properties"]["password"]["writeOnly"] is True
    assert schema["properties"]["timeout"]["default"] == "10"
    # What a new client's form starts with, not what leaving it blank means.
    assert schema["properties"]["category"]["suggested"] == "solarr"
    assert "default" not in schema["properties"]["category"]
    surface = listed["org.solarr.webhook"]["configuration_schema"]["properties"]["surface"]
    assert surface["oneOf"] == [
        {"const": "sonarr", "title": "Sonarr"},
        {"const": "radarr", "title": "Radarr"},
        {"const": "solarr", "title": "Solarr"},
    ]
    assert unknown.status_code == 422


def test_upgrade_sweep_uses_monitoring_while_raw_cutoff_and_direct_search_do_not(
    tmp_path: Path,
) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")
    headers = {"X-Api-Key": "api-secret"}

    with TestClient(app) as client:
        assert (
            client.post(
                "/api/v1/movies",
                headers=headers,
                json={
                    "key": "film",
                    "title": "Film",
                    "year": 2000,
                    "editions": [{"key": "default", "is_default": True}],
                },
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/api/v1/series",
                headers=headers,
                json={
                    "key": "show",
                    "title": "Show",
                    "episodes": [
                        {"key": "s01e01", "season": 1, "number": 1},
                        {"key": "s01e02", "season": 1, "number": 2},
                    ],
                },
            ).status_code
            == 200
        )
        assert (
            client.put(
                "/api/v1/library/movie/film/monitoring",
                headers=headers,
                json={"monitored": False},
            ).status_code
            == 200
        )
        assert (
            client.put(
                "/api/v1/library/tv/show/monitoring",
                headers=headers,
                json={"items": {"s01e01": False}},
            ).status_code
            == 200
        )

        raw = client.get("/api/v1/cutoff-unmet", headers=headers)
        wanted = client.get("/api/v1/wanted", headers=headers)
        skipped = client.post("/api/v1/upgrades", headers=headers, params={"target": "movie/film"})
        started = client.post("/api/v1/upgrades", headers=headers)
        direct = client.post(
            "/api/v1/acquisitions",
            headers=headers,
            json={"target": "tv/show", "items": ["s01e01"]},
        )

    assert raw.status_code == 200
    assert {(row["target"], row["item"]) for row in raw.json()} == {
        ("movie/film", "default"),
        ("tv/show", "s01e01"),
        ("tv/show", "s01e02"),
    }
    assert [(row["target"], row["item"]) for row in wanted.json()["items"]] == [
        ("tv/show", "s01e02")
    ]
    assert skipped.status_code == 201 and skipped.json() == []
    assert started.status_code == 201
    assert [(row["target"], row["items"]) for row in started.json()] == [("tv/show", ["s01e02"])]
    assert direct.status_code == 201 and direct.json()["items"] == ["s01e01"]


@pytest.mark.usefixtures("any_root_folder")
def test_monitoring_is_edited_for_a_target_and_its_items_over_the_native_api(
    tmp_path: Path,
) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")
    headers = {"X-Api-Key": "api-secret"}
    series: dict[str, object] = {
        "key": "show-name",
        "title": "Show Name",
        "details": {
            "path": "/media/tv/show",
            "root_folder": "/media/tv",
            "added": "2026-08-22T13:13:10Z",
        },
        "episodes": [
            {"key": "s01e01", "season": 1, "number": 1},
            {"key": "s01e02", "season": 1, "number": 2},
        ],
    }

    with TestClient(app) as client:
        assert (
            client.post(
                "/api/v1/root-folders", headers=headers, json={"path": "/media/tv"}
            ).status_code
            == 201
        )
        assert client.post("/api/v1/series", headers=headers, json=series).status_code == 200
        before = client.get("/api/v1/library/tv/show-name", headers=headers)
        edited = client.put(
            "/api/v1/library/tv/show-name/monitoring",
            headers=headers,
            json={"monitored": False, "items": {"s01e02": False}},
        )
        repeated = client.put(
            "/api/v1/library/tv/show-name/monitoring",
            headers=headers,
            json={"monitored": False, "items": {"s01e02": False}},
        )
        items_only = client.put(
            "/api/v1/library/tv/show-name/monitoring",
            headers=headers,
            json={"items": {"s01e02": True}},
        )
        unknown_item = client.put(
            "/api/v1/library/tv/show-name/monitoring",
            headers=headers,
            json={"items": {"s09e09": False}},
        )
        unknown_target = client.put(
            "/api/v1/library/tv/nothing/monitoring", headers=headers, json={"monitored": False}
        )

    assert before.json()["monitored"] is True
    assert edited.status_code == 200
    assert edited.json()["monitored"] is False
    assert {item["key"]: item["monitored"] for item in edited.json()["items"]} == {
        "s01e01": True,
        "s01e02": False,
    }
    # The same request twice is the same answer: nothing here is a toggle.
    assert repeated.json() == edited.json()
    # A body that mentions no target flag edits only the items it names.
    assert items_only.json()["monitored"] is False
    assert {item["key"]: item["monitored"] for item in items_only.json()["items"]} == {
        "s01e01": True,
        "s01e02": True,
    }
    assert unknown_item.status_code == 404
    assert "s09e09" in unknown_item.json()["detail"]
    assert unknown_target.status_code == 404
    for response in (before, edited, repeated, items_only):
        details = response.json()["details"]
        assert (details["path"], details["root_folder"], details["added"]) == (
            "/media/tv/show",
            "/media/tv",
            "2026-08-22T13:13:10Z",
        )


def test_any_kind_of_target_is_removed_through_the_one_library_route(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")
    headers = {"X-Api-Key": "api-secret"}

    with TestClient(app) as client:
        client.post(
            "/api/v1/movies",
            headers=headers,
            json={
                "key": "blade-runner",
                "title": "Blade Runner",
                "editions": [{"key": "default", "is_default": True}],
            },
        )
        client.post(
            "/api/v1/series",
            headers=headers,
            json={
                "key": "show-name",
                "title": "Show Name",
                "episodes": [{"key": "s01e01", "season": 1, "number": 1}],
            },
        )
        client.post(
            "/api/v1/quality-profiles",
            headers=headers,
            json={"key": "web", "name": "Web", "groups": [["webdl-1080p"]]},
        )
        client.put(
            "/api/v1/quality-profile-assignments",
            headers=headers,
            json={"target": "movie/blade-runner", "profile": "web"},
        )
        client.put(
            "/api/v1/library/tv/show-name/monitoring",
            headers=headers,
            json={"items": {"s01e01": False}},
        )
        movie = client.delete("/api/v1/library/movie/blade-runner", headers=headers)
        series = client.delete("/api/v1/library/tv/show-name", headers=headers)
        assignment = client.get(
            "/api/v1/quality-profile-assignments/movie/blade-runner", headers=headers
        )
        gone = client.get("/api/v1/library/tv/show-name", headers=headers)
        unknown_owner = client.delete("/api/v1/library/book/dune", headers=headers)
        unknown_key = client.delete("/api/v1/library/movie/nothing", headers=headers)
        # The profile is only deletable once no assignment names a target.
        profile = client.delete("/api/v1/quality-profiles/web", headers=headers)

    assert movie.json() == {
        "target": "movie/blade-runner",
        "owner": "movie",
        "key": "blade-runner",
        "removed": True,
        "files": [],
        "error": None,
    }
    assert series.status_code == 200
    assert assignment.json()["assigned"] is None
    assert gone.status_code == 404
    assert unknown_owner.status_code == 404
    assert unknown_key.status_code == 404
    assert profile.status_code == 200


def test_manual_release_search_and_grab_answer_over_the_native_api(tmp_path: Path) -> None:
    from .conftest import pipeline_plugins

    headers = {"X-Api-Key": "api-secret"}
    empty_app = create_app(tmp_path / "empty.db", "api-secret")
    with TestClient(empty_app) as client:
        client.post(
            "/api/v1/movies",
            headers=headers,
            json={
                "key": "blade-runner",
                "title": "Blade Runner",
                "year": 1982,
                "editions": [{"key": "default", "is_default": True}],
            },
        )
        # No indexer is configured, so the manual search has nothing to list —
        # which is an answer, not an error.
        listed = client.get(
            "/api/v1/releases",
            headers=headers,
            params={"target": "movie/blade-runner", "items": ["default"]},
        )
        unknown = client.get(
            "/api/v1/releases",
            headers=headers,
            params={"target": "movie/nothing", "items": ["default"]},
        )
        malformed = client.get(
            "/api/v1/releases", headers=headers, params={"target": "blade-runner"}
        )
        missing_candidate = client.post(
            "/api/v1/releases/grab",
            headers=headers,
            json={"candidate": "forged-id"},
        )

    assert listed.status_code == 200
    assert listed.json() == []
    assert unknown.status_code == 404
    assert malformed.status_code == 422
    assert missing_candidate.status_code == 404

    app = create_app(tmp_path / "library.db", "api-secret", plugins=pipeline_plugins())
    with TestClient(app) as client:
        client.post(
            "/api/v1/movies",
            headers=headers,
            json={
                "key": "blade-runner",
                "title": "Blade Runner",
                "year": 1982,
                "editions": [{"key": "default", "is_default": True}],
            },
        )
        assert (
            client.post(
                "/api/v1/indexers",
                headers=headers,
                json={
                    "key": "controlled",
                    "name": "Controlled",
                    "plugin_id": "example.pipeline.indexer",
                    "configuration": {
                        "endpoint": "http://indexer.invalid?apikey=top-secret",
                        "protocol": "torrent",
                    },
                },
            ).status_code
            == 200
        )
        candidates = client.get(
            "/api/v1/releases",
            headers=headers,
            params={"target": "movie/blade-runner", "items": ["default"]},
        )
        assert candidates.status_code == 200
        rows = candidates.json()
        assert len({row["id"] for row in rows}) == len(rows)
        assert all("download_url" not in row for row in rows)
        assert "top-secret" not in candidates.text
        matching = next(row for row in rows if row["grabbable"])
        decoy = next(row for row in rows if not row["grabbable"])
        # No download client is configured, so the grab is recorded as failed.
        grabbed = client.post(
            "/api/v1/releases/grab",
            headers=headers,
            json={"candidate": matching["id"], "download_url": "http://127.0.0.1:1/ssrf"},
        )
        refused = client.post(
            "/api/v1/releases/grab",
            headers=headers,
            json={"candidate": decoy["id"]},
        )

    assert grabbed.status_code == 201
    assert grabbed.json()["state"] == "failed"
    assert grabbed.json()["message"] == "no download client accepts protocol 'torrent'"
    assert grabbed.json()["quality"] == "bluray-1080p"
    assert refused.status_code == 422
    assert refused.json()["detail"] == "no claim covers this target"


def test_queue_entries_are_retried_and_removed_over_the_native_api(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")
    headers = {"X-Api-Key": "api-secret"}

    with TestClient(app) as client:
        client.post(
            "/api/v1/movies",
            headers=headers,
            json={
                "key": "blade-runner",
                "title": "Blade Runner",
                "year": 1982,
                "editions": [{"key": "default", "is_default": True}],
            },
        )
        started = client.post(
            "/api/v1/acquisitions",
            headers=headers,
            json={"target": "movie/blade-runner", "items": ["default"]},
        )
        identifier = started.json()["id"]
        retried = client.post(f"/api/v1/acquisitions/{identifier}/retry", headers=headers)
        removed = client.delete(f"/api/v1/acquisitions/{identifier}", headers=headers)
        queue = client.get("/api/v1/acquisitions", headers=headers)
        history = client.get(f"/api/v1/acquisitions/{identifier}/history", headers=headers)
        unknown = client.delete("/api/v1/acquisitions/404", headers=headers)
        unknown_retry = client.post("/api/v1/acquisitions/404/retry", headers=headers)

    assert retried.status_code == 201
    assert retried.json()["id"] != identifier
    assert retried.json()["items"] == ["default"]
    assert removed.status_code == 200
    assert removed.json()["removed"] is True
    assert removed.json()["deleted_data"] is False
    assert removed.json()["detached"] == ""
    assert removed.json()["acquisition"]["id"] == identifier
    assert [item["id"] for item in queue.json()] == [retried.json()["id"]]
    # The entry is gone; what happened to it is not, so its own history read
    # is a 404 while the transitions remain in the joined history.
    assert history.status_code == 404
    assert unknown.status_code == 404
    assert unknown_retry.status_code == 404


def test_a_release_is_tested_against_the_stored_formats_without_storing_it(
    tmp_path: Path,
) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")
    headers = {"X-Api-Key": "api-secret"}

    with TestClient(app) as client:
        client.post(
            "/api/v1/custom-formats",
            headers=headers,
            json={
                "key": "hevc",
                "name": "HEVC",
                "specifications": [
                    {"kind": "release-title", "parameters": {"pattern": "x265"}, "label": "x265"}
                ],
            },
        )
        client.post(
            "/api/v1/custom-formats",
            headers=headers,
            json={
                "key": "remux",
                "name": "Remux",
                "specifications": [{"kind": "release-title", "parameters": {"pattern": "remux"}}],
            },
        )
        assert (
            client.post(
                "/api/v1/custom-formats",
                headers=headers,
                json={
                    "key": "disabled",
                    "name": "Disabled HEVC",
                    "enabled": False,
                    "specifications": [
                        {"kind": "release-title", "parameters": {"pattern": "x265"}}
                    ],
                },
            ).status_code
            == 201
        )
        client.post(
            "/api/v1/quality-profiles",
            headers=headers,
            json={
                "key": "web",
                "name": "Web",
                "groups": [["webdl-1080p"]],
                "format_scores": {"hevc": 120, "disabled": 999},
            },
        )
        unscored = client.post(
            "/api/v1/custom-formats/test",
            headers=headers,
            json={"title": "Blade.Runner.1982.1080p.WEBDL.x265-GROUP"},
        )
        scored = client.post(
            "/api/v1/custom-formats/test",
            headers=headers,
            json={
                "title": "Blade.Runner.1982.1080p.WEBDL.x265-GROUP",
                "profile": "web",
                "size": 4_000_000_000,
            },
        )
        unknown_profile = client.post(
            "/api/v1/custom-formats/test",
            headers=headers,
            json={"title": "Blade.Runner.1982.1080p.WEBDL.x265-GROUP", "profile": "nothing"},
        )
        unparsed = client.post("/api/v1/custom-formats/test", headers=headers, json={"title": "  "})
        # Nothing the tester did may have been written down.
        formats = client.get("/api/v1/custom-formats", headers=headers)

    verdicts = {item["key"]: item for item in unscored.json()["formats"]}
    assert unscored.status_code == 200
    assert unscored.json()["score"] is None
    assert verdicts["hevc"]["matched"] is True
    assert verdicts["hevc"]["score"] is None
    assert verdicts["hevc"]["specifications"][0] == {
        "kind": "release-title",
        "parameters": {"pattern": "x265"},
        "negate": False,
        "required": False,
        "label": "x265",
        "matched": True,
    }
    assert verdicts["remux"]["matched"] is False
    assert unscored.json()["release"] == {
        "title": "Blade Runner",
        "year": 1982,
        "source": "webdl",
        "resolution": 1080,
        "modifier": "none",
        "languages": ["unknown"],
        "subtitle_languages": [],
        "release_group": "GROUP",
        "edition": None,
    }
    scores = {item["key"]: item["score"] for item in scored.json()["formats"]}
    assert scored.json()["score"] == 120
    assert scored.json()["size"] == 4_000_000_000
    # A matched format the profile does not score contributes nothing and still
    # reports the zero, which is not the same answer as "no profile scored it".
    assert scores == {"hevc": 120, "remux": 0, "disabled": 999}
    assert verdicts["disabled"]["matched"] is True
    assert verdicts["disabled"]["enabled"] is False
    assert unknown_profile.status_code == 404
    assert unparsed.status_code == 422
    assert [item["key"] for item in formats.json()] == ["hevc", "remux", "disabled"]


def _seed_two_targets(client: TestClient, headers: dict[str, str]) -> None:
    client.post(
        "/api/v1/movies",
        headers=headers,
        json={
            "key": "blade-runner",
            "title": "Blade Runner",
            "editions": [{"key": "default", "is_default": True}],
        },
    )
    client.post(
        "/api/v1/series",
        headers=headers,
        json={
            "key": "show-name",
            "title": "Show Name",
            "episodes": [{"key": "s01e01", "season": 1, "number": 1}],
        },
    )
    client.post(
        "/api/v1/quality-profiles",
        headers=headers,
        json={"key": "web", "name": "Web", "groups": [["webdl-1080p"]]},
    )


def test_a_bulk_edit_applies_to_every_named_target_at_once(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")
    headers = {"X-Api-Key": "api-secret"}

    with TestClient(app) as client:
        _seed_two_targets(client, headers)
        applied = client.post(
            "/api/v1/library/bulk-edit",
            headers=headers,
            json={
                "targets": ["movie/blade-runner", "tv/show-name"],
                "monitored": False,
                "profile": "web",
            },
        )
        movie = client.get("/api/v1/library/movie/blade-runner", headers=headers)
        series = client.get("/api/v1/library/tv/show-name", headers=headers)
        cleared = client.post(
            "/api/v1/library/bulk-edit",
            headers=headers,
            json={"targets": ["movie/blade-runner"], "profile": None},
        )
        unassigned = client.get("/api/v1/library/movie/blade-runner", headers=headers)

    assert applied.json() == {
        "applied": 2,
        "failed": 0,
        "outcomes": [
            {"target": "movie/blade-runner", "applied": True, "error": None},
            {"target": "tv/show-name", "applied": True, "error": None},
        ],
    }
    assert movie.json()["monitored"] is False and movie.json()["assigned_profile"] == "web"
    assert series.json()["monitored"] is False and series.json()["assigned_profile"] == "web"
    assert cleared.json()["applied"] == 1
    # Cleared back to the inherited default, not left on the profile it had.
    assert unassigned.json()["assigned_profile"] is None


def test_a_bulk_edit_reports_the_targets_it_could_not_edit(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")
    headers = {"X-Api-Key": "api-secret"}

    with TestClient(app) as client:
        _seed_two_targets(client, headers)
        partial = client.post(
            "/api/v1/library/bulk-edit",
            headers=headers,
            json={
                "targets": ["movie/blade-runner", "movie/nothing", "book/dune"],
                "monitored": False,
            },
        )
        empty = client.post(
            "/api/v1/library/bulk-edit", headers=headers, json={"targets": [], "monitored": True}
        )
        silent = client.post(
            "/api/v1/library/bulk-edit",
            headers=headers,
            json={"targets": ["movie/blade-runner"]},
        )
        repeated = client.post(
            "/api/v1/library/bulk-edit",
            headers=headers,
            json={
                "targets": ["movie/blade-runner", "movie/blade-runner"],
                "monitored": True,
            },
        )
        edited = client.get("/api/v1/library/movie/blade-runner", headers=headers)
        unknown_profile = client.post(
            "/api/v1/library/bulk-edit",
            headers=headers,
            json={"targets": ["movie/blade-runner"], "profile": "nothing"},
        )

    assert partial.json()["applied"] == 1 and partial.json()["failed"] == 2
    failed = {item["target"]: item["error"] for item in partial.json()["outcomes"]}
    assert failed["movie/nothing"] is not None and failed["book/dune"] is not None
    # The one real target in a partly stale selection is still edited.
    assert edited.json()["monitored"] is False
    assert empty.status_code == 422
    assert silent.status_code == 422
    assert repeated.status_code == 422
    assert unknown_profile.json()["failed"] == 1

"""Managed plugins on Linux outside Docker, run from this checkout.

Runs `solarr serve` from the checkout against a database and a plugin folder in
a temporary folder, and takes a plugin through `plugin add`, `update`,
`rollback` and `remove`, restarting the host after each. A saved connection's
secret must reach the plugin every time, and the plugin must survive `uv sync`,
which removes everything from the checkout's environment that `uv.lock` does not
name. Ends with "managed plugins: OK".

    uv run python tools/verify_managed_plugins.py

The plugin builds with an in-tree backend and has no dependencies, so nothing is
downloaded. `uv sync --locked` runs against the checkout, as the pre-push hook
does. Everything else the run makes is inside the temporary folder, removed on exit.

`source ROOT VERSION SETTINGS_VERSION` only writes the plugin project, for
`docker/plugin-verify/run-verify.sh`.
"""

import argparse
import contextlib
import hashlib
import json
import os
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

CHECKOUT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(CHECKOUT))

from tests.managed_plugin_sources import write_plugin

NAME = "verify-notifier"
PLUGIN_ID = "org.example.verify-notifier"
API_KEY = "managed-plugins-verify-key"
CONNECTION = "verify"
STARTUP_SECONDS = 120
PROBE_SECONDS = 60


class Failed(Exception):
    """A check of the run did not hold."""


def write_source(root: Path, version: str, settings_version: int, secret: str) -> Path:
    """Write the notifier project under `root`, replacing an earlier version.

    Its probe answers its version and whether the token it was given is
    `secret`, comparing digests so the secret never appears in the plugin.
    The same arguments always write the same files.
    """

    shutil.rmtree(root / NAME, ignore_errors=True)
    expected = hashlib.sha256(secret.encode()).hexdigest()
    project = write_plugin(
        root,
        name=NAME,
        version=version,
        plugin_id=PLUGIN_ID,
        settings_version=settings_version,
        fields='(ConfigField("token", secret=True),)',
        converts=settings_version != 1,
        body=f"EXPECTED = {expected!r}\n\n\ndef probe_message():\n    return {version!r}\n",
    )
    module = project / "src" / "verify_notifier.py"
    text = module.read_text()
    old = (
        "        pass\n\n    def probe(self):\n        return ProbeResult(True, probe_message())\n"
    )
    if old not in text:
        raise Failed("the notifier template in tests/managed_plugin_sources.py changed")
    new = (
        '        self.token = configuration.get("token", "")\n\n'
        "    def probe(self):\n"
        "        import hashlib\n"
        "        ok = hashlib.sha256(self.token.encode()).hexdigest() == EXPECTED\n"
        '        return ProbeResult(ok, probe_message() + (" token matches" if ok else " token differs"))\n'
    )
    module.write_text(text.replace(old, new))
    return project


def _free_port() -> int:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return int(listener.getsockname()[1])


def _without_solarr(environment: Mapping[str, str]) -> dict[str, str]:
    return {key: value for key, value in environment.items() if not key.startswith("SOLARR_")}


class Run:
    """The temporary folder, the host process and the commands run against it."""

    def __init__(self, work: Path) -> None:
        self.work = work
        self.sources = work / "sources"
        self.plugins = work / "plugins"
        self.database = work / "data" / "solarr.db"
        self.library = work / "library"
        for folder in (self.sources, self.database.parent, self.library):
            folder.mkdir(parents=True)
        self.port = _free_port()
        self.url = f"http://127.0.0.1:{self.port}"
        self.secret = "verify-secret-" + os.urandom(8).hex()
        self.solarr = str(Path(sys.executable).parent / "solarr")
        self.environment = _without_solarr(os.environ) | {
            "SOLARR_PLUGINS_DIR": str(self.plugins),
            "SOLARR_API_KEY": API_KEY,
        }
        self.host: subprocess.Popen[bytes] | None = None
        self.host_log = work / "host.log"

    def start(self) -> None:
        with self.host_log.open("ab") as log:
            self.host = subprocess.Popen(
                [
                    self.solarr,
                    "--database",
                    str(self.database),
                    "serve",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(self.port),
                    "--library-root",
                    str(self.library),
                ],
                env=self.environment,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        deadline = time.monotonic() + STARTUP_SECONDS
        while time.monotonic() < deadline:
            if self.host.poll() is not None:
                raise Failed(f"solarr serve exited with {self.host.returncode}")
            try:
                urllib.request.urlopen(f"{self.url}/api/v1/session", timeout=2).close()
                return
            except (urllib.error.URLError, OSError):
                time.sleep(0.5)
        raise Failed(f"solarr serve did not answer within {STARTUP_SECONDS} s")

    def stop(self) -> None:
        host, self.host = self.host, None
        if host is None or host.poll() is not None:
            return
        # The host's plugin workers share its process group.
        os.killpg(host.pid, signal.SIGTERM)
        try:
            host.wait(timeout=30)
        except subprocess.TimeoutExpired:
            os.killpg(host.pid, signal.SIGKILL)
            host.wait()
        with contextlib.suppress(ProcessLookupError):
            os.killpg(host.pid, signal.SIGKILL)

    def restart(self) -> None:
        self.stop()
        self.start()

    def command(self, *arguments: str, server: bool = False) -> subprocess.CompletedProcess[str]:
        environment = self.environment | ({"SOLARR_URL": self.url} if server else {})
        result = subprocess.run(
            [self.solarr, *arguments],
            env=environment,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=600,
            check=False,
        )
        print(f"$ solarr {' '.join(arguments)}  (exit {result.returncode})")
        print(result.stdout.rstrip())
        if result.stderr.strip():
            print(result.stderr.rstrip())
        return result

    def succeeds(self, *arguments: str, server: bool = False) -> subprocess.CompletedProcess[str]:
        result = self.command(*arguments, server=server)
        if result.returncode != 0:
            raise Failed(f"solarr {' '.join(arguments)} exited with {result.returncode}")
        return result

    def api(self, method: str, path: str, body: object = None) -> tuple[int, str]:
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(
            self.url + path,
            data=data,
            method=method,
            headers={"X-Api-Key": API_KEY, "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.status, response.read().decode()
        except urllib.error.HTTPError as error:
            return error.code, error.read().decode()

    def probe(self, version: str, settings_version: int) -> None:
        """The saved connection's secret reaches this version of the plugin.

        Settings are converted or restored just after start, so this retries.
        """

        body = {
            "plugin_id": PLUGIN_ID,
            "config_schema_version": settings_version,
            "configuration": {},
            "instance_key": CONNECTION,
            "retain_secret_fields": ["token"],
        }
        answer = ""
        deadline = time.monotonic() + PROBE_SECONDS
        while time.monotonic() < deadline:
            status, answer = self.api("POST", "/api/v1/notifiers/test", body)
            ok = status == 200 and '"ok":true' in answer.replace(" ", "")
            if ok and f"{version} token matches" in answer:
                print(f"probe: {answer}")
                return
            time.sleep(1)
        raise Failed(f"the saved secret did not reach plugin version {version}: {answer}")

    def logs(self) -> str:
        files = sorted((self.database.parent / "logs").glob("*"))
        return "".join(path.read_text(errors="replace") for path in [*files, self.host_log])

    def offered(self) -> bool:
        listed = self.succeeds("plugin", "--kind", "notifier", server=True)
        return PLUGIN_ID in listed.stdout


def _check(condition: bool, message: str) -> None:
    if not condition:
        raise Failed(message)


def _step(title: str) -> None:
    print(f"\n=== {title} ===", flush=True)


def verify(run: Run) -> None:
    write_source(run.sources, "1.0.0", 1, run.secret)
    run.start()

    _step("plugin add")
    added = run.succeeds("plugin", "add", str(run.sources / NAME), "--yes")
    _check(PLUGIN_ID in added.stdout, "plugin add did not report the plugin ID")
    run.restart()
    _check(run.offered(), "the host does not offer the plugin after plugin add")

    _step("save a connection with a secret")
    connection = {
        "key": CONNECTION,
        "name": "Verify",
        "plugin_id": PLUGIN_ID,
        "configuration": {"token": run.secret},
    }
    status, answer = run.api("POST", "/api/v1/notifiers", connection)
    _check(status in (200, 201), f"saving the connection failed ({status}): {answer}")
    run.probe("1.0.0", 1)

    _step("plugin update to settings version 2")
    write_source(run.sources, "2.0.0", 2, run.secret)
    updated = run.succeeds("plugin", "update", NAME, "--yes")
    _check('"updated"' in updated.stdout, "plugin update did not report an update")
    run.restart()
    run.probe("2.0.0", 2)

    _step("plugin rollback")
    rolled_back = run.succeeds("plugin", "rollback", NAME)
    _check(
        "since the update are lost" in rolled_back.stderr,
        "plugin rollback did not warn that changes since the update are lost",
    )
    run.restart()
    run.probe("1.0.0", 1)
    _check("restored its version 1 settings" in run.logs(), "the log does not name the restore")

    _step("uv sync")
    run.stop()
    synced = subprocess.run(
        ["uv", "sync", "--locked"],
        cwd=CHECKOUT,
        env=_without_solarr(os.environ),
        stdin=subprocess.DEVNULL,
        check=False,
    )
    _check(synced.returncode == 0, f"uv sync --locked exited with {synced.returncode}")
    importable = subprocess.run(
        [sys.executable, "-c", "import verify_notifier"],
        env=_without_solarr(os.environ),
        capture_output=True,
        check=False,
    )
    _check(importable.returncode != 0, "the plugin is installed in the checkout's environment")
    checked = run.succeeds("plugin", "check")
    report = json.loads(checked.stdout)
    _check(
        report == [{"name": NAME, "ok": True, "reason": None}],
        f"plugin check after uv sync: {report}",
    )
    run.start()
    run.probe("1.0.0", 1)

    _step("plugin remove")
    run.succeeds("plugin", "remove", NAME)
    run.restart()
    _check(not run.offered(), "the host still offers the plugin after plugin remove")
    installed = json.loads(run.succeeds("plugin", "installed").stdout)
    _check(installed == [], f"plugin installed after remove: {installed}")
    status, answer = run.api("GET", "/api/v1/notifiers")
    _check(status == 200 and f'"{CONNECTION}"' in answer, "the saved connection was not kept")

    _check(run.secret not in run.logs(), "the saved secret appears in the log")


def _writable(function: Callable[..., object], path: str, _error: BaseException) -> None:
    os.chmod(Path(path).parent, stat.S_IRWXU)
    os.chmod(path, stat.S_IRWXU)
    function(path)


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    actions = parser.add_subparsers(dest="action")
    source = actions.add_parser("source", help="only write the plugin project")
    source.add_argument("root", type=Path)
    source.add_argument("version")
    source.add_argument("settings_version", type=int)
    parsed = parser.parse_args(arguments)
    if parsed.action == "source":
        write_source(
            parsed.root, parsed.version, parsed.settings_version, os.environ["VERIFY_SECRET"]
        )
        return 0

    work = Path(tempfile.mkdtemp(prefix="solarr-managed-plugins-"))
    run = Run(work)
    try:
        verify(run)
    except Failed as error:
        print(f"\nmanaged plugins: FAILED: {error}", file=sys.stderr)
        print("--- host log (last 80 lines) ---", file=sys.stderr)
        print("\n".join(run.logs().splitlines()[-80:]), file=sys.stderr)
        return 1
    finally:
        run.stop()
        shutil.rmtree(work, onexc=_writable)
    print("\nmanaged plugins: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

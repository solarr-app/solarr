"""Time the hot reads against a production snapshot, optionally against a base.

    uv run python tools/bench_reads.py                  # the working tree
    uv run python tools/bench_reads.py --base HEAD      # and HEAD, compared

Reads run in-process over the scrubbed snapshot that ``tools/prod_snapshot.py``
keeps (``SOLARR_SNAPSHOT`` names another), each against its own copy, so the
snapshot is never migrated or written. Every read reports its median time, its
SQL statement count and a digest of the body; with ``--base`` the same reads run
on that revision in a temporary worktree and the table marks any body that
differs, which is the behavior-unchanged check for a performance change.

The titles exercised are picked from the snapshot: the ones with the most items,
the most acquisitions, and a single-item movie. Output is timings, counts and
digests only: snapshot rows are household data and stay out of reports.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from contextvars import ContextVar
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, TypedDict, cast

REPOSITORY = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPOSITORY))

from tools.prod_snapshot import copy_snapshot, latest

if TYPE_CHECKING:
    from starlette.types import ASGIApp, Receive, Scope, Send

_API_KEY = "bench"


class _Stoppable(Protocol):
    def shutdown(self) -> None: ...


class Reading(TypedDict):
    seconds: float
    statements: int
    status: int
    digest: str


_SOURCES = (
    "src",
    "packages/parser/src",
    "packages/plugin-api/src",
    "packages/cli/src",
    "packages/sdk-python/src",
)


def titles(snapshot: Path, count: int) -> list[tuple[str, str]]:
    """The titles a slow read would hurt most, plus one single-item movie."""

    connection = sqlite3.connect(f"file:{snapshot}?mode=ro", uri=True)
    try:
        largest = connection.execute(
            "SELECT t.owner, t.target_key FROM library_targets t"
            " JOIN media_items i ON i.target_id = t.id"
            " GROUP BY t.id ORDER BY count(*) DESC, t.id LIMIT ?",
            (count,),
        ).fetchall()
        busiest = connection.execute(
            # A removed title keeps its acquisitions, and its page rightly answers 404.
            "SELECT a.owner, a.target_key FROM acquisitions a"
            " JOIN library_targets t ON t.owner = a.owner AND t.target_key = a.target_key"
            " GROUP BY a.owner, a.target_key"
            " ORDER BY count(*) DESC, a.owner, a.target_key LIMIT ?",
            (count,),
        ).fetchall()
        single = connection.execute(
            "SELECT t.owner, t.target_key FROM library_targets t"
            " JOIN media_items i ON i.target_id = t.id WHERE t.owner = 'movie'"
            " GROUP BY t.id HAVING count(*) = 1 ORDER BY t.id LIMIT 1"
        ).fetchall()
    finally:
        connection.close()
    seen: dict[tuple[str, str], None] = {}
    for owner, key in (*largest, *busiest, *single):
        seen.setdefault((owner, key), None)
    return list(seen)


def reads(titles: list[tuple[str, str]]) -> list[str]:
    paths = [
        "/api/v1/library?page_size=50",
        "/api/v1/overview",
        "/api/v1/wanted?page_size=50",
        "/api/v1/wanted-titles?page_size=50",
        "/api/v1/queue?page_size=50",
        "/api/v1/history?page_size=50",
        "/radarr/api/v3/history?pageSize=50",
        "/radarr/api/v3/movie",
        "/sonarr/api/v3/series",
        "/radarr/api/v3/movie/1",
        "/sonarr/api/v3/series/1",
    ]
    for owner, key in titles:
        paths.append(f"/api/v1/library/{owner}/{key}")
        paths.append(f"/api/v1/queue?target={owner}/{key}&page_size=50")
    return paths


def measure(snapshot: Path, paths: list[str], repeat: int) -> dict[str, Reading]:
    """Each read's median seconds, statement count, status and body digest.

    Statements run on worker threads a read starts itself (the compat queue
    reads clients in parallel) are not counted: the context marking a request
    does not follow them there.
    """

    from sqlalchemy import event
    from sqlalchemy.engine import Engine

    statements = [0]
    # Only a request's own statements count: the host's background pollers
    # share the engine, and their reads are not the read being measured.
    in_request: ContextVar[bool] = ContextVar("in_request", default=False)

    def count(*_arguments: object, **_keywords: object) -> None:
        if in_request.get():
            statements[0] += 1

    def counted(app: ASGIApp) -> ASGIApp:
        async def wrapped(scope: Scope, receive: Receive, send: Send) -> None:
            kind: str = scope["type"]
            token = in_request.set(kind == "http")
            try:
                await app(scope, receive, send)
            finally:
                in_request.reset(token)

        return wrapped

    event.listen(Engine, "before_cursor_execute", count)
    try:
        return _measured(snapshot, paths, repeat, statements, counted)
    finally:
        event.remove(Engine, "before_cursor_execute", count)


def _measured(
    snapshot: Path,
    paths: list[str],
    repeat: int,
    statements: list[int],
    counted: Callable[[ASGIApp], ASGIApp],
) -> dict[str, Reading]:
    from fastapi.testclient import TestClient

    from solarr.api.app import create_app

    results: dict[str, Reading] = {}
    with tempfile.TemporaryDirectory() as work:
        database = copy_snapshot(snapshot, Path(work))
        app = create_app(database, _API_KEY)
        with TestClient(counted(app)) as client:
            # Background services would write to the copy and contend with
            # the reads mid-measurement; a base revision may lack some.
            runtime = app.state.runtime
            for name in ("scheduler", "acquisition_monitor", "search_operations"):
                service = cast(_Stoppable | None, getattr(runtime, name, None))
                if service is not None:
                    service.shutdown()
            headers = {"X-Api-Key": _API_KEY}
            for path in paths:
                response = client.get(path, headers=headers)  # warm the host's caches
                timings: list[float] = []
                for _ in range(repeat):
                    statements[0] = 0
                    started = time.perf_counter()
                    response = client.get(path, headers=headers)
                    timings.append(time.perf_counter() - started)
                results[path] = {
                    "seconds": statistics.median(timings),
                    "statements": statements[0],
                    "status": response.status_code,
                    "digest": hashlib.sha256(response.content).hexdigest(),
                }
    return results


def _measure_base(base: str, snapshot: Path, paths: list[str], repeat: int) -> dict[str, Reading]:
    with tempfile.TemporaryDirectory() as work:
        tree = Path(work) / "tree"
        subprocess.run(
            ["git", "-C", str(REPOSITORY), "worktree", "add", "-q", "--detach", str(tree), base],
            check=True,
        )
        try:
            output = Path(work) / "base.json"
            environment = dict(os.environ)
            environment["PYTHONPATH"] = os.pathsep.join(str(tree / part) for part in _SOURCES)
            subprocess.run(
                [
                    sys.executable,
                    __file__,
                    "--snapshot",
                    str(snapshot),
                    "--repeat",
                    str(repeat),
                    "--child",
                    str(output),
                    *paths,
                ],
                check=True,
                env=environment,
            )
            return json.loads(output.read_text())
        finally:
            subprocess.run(
                ["git", "-C", str(REPOSITORY), "worktree", "remove", "--force", str(tree)],
                check=False,
            )


def _cell(result: Reading | None) -> str:
    if result is None:
        return "-"
    return f"{result['seconds']:.3f}s {result['statements']:>5}q {result['status']}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--snapshot", type=Path, help="defaults to the latest snapshot")
    parser.add_argument("--base", help="also run this revision and compare bodies")
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--titles", type=int, default=3, help="titles per selection")
    parser.add_argument("--child", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("paths", nargs="*", help=argparse.SUPPRESS)
    arguments = parser.parse_args(argv)
    snapshot = arguments.snapshot or latest()
    if snapshot is None:
        print("no snapshot; run: uv run tools/prod_snapshot.py fetch", file=sys.stderr)
        return 1
    if arguments.child is not None:
        arguments.child.write_text(json.dumps(measure(snapshot, arguments.paths, arguments.repeat)))
        return 0
    paths = reads(titles(snapshot, arguments.titles))
    current = measure(snapshot, paths, arguments.repeat)
    base: dict[str, Reading] = {}
    if arguments.base:
        base = _measure_base(arguments.base, snapshot, paths, arguments.repeat)
    differs = 0
    width = max(len(path) for path in paths)
    header = f"{'read':<{width}}  {'now':>18}"
    if arguments.base:
        header += f"  {arguments.base:>18}  body"
    print(header)
    for path in paths:
        line = f"{path:<{width}}  {_cell(current[path]):>18}"
        if arguments.base:
            previous = base.get(path)
            same = previous is not None and previous["digest"] == current[path]["digest"]
            differs += not same
            line += f"  {_cell(previous):>18}  {'same' if same else 'DIFFERS'}"
        print(line)
    if differs:
        print(f"{differs} read(s) answer differently from {arguments.base}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

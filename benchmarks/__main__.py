"""Time household user flows end to end, optionally against a base revision.

    uv run python -m benchmarks                         # the working tree
    uv run python -m benchmarks --base main             # and main, compared
    uv run python -m benchmarks --save now.json         # keep the results
    uv run python -m benchmarks --against then.json     # compare with kept ones

A fresh host is seeded with a synthetic library of ``--titles`` titles (nine
movies to one series, a tenth of the movies already imported) through the same
discovery-and-add requests the web UI sends. Every flow then runs once to warm
the host and ``--repeat`` more times on targets no earlier run touched. Each
step reports its median and slowest time and its SQL statement count. A
restart is timed separately over a copy of the seeded database.

With ``--base`` the same flows, from this tree, run against that revision's
application in a temporary worktree, each side in its own process, and steps
whose median moved by more than ``--threshold`` are marked.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import TypedDict, cast

REPOSITORY = Path(__file__).resolve().parent.parent

_SOURCES = (
    "src",
    "packages/parser/src",
    "packages/plugin-api/src",
    "packages/cli/src",
    "packages/sdk-python/src",
)


class Step(TypedDict):
    seconds: list[float]
    statements: list[int | None]


class Results(TypedDict):
    meta: dict[str, object]
    seed_seconds: float
    steps: dict[str, Step]
    errors: dict[str, str]


def _progress(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def measure(titles: int, repeat: int, selected: list[str], *, server: bool = False) -> Results:
    from benchmarks import flows

    scale = flows.Scale.of(titles)
    if repeat + 1 > flows.iterations(scale):
        raise SystemExit(f"{titles} titles hold {flows.iterations(scale) - 1} repeats at most")
    recorder = flows.Recorder()
    errors: dict[str, str] = {}
    with tempfile.TemporaryDirectory(prefix="solarr-bench-") as directory:
        work = Path(directory)
        library, downloads = work / "library", work / "downloads"
        database = work / "solarr.db"
        with flows.StatementCounter() as counter:
            with flows.started(database, library, counter, server=server) as (client, runtime):
                host = flows.Host(client, library, recorder, counter, flows.Seeded([], []), runtime)
                flows.configure(host, downloads)
                seeding = time.perf_counter()
                flows.seed(host, scale, _progress)
                seed_seconds = time.perf_counter() - seeding
                _progress(f"seeded in {seed_seconds:.1f}s; running {len(selected)} flows")
                for iteration in range(repeat + 1):
                    recorder.recording = iteration > 0  # the first run warms the host
                    for name in selected:
                        if name in errors:
                            continue
                        host.flow = name
                        try:
                            flows.FLOWS[name](host, iteration)
                            flows.settle(host)
                        except Exception as error:  # noqa: BLE001 — any failure is the flow's
                            errors[name] = f"{type(error).__name__}: {error}"
                            _progress(f"{name} failed: {errors[name]}")
                            # Earlier iterations' samples would read as a full measurement.
                            for step in [s for s in recorder.samples if s.startswith(f"{name}/")]:
                                del recorder.samples[step]
            for _ in range(repeat):
                flows.cold_start(database, library, work, recorder, counter, server=server)
    return {
        "meta": {
            "titles": titles,
            "movies": scale.movies,
            "series": scale.series,
            "repeat": repeat,
            "transport": "uvicorn" if server else "asgi",
            "revision": _revision(),
            "python": platform.python_version(),
            "machine": f"{platform.system()} {platform.machine()}, {os.cpu_count()} cpus",
        },
        "seed_seconds": seed_seconds,
        "steps": {
            name: {
                "seconds": [sample.seconds for sample in samples],
                "statements": [sample.statements for sample in samples],
            }
            for name, samples in recorder.samples.items()
        },
        "errors": errors,
    }


def _revision() -> str:
    def git(*arguments: str) -> str:
        return subprocess.run(
            ["git", *arguments], capture_output=True, text=True, check=False
        ).stdout.strip()

    head = git("rev-parse", "--short", "HEAD") or "unknown"
    return f"{head}+dirty" if git("status", "--porcelain", "--untracked-files=no") else head


def _in_child(tree: Path | None, arguments: list[str], output: Path) -> Results:
    """One side measured in its own process; ``tree`` supplies the application."""

    # The flows import payloads that are no videos, which a found ffprobe refuses.
    environment = dict(os.environ) | {"SOLARR_FFPROBE": "none"}
    if tree is not None:
        environment["PYTHONPATH"] = os.pathsep.join(str(tree / part) for part in _SOURCES)
    subprocess.run(
        [sys.executable, "-m", "benchmarks", *arguments, "--child", str(output)],
        check=True,
        env=environment,
        # The flows and the test fakes they reuse come from this tree; only
        # ``solarr`` and its packages come from ``tree``.
        cwd=REPOSITORY,
    )
    return cast(Results, json.loads(output.read_text()))


def _label(tree: Path) -> str:
    """The checkout's revision, marked dirty when its working tree has changes."""

    def git(*arguments: str) -> str:
        return subprocess.run(
            ["git", "-C", str(tree), *arguments], capture_output=True, text=True, check=False
        ).stdout.strip()

    head = git("rev-parse", "--short", "HEAD") or "unknown"
    dirty = git("status", "--porcelain", "--untracked-files=no")
    return f"{head}+dirty ({tree})" if dirty else f"{head} ({tree})"


def _compared(base: str, arguments: list[str], subject: Path | None) -> tuple[Results, Results]:
    with tempfile.TemporaryDirectory(prefix="solarr-bench-base-") as directory:
        work = Path(directory)
        tree = work / "tree"
        subprocess.run(
            ["git", "-C", str(REPOSITORY), "worktree", "add", "-q", "--detach", str(tree), base],
            check=True,
        )
        try:
            _progress(f"measuring {subject or 'the working tree'}")
            current = _in_child(subject, arguments, work / "current.json")
            if subject is not None:
                current["meta"]["revision"] = _label(subject)
            _progress(f"measuring {base}")
            previous = _in_child(tree, arguments, work / "base.json")
        finally:
            subprocess.run(
                ["git", "-C", str(REPOSITORY), "worktree", "remove", "--force", str(tree)],
                check=False,
            )
        previous["meta"]["revision"] = base
        return current, previous


# -- report -------------------------------------------------------------------


def _median_ms(step: Step) -> float:
    return statistics.median(step["seconds"]) * 1000


def _cell(step: Step | None) -> str:
    if step is None:
        return "-"
    slowest = max(step["seconds"]) * 1000
    counted = [count for count in step["statements"] if count is not None]
    statements = f"{int(statistics.median(counted)):6d}" if counted else f"{'-':>6}"
    return f"{_median_ms(step):8.1f} {slowest:8.1f} {statements}"


def report(current: Results, base: Results | None, threshold: float, floor_ms: float) -> int:
    """Print the table; return how many steps got slower than the threshold."""

    meta = current["meta"]
    print(
        f"{meta['titles']} titles ({meta['movies']} movies, {meta['series']} series), "
        f"{meta['repeat']} repeats, {meta['machine']}, Python {meta['python']}"
        + (", served by uvicorn" if meta.get("transport") == "uvicorn" else "")
    )
    print(f"seeded in {current['seed_seconds']:.1f}s at {meta['revision']}")
    names = list(current["steps"])
    if base is not None:
        names += [name for name in base["steps"] if name not in current["steps"]]
    width = max((len(name) for name in names), default=4)
    columns = f"{'median':>8} {'slowest':>8} {'stmts':>6}"
    header = f"{'step (ms)':<{width}}  {columns}"
    if base is not None:
        header += f"  | {base['meta']['revision']!s:^24} |  change"
    print(header)
    slower = 0
    flow = ""
    totals: dict[str, list[float]] = {}
    for name in names:
        this, that = current["steps"].get(name), None if base is None else base["steps"].get(name)
        group = name.split("/", 1)[0]
        if group != flow:
            flow = group
            print(f"{'':-<{len(header)}}")
        line = f"{name:<{width}}  {_cell(this)}"
        if base is not None:
            line += f"  | {_cell(that)} |"
            if this is not None and that is not None:
                now, then = _median_ms(this), _median_ms(that)
                totals.setdefault(group, [0.0, 0.0])
                totals[group][0] += now
                totals[group][1] += then
                change = (now - then) / then if then else 0.0
                mark = ""
                if abs(now - then) >= floor_ms and abs(change) > threshold:
                    mark = "  SLOWER" if change > 0 else "  faster"
                    slower += change > 0
                line += f" {change:+7.1%}{mark}"
        print(line)
    if totals:
        print(f"{'':-<{len(header)}}")
        for group, (now, then) in totals.items():
            change = (now - then) / then if then else 0.0
            print(
                f"{group + ' total':<{width}}  {now:8.1f}{'':16}  | {then:8.1f}{'':16} | {change:+7.1%}"
            )
    for side in (current, base):
        if side is None:
            continue
        for name, message in side["errors"].items():
            print(f"{name} FAILED at {side['meta']['revision']}: {message}", file=sys.stderr)
    return slower


def main(argv: list[str] | None = None) -> int:
    from benchmarks.flows import FLOWS

    parser = argparse.ArgumentParser(
        prog="python -m benchmarks", description=(__doc__ or "").split("\n\n")[0]
    )
    parser.add_argument("--titles", type=int, default=1000, help="library size (default 1000)")
    parser.add_argument("--repeat", type=int, default=5, help="timed runs per flow (default 5)")
    parser.add_argument(
        "--flow", action="append", choices=list(FLOWS), help="run only these flows (repeatable)"
    )
    parser.add_argument("--base", help="also measure this revision and compare")
    parser.add_argument(
        "--tree",
        type=Path,
        help="measure the application in this checkout, working-tree changes included",
    )
    parser.add_argument("--against", type=Path, help="compare with results saved by --save")
    parser.add_argument("--save", type=Path, help="write this run's results as JSON")
    parser.add_argument(
        "--threshold", type=float, default=0.15, help="relative change to mark (default 0.15)"
    )
    parser.add_argument(
        "--floor-ms", type=float, default=2.0, help="ignore changes smaller than this (default 2)"
    )
    parser.add_argument(
        "--fail-on-regression", action="store_true", help="exit 2 when a step got slower"
    )
    parser.add_argument(
        "--server",
        action="store_true",
        help="serve the host with uvicorn on a local port instead of in-process ASGI",
    )
    parser.add_argument("--child", type=Path, help=argparse.SUPPRESS)
    arguments = parser.parse_args(argv)
    selected: list[str] = arguments.flow or list(FLOWS)
    if arguments.child is not None:
        results = measure(arguments.titles, arguments.repeat, selected, server=arguments.server)
        arguments.child.write_text(json.dumps(results))
        return 0
    if arguments.base and arguments.against:
        parser.error("--base and --against are alternatives")
    base: Results | None = None
    if arguments.base:
        passed = [
            "--titles",
            str(arguments.titles),
            "--repeat",
            str(arguments.repeat),
            *(["--server"] if arguments.server else []),
        ]
        for name in arguments.flow or ():
            passed += ["--flow", name]
        current, base = _compared(arguments.base, passed, arguments.tree)
    else:
        if arguments.tree is not None:
            passed = [
                "--titles",
                str(arguments.titles),
                "--repeat",
                str(arguments.repeat),
                *(["--server"] if arguments.server else []),
            ]
            for name in arguments.flow or ():
                passed += ["--flow", name]
            with tempfile.TemporaryDirectory(prefix="solarr-bench-") as directory:
                current = _in_child(arguments.tree, passed, Path(directory) / "tree.json")
            current["meta"]["revision"] = _label(arguments.tree)
        else:
            current = measure(arguments.titles, arguments.repeat, selected, server=arguments.server)
        if arguments.against:
            base = cast(Results, json.loads(arguments.against.read_text()))
            # Results saved before transports existed were all in-process ASGI.
            held = {"transport": "asgi"} | base["meta"]
            for setting in ("titles", "repeat", "transport"):
                if held.get(setting) != current["meta"][setting]:
                    _progress(
                        f"warning: {arguments.against} ran with {setting}="
                        f"{held.get(setting)}, this run with {current['meta'][setting]}"
                    )
    if arguments.save:
        arguments.save.write_text(json.dumps(current, indent=1))
    slower = report(current, base, arguments.threshold, arguments.floor_ms)
    failed = bool(current["errors"]) or (base is not None and bool(base["errors"]))
    if failed:
        return 1
    return 2 if slower and arguments.fail_on_regression else 0


if __name__ == "__main__":
    raise SystemExit(main())

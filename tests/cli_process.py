"""One long-lived ``solarr`` CLI process that answers many invocations in turn.

Starting ``python -m solarr.cli`` costs about 0.8 s of interpreter start and
imports, which tests that drive a host through hundreds of commands pay on
every call. This process pays it once: each request runs
``solarr.cli.main`` with its own arguments, environment and standard streams,
and answers with what a fresh process would have left: exit status, stdout and
stderr. The host stays in the test's process, so the CLI still reaches it over
real HTTP from another process.

What it does not give is a fresh interpreter per call. Tests of signals, of
output that streams while a command runs, or of the ``python -m`` entry point
itself start a real process instead. State a process keeps also carries from
one call to the next: module caches, warnings already shown, the working
directory; and ``atexit`` handlers never run.

Run as ``python -m tests.cli_process``. Requests and answers are one JSON
object per line on the inherited stdin and stdout, which the process moves off
descriptors 0 and 1 first, so nothing else written there can corrupt them.
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import traceback
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import IO, cast


def _serve() -> None:
    requests = os.fdopen(os.dup(0), "r", encoding="utf-8")
    answers = os.fdopen(os.dup(1), "w", encoding="utf-8")
    devnull = os.open(os.devnull, os.O_RDWR)
    # Not a terminal, as a captured process's stdout is not: argparse wraps at 80.
    os.dup2(devnull, 0)
    os.dup2(devnull, 1)

    from solarr import cli

    for line in requests:
        request = json.loads(line)
        answers.write(json.dumps(_invoke(cli.__file__, cli.main, request)) + "\n")
        answers.flush()


def _invoke(
    program: str, main: Callable[[list[str]], int], request: Mapping[str, object]
) -> dict[str, object]:
    arguments = cast(list[str], request["arguments"])
    stdout, stderr = io.BytesIO(), io.BytesIO()
    streams = (sys.stdin, sys.stdout, sys.stderr, sys.argv)
    os.environ.clear()
    os.environ.update(cast(dict[str, str], request["environment"]))
    # Each with a binary ``buffer`` and universal newlines, as a real process has.
    sys.stdin = io.TextIOWrapper(io.BytesIO(cast(str, request["stdin"]).encode()), encoding="utf-8")
    out = io.TextIOWrapper(stdout, encoding="utf-8")
    err = io.TextIOWrapper(stderr, encoding="utf-8", write_through=True)
    sys.stdout, sys.stderr = out, err
    sys.argv = [program, *arguments]
    try:
        returncode = (main(list(arguments)) or 0) & 0xFF
    except SystemExit as exit_:
        code = exit_.code
        if code is None or isinstance(code, int):
            returncode = (code or 0) & 0xFF
        else:
            print(code, file=sys.stderr)
            returncode = 1
    except Exception:  # noqa: BLE001 - reported as the interpreter would, below
        # As the interpreter reports an uncaught exception before exiting 1.
        traceback.print_exc()
        returncode = 1
    finally:
        sys.stdin, sys.stdout, sys.stderr, sys.argv = streams
        # Flushed at exit, as a block-buffered pipe is; detached, a wrapper no
        # longer closes its buffer when it is collected.
        out.flush()
        out.detach()
        err.detach()
    return {
        "returncode": returncode,
        # As ``text=True`` decodes a real process's output.
        "stdout": _text(stdout.getvalue()),
        "stderr": _text(stderr.getvalue()),
    }


def _text(output: bytes) -> str:
    return output.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")


class CliProcess:
    """The client side: answers ``run`` as ``subprocess.run`` of the CLI would."""

    def __init__(self) -> None:
        self._process = self._start()

    @staticmethod
    def _start() -> subprocess.Popen[str]:
        return subprocess.Popen(
            (sys.executable, "-m", "tests.cli_process"),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            # ``tests`` is importable from the repository root only.
            cwd=Path(__file__).resolve().parents[1],
        )

    def run(
        self, *arguments: str, environment: Mapping[str, str], stdin: str | None = None
    ) -> subprocess.CompletedProcess[str]:
        if self._process.poll() is not None:
            # It died under an earlier test, which reported it; spare this one.
            self._process.communicate()
            self._process = self._start()
        requests = cast(IO[str], self._process.stdin)
        answers = cast(IO[str], self._process.stdout)
        request = {
            "arguments": arguments,
            "environment": dict(environment),
            "stdin": stdin or "",
        }
        requests.write(json.dumps(request) + "\n")
        requests.flush()
        line = answers.readline()
        if not line:
            raise RuntimeError(f"the CLI process exited with {self._process.wait()}")
        answer = json.loads(line)
        return subprocess.CompletedProcess(
            (sys.executable, "-m", "solarr.cli", *arguments),
            cast(int, answer["returncode"]),
            cast(str, answer["stdout"]),
            cast(str, answer["stderr"]),
        )

    def close(self) -> None:
        cast(IO[str], self._process.stdin).close()
        try:
            self._process.wait(timeout=30)
        except subprocess.TimeoutExpired:
            self._process.kill()
            self._process.wait()
        cast(IO[str], self._process.stdout).close()


if __name__ == "__main__":
    _serve()

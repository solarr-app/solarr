"""Generate the Python SDK from the native OpenAPI document, or fail when it is stale."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]
DOCUMENT = REPOSITORY / "src" / "solarr" / "openapi.json"
CONFIG = REPOSITORY / "packages" / "sdk-python" / "generator.yaml"
CHECKED_IN = REPOSITORY / "packages" / "sdk-python" / "src" / "solarr_sdk"


def _generate(output: Path) -> None:
    """Write the package to ``output``, which the generator must create itself."""

    # Its formatting hooks find ruff on PATH and are only warned about when it is missing.
    tools = f"{Path(sys.executable).parent}{os.pathsep}{os.environ['PATH']}"
    # Two poster routes answer image/*, which the generator leaves out with a warning.
    subprocess.run(
        (
            sys.executable,
            "-m",
            "openapi_python_client",
            "generate",
            "--path",
            str(DOCUMENT),
            "--config",
            str(CONFIG),
            "--meta",
            "none",
            "--output-path",
            str(output),
            "--overwrite",
        ),
        cwd=REPOSITORY,
        env={**os.environ, "PATH": tools},
        check=True,
        capture_output=True,
    )


def _files(root: Path) -> dict[Path, bytes]:
    return {
        path.relative_to(root): path.read_bytes()
        for path in root.rglob("*")
        if path.is_file() and not {"__pycache__", ".ruff_cache"} & set(path.parts)
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="fail instead of updating stale output"
    )
    arguments = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="solarr-python-sdk-") as temporary:
        generated = Path(temporary) / "solarr_sdk"
        try:
            _generate(generated)
        except subprocess.CalledProcessError as error:
            print(f"{error.stdout!r}\n{error.stderr!r}")
            return 1
        if arguments.check:
            if _files(CHECKED_IN) != _files(generated):
                print(f"{CHECKED_IN} is stale; run `uv run python {Path(__file__).name}`")
                return 1
            return 0
        shutil.rmtree(CHECKED_IN)
        shutil.copytree(
            generated, CHECKED_IN, ignore=shutil.ignore_patterns("__pycache__", ".ruff_cache")
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

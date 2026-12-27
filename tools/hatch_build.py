"""Compile the frontend immediately before Hatch assembles an application wheel."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

from hatchling.builders.hooks.plugin.interface import BuildHookInterface

_ROUTE_TIMESTAMP = re.compile(rb',u:\d+,s:"success"')


def _prefix_prerendered_assets(index: bytes, base_path: str) -> bytes:
    """Apply Vite's base to every absolute asset URL TanStack prerender emits."""

    prefix = base_path.rstrip("/")
    if not prefix:
        return index
    rewritten = index.replace(b'"/assets/', f'"{prefix}/assets/'.encode())
    if b'"/assets/' in rewritten:
        raise RuntimeError("frontend index retains root-only asset URLs")
    return rewritten


def _require_compiled_prefix(client: Path, base_path: str) -> None:
    """Fail when the browser bundle was compiled without the deployment prefix.

    The index is prefixed after the build, so it cannot show whether the
    prefix reached the compiler; the router's base lives in the scripts.
    """

    prefix = base_path.rstrip("/")
    if not prefix:
        return
    literal = prefix.encode()
    if not any(literal in script.read_bytes() for script in (client / "assets").glob("*.js")):
        msg = f"frontend scripts were compiled without the deployment prefix {prefix}"
        raise RuntimeError(msg)


class CustomBuildHook(BuildHookInterface):
    """Build and validate the browser client included in application wheels."""

    def initialize(self, version: str, build_data: dict[str, object]) -> None:
        del version, build_data
        repository = Path(self.root)
        # pnpm follows the exact packageManager version declared at the root.
        subprocess.run(
            ("pnpm", "install", "--frozen-lockfile"),
            cwd=repository,
            check=True,
        )
        # Vite+ isolates cached tasks' environment by default and fingerprints
        # SOLARR_WEB_BASE_PATH via frontend/vite.config.ts, so the wheel build
        # replays the pre-push gate's build when nothing changed.
        subprocess.run(
            (repository / "node_modules" / ".bin" / "vp", "-C", "frontend", "run", "build"),
            cwd=repository,
            check=True,
        )

        client = repository / "src" / "solarr" / "web" / "client"
        index = client / "index.html"
        # Run as a script: Hatch loads this file alone, without tools/ to import from.
        checked = subprocess.run(
            (sys.executable, repository / "tools" / "check_frontend_artifact.py"),
            check=False,
            stdout=subprocess.PIPE,
            text=True,
        )
        if checked.returncode != 0:
            raise RuntimeError(checked.stdout.strip() or "the frontend output check failed")
        canonical, replacements = _ROUTE_TIMESTAMP.subn(b',u:0,s:"success"', index.read_bytes())
        if replacements != 1:
            msg = "frontend index does not contain exactly one TanStack route timestamp"
            raise RuntimeError(msg)
        canonical = _prefix_prerendered_assets(
            canonical, os.environ.get("SOLARR_WEB_BASE_PATH", "")
        )
        index.write_bytes(canonical)
        _require_compiled_prefix(client, os.environ.get("SOLARR_WEB_BASE_PATH", ""))

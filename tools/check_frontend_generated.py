"""Fail when the checked-in TypeScript client is stale."""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path


def _files(root: Path) -> dict[Path, bytes]:
    return {path.relative_to(root): path.read_bytes() for path in root.rglob("*") if path.is_file()}


def main() -> int:
    repository = Path(__file__).resolve().parents[1]
    generator = repository / "frontend" / "node_modules" / ".bin" / "openapi-ts"
    checked_in = repository / "frontend" / "src" / "api" / "generated"
    if not generator.is_file():
        print("frontend dependencies are absent; run `vp install` first")
        return 1

    with tempfile.TemporaryDirectory(prefix="solarr-generated-") as temporary:
        generated = Path(temporary)
        subprocess.run(
            (
                str(generator),
                "--input",
                "./src/solarr/openapi.json",
                "--output",
                str(generated),
                "--client",
                "@hey-api/client-fetch",
                "--silent",
            ),
            cwd=repository,
            check=True,
        )
        if _files(checked_in) != _files(generated):
            print("frontend/src/api/generated is stale; run `pnpm --dir frontend generate:api`")
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Generate the deterministic valid MKV used by the live subtitle gate."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

PAYLOAD_SIZE = 65536
SUBTITLE_TEXT = "The controlled embedded English subtitle."


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: make_media.py RUNTIME_DIR", file=sys.stderr)
        return 2
    directory = Path(sys.argv[1]) / "fixture"
    directory.mkdir(parents=True, exist_ok=True)
    subtitle = directory / "embedded.srt"
    movie = directory / "blade-runner.mkv"
    subtitle.write_text(f"1\n00:00:00,000 --> 00:00:00,800\n{SUBTITLE_TEXT}\n")
    subprocess.run(
        (
            "ffmpeg",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=160x90:d=1",
            "-f",
            "srt",
            "-i",
            str(subtitle),
            "-map",
            "0:v:0",
            "-map",
            "1:0",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-crf",
            "35",
            "-c:s",
            "srt",
            "-metadata:s:s:0",
            "language=eng",
            "-y",
            str(movie),
        ),
        check=True,
    )
    size = movie.stat().st_size
    if size > PAYLOAD_SIZE:
        raise RuntimeError(f"generated fixture is {size} bytes; maximum is {PAYLOAD_SIZE}")
    with movie.open("ab") as handle:
        handle.write(b"\0" * (PAYLOAD_SIZE - size))
    print(f"generated {movie} ({movie.stat().st_size} bytes, embedded English subrip)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

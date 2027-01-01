### Fixed

- When `ffprobe` exits non-zero without stderr at `-v error` (for example, older FFmpeg builds that report unsupported codecs only at warning level), Solarr retries once at `-v warning` to surface the real diagnostic message instead of only `ffprobe exited 1`.
- Repeated pre-import `ffprobe` failures on an unchanged file now back off exponentially instead of re-probing and logging a warning every minute, while retrying immediately if the file or `ffprobe` changes and keeping the held status visible in the queue.

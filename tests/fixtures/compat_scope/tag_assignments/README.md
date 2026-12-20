# Tag assignment capture — 2026-09-25

Captured from the pinned images in `docker/compat-capture/compose.yaml`:
Sonarr **4.0.19.2979**, Radarr **6.3.0.10514**. These are disposable local
hosts seeded with the driver's synthetic library, with no download searches.
The JSON records include each complete PUT request/response and GET tag readback.

Both hosts returned 202 for known tags, omitted tags, empty tags and an unknown
numeric tag. Omission clears the set. Unknown IDs survive GET readback.
Native tag validation must not be inferred from these transport semantics.

Reproduce in an isolated worktree with free loopback ports 28989/27878:

```sh
SONARR_API_KEY=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb RADARR_API_KEY=cccccccccccccccccccccccccccccccc python3 docker/capture/arr_conf.py docker/compat-capture/runtime sonarr radarr
mkdir -p docker/compat-capture/runtime/media/tv docker/compat-capture/runtime/media/movies
docker compose -p solarr-backlog-tag-capture -f docker/compat-capture/compose.yaml up -d sonarr radarr
python3 - <<'PY'
import runpy
m = runpy.run_path('docker/compat-capture/drive.py')
for url in (m['SONARR'], m['RADARR']):
    m['wait_for'](url)
m['seed_library']()
PY
python3 docker/compat-capture/capture_tags.py
docker compose -p solarr-backlog-tag-capture -f docker/compat-capture/compose.yaml down
```

Use a fresh runtime directory for each capture; tag creation is intentionally
asserted to be new. No external accounts or credentials are included.

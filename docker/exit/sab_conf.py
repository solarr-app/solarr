"""Preseed a SABnzbd /config directory for the Phase 1D exit dossier.

SABnzbd needs a server and an API key before it will accept anything, and
its first-run wizard is interactive, so the dossier writes the whole
configuration instead of driving a browser. Everything here exists only
inside the throwaway compose network.
"""

from __future__ import annotations

import sys
from pathlib import Path

API_KEY = "d05a1e2f3c4b5a69788796a5b4c3d2e1"

CONFIG = f"""__version__ = 19
__encoding__ = utf-8
[misc]
host = 0.0.0.0
port = 8080
api_key = {API_KEY}
nzb_key = {API_KEY}
disable_api_key = 0
# The host header is validated against this list, and the dossier reaches
# SABnzbd by its compose service name.
host_whitelist = sabnzbd, localhost, 127.0.0.1
download_dir = /downloads/incomplete
complete_dir = /downloads/complete
dirscan_dir =
permissions =
check_new_rel = 0
auto_browser = 0
auto_disconnect = 1
enable_par_cleanup = 1
flat_unpack = 1
# No par2 or rar in the fixture payload, so repair and unpack have nothing
# to do; leaving them enabled keeps the run closer to a real install.
enable_filejoin = 1
enable_unrar = 1
enable_par2 = 1
sanitize_safe = 0
replace_spaces = 0
[logging]
log_level = 1
[servers]
[[usenet]]
name = usenet
host = usenet
port = 119
timeout = 60
username = solarr
password = solarr
connections = 2
ssl = 0
enable = 1
optional = 0
retention = 0
priority = 0
[categories]
[[*]]
name = *
dir =
priority = 0
"""


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: sab_conf.py <config-dir>", file=sys.stderr)
        return 1
    target = Path(sys.argv[1])
    target.mkdir(parents=True, exist_ok=True)
    destination = target / "sabnzbd.ini"
    destination.write_text(CONFIG)
    print(f"wrote {destination}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

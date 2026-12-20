"""Give Overseerr the admin row its own setup wizard would create.

Overseerr's wizard signs the first administrator in through Plex or Jellyfin, so
an unattended capture cannot complete it. Overseerr's API-key path resolves the
administrator from its own ``user`` table, so writing that one row is all the
capture needs — no patch, no fork, no account. Overseerr creates the schema on
first start; this runs after that and before the driver.

Stdlib only; runs on the host while Overseerr is stopped.
"""

from __future__ import annotations

import sqlite3
import sys

EMAIL = "capture@example.invalid"
ADMIN_PERMISSION = 2
LOCAL_USER = 2


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: seed_overseerr_admin.py DB_PATH", file=sys.stderr)
        return 2
    connection = sqlite3.connect(sys.argv[1])
    with connection:
        existing = connection.execute("select id from user").fetchall()
        if existing:
            print(f"overseerr already has {len(existing)} user(s)")
            return 0
        _ = connection.execute(
            "insert into user (id, email, username, permissions, avatar, userType)"
            " values (1, ?, 'capture', ?, '', ?)",
            (EMAIL, ADMIN_PERMISSION, LOCAL_USER),
        )
    connection.close()
    print("seeded the overseerr admin row")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Preseed a qBittorrent /config directory with known WebUI credentials.

qBittorrent stores the WebUI password as PBKDF2-HMAC-SHA512 (100000
iterations, 16-byte salt, 64-byte key) in ``@ByteArray(salt:key)`` base64
form. A fixed salt keeps the tracer deterministic; the credentials exist
only inside the throwaway compose network.
"""

from __future__ import annotations

import base64
import hashlib
import sys
from pathlib import Path

USERNAME = "admin"
PASSWORD = "solarr-tracer"
_SALT = bytes.fromhex("536f6c6172723143335472616365722e")


def password_hash() -> str:
    key = hashlib.pbkdf2_hmac("sha512", PASSWORD.encode(), _SALT, 100000, dklen=64)
    salt_b64 = base64.b64encode(_SALT).decode()
    key_b64 = base64.b64encode(key).decode()
    return f"@ByteArray({salt_b64}:{key_b64})"


CONF_TEMPLATE = """[LegalNotice]
Accepted=true

[BitTorrent]
Session\\DefaultSavePath=/downloads
Session\\TempPathEnabled=false

[Preferences]
WebUI\\Username={username}
WebUI\\Password_PBKDF2="{password_hash}"
WebUI\\Port=8080
WebUI\\CSRFProtection=false
WebUI\\HostHeaderValidation=false
WebUI\\LocalHostAuth=false
"""


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: qbt_conf.py <config-dir>", file=sys.stderr)
        return 1
    target = Path(sys.argv[1]) / "qBittorrent"
    target.mkdir(parents=True, exist_ok=True)
    conf = CONF_TEMPLATE.format(username=USERNAME, password_hash=password_hash())
    (target / "qBittorrent.conf").write_text(conf)
    print(f"wrote {target / 'qBittorrent.conf'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

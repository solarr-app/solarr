# Security policy

Solarr holds credentials for your indexers, download clients and media
servers, and its API key controls your library. Please report security
problems privately so they can be fixed before they are public.

## Reporting a vulnerability

Use GitHub's private reporting: on the repository's **Security** tab, choose
**Report a vulnerability**. Without a GitHub account, email
pony-define-scroll@duck.com instead. Do not open a public issue or discussion
for a vulnerability.

Include what you can of:

- the Solarr version (System → Status, or the startup log line) and how it
  is deployed (Docker, behind a reverse proxy, exposed to the internet);
- what an attacker can do, and what they need first (network access, an
  account, a role, the API key);
- steps or a proof of concept that reproduce it.

Solarr is maintained by volunteers. Expect an acknowledgement within about a
week. Fixes are released as a patch version, and the advisory is published
once a fixed release is available, crediting you unless you prefer otherwise.

## Supported versions

Before 1.0, only the latest release receives security fixes. Upgrade to it
before reporting, if you can.

## Scope

In scope: the Solarr application, its native and compatibility APIs, the web
client, the container image, `solarr-parser` and `solarr-plugin-api`.

Out of scope: vulnerabilities in third-party plugins (report them to their
authors), in the services Solarr talks to, and deployments that expose Solarr
without the protections the README describes (an administrator account, TLS at
the reverse proxy, `SOLARR_PUBLIC_ORIGIN` set to the browser-facing origin, and
keeping the default `127.0.0.1` Compose binding or proxy protections against
logging compatibility `?apikey=` / `?access_token=` query parameters).

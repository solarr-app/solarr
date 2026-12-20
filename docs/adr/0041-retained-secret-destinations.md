# ADR-0041: Bind retained secrets to their recipients

Status: accepted (2026-09-11).

An API caller can manage an instance without knowing its stored credentials.
Retaining a credential must not authorize sending it to a different server.
Response redaction alone does not prevent this disclosure.

The pure plugin contract adds optional `ConfigField.destination_fields` metadata
on secret fields. Every reference names a distinct, existing non-secret field.
The generic lifecycle checks these destinations before copying stored secrets
and before invoking a plugin factory. Both omitted destinations remain unchanged;
adding or removing one requires a replacement credential. Supplied destinations
must be valid HTTP(S) URLs without userinfo and have identical normalized scheme,
hostname and effective port. Path/query corrections on that origin remain allowed.
For existing manifests without metadata, all non-secret configuration must remain
identical when retaining a secret. Instance name and enablement are unaffected.

Built-in indexer and download-client credentials bind to `url`; TMDB and TVDB
credentials bind to `base_url`; the compatibility webhook secret binds to `url`. Optional default endpoints remain plugin-owned;
the host does not infer adapter defaults. Image URLs do not receive credentials.
Credential-bearing built-in HTTP requests refuse cross-origin redirects before
issuing the redirected request. The shared pure `http_origin` function is exported
by `solarr-plugin-api`, preserving builtin isolation from application modules. Anonymous metadata, webhook probes, and torrent downloads retain their existing
redirect behavior.

This is a backward-compatible contract extension with fail-closed retention for
unannotated plugins, not a sandbox for installed plugin code. External plugins
remain trusted code under ADR-0018 and must accurately declare recipients and
protect credential-bearing redirects. Explicit replacement credentials establish
a new destination; silently retained credentials do not.

Regression coverage proves rejection before activation, unchanged persistence,
same-origin correction, omitted defaults, manifest validation, and two-server
redirect containment. No schema migration or new runtime dependency is required.

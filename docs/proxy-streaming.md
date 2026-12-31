# Live updates through a proxy

Solarr's web UI learns of changes through a long-lived response, a server-sent event
stream at `/api/v1/events`. A reverse proxy that buffers responses holds it back. Nothing
breaks without it: pages are only less fresh.

## Let live updates through

Turn off response buffering for Solarr. Solarr asks for that with an
`X-Accel-Buffering: no` header, which nginx honours, but with two proxies in a row the
first one removes it, so configure each. If only the proxy nearest Solarr is yours and it
is nginx, `proxy_pass_header X-Accel-Buffering;` there hands the header on to the next one.
For nginx:

```nginx
location / {
    proxy_pass http://127.0.0.1:3018;
    proxy_http_version 1.1;
    proxy_buffering off;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;

    # SignalR, used by applications such as Bazarr
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection $connection_upgrade;
}
```

`$connection_upgrade` needs this once, in the `http` block:

```nginx
map $http_upgrade $connection_upgrade {
    default upgrade;
    ''      close;
}
```

Set `SOLARR_PUBLIC_ORIGIN` as well
([behind a reverse proxy](installation.md#behind-a-reverse-proxy)).

To check, ask for the stream through the proxy:

```bash
curl -iN -H "X-Api-Key: <key>" https://media.example.com/api/v1/events
```

The response headers should appear at once and a `: ping` line within 15 seconds. If
nothing does, run the same command against Solarr's own address: if it answers there, a proxy in between is still
buffering.

## Without live updates

The UI polls instead, while its tab is in the foreground:

| Page | Refreshes |
| --- | --- |
| Downloads | Every 5 seconds |
| A title with an acquisition showing | Every 15 seconds |
| Activity indicator and notices, on every page | Every 12 seconds |
| Library, Wanted, Calendar, History, Settings, other titles | When you open or reload them |

Your own changes always show at once. What another person or a background task changed can
be stale on the pages in the last row until you reload.

The design is in [ADR-0037](adr/0037-native-change-feed.md).

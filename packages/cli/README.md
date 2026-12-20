# solarr-cli

The `solarr` command: a client for a running Solarr host over its native API.

```bash
export SOLARR_URL=http://localhost:3018 SOLARR_API_KEY=...
solarr series list
```

[The command-line guide](../../docs/cli.md) covers every command. The package imports
nothing from the Solarr application. On a machine where the
application is installed too, the same `solarr` command also offers what needs
the host's own database: `serve`, `import`, `catalog`, `parse` and `--database`.

Part of the [Solarr](https://github.com/solarr-app/solarr) monorepo. See
[ADR-0072](../../docs/adr/0072-python-sdk-and-standalone-cli.md). License:
GPL-3.0-or-later.

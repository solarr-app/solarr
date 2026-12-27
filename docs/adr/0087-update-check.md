# ADR-0087: ask GitHub for newer releases when someone looks

- Status: accepted
- Date: 2026-12-27
- Issue: [#60](https://github.com/solarr-app/solarr/issues/60)
- Scope: `solarr.update_check`, `GET /api/v1/diagnostics/updates`,
  `/api/v1/settings/update-check`, `solarr updates`, System → Status
- Builds on: [ADR-0049](0049-host-diagnostics-and-health-checks.md) (host diagnostics)

## Context

System status showed the running version with nothing to compare it to. Solarr is
upgraded by hand from a checkout, so whoever runs it has to watch GitHub to learn of a
release. Each GitHub Release already holds its changelog section. Until now the host
contacted only services that the library needs.

## Decision

1. **The host asks, not the browser**, so the answer is shared by the page and the command
   line, and a reader's browser contacts nobody.
2. **Only when it is read.** No scheduled task asks, and nothing outside the page and
   `solarr updates` shows the answer. It is kept in memory for 6 hours. After a failure the
   host waits 15 minutes and keeps showing the last answer, marked as unconfirmed.
3. **On by default, with a setting to turn it off.** Off, no request is made. The request
   carries no version, key or identifier; GitHub sees the host's address, as any server does.
4. **Only stable `vX.Y.Z` releases count.** The other packages' tags, drafts and
   pre-releases are skipped. Versions are ordered as versions (PEP 440), so a development
   build is newer than the release it follows. A version below 0.1.0, the first release, is
   what a build without tags reports: it is told the latest release and not called behind.
5. **A failed check is not a health problem.** Nothing in the library depends on it.
6. **The notes stay Markdown in the API.** The web client reads only what the changelog uses
   and builds elements from it, so no text in a release can become markup or a link other
   than https. The page keeps them behind a closed **What's new** section, so the changelog
   shows only to someone who asks for it.

Sonarr and Radarr have the same information on *System → Updates*, with an install button
and a scheduled check. Solarr has no way to install itself, so it links to the
[upgrade steps](../installation.md#upgrade).

## Rejected

- **A notice in the navigation.** Harder to miss, but every install would then ask GitHub on
  a schedule. It can be added on top of this.
- **A health warning.** Running an older release is not a fault, and it would hide real ones.
- **The changelog in the package.** It cannot describe a release newer than itself.
- **A Markdown library.** The notes use five constructs.

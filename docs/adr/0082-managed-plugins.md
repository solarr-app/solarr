# ADR-0082: Managed plugins in their own folders on the data volume

Status: accepted (2026-12-20).
Amends: [ADR-0018](0018-server-plugin-host-before-prowlarr-sync.md) (where
plugin code comes from, and what a repeated plugin ID does) and
[ADR-0067](0067-out-of-process-plugin-execution.md) Decision 5 (contract
versions).
Builds on: ADR-0065 (plugin configuration schema), ADR-0072 (standalone CLI).

## Problem

Most people run Solarr in Docker. Adding a plugin there means owning a second
image, and every Solarr upgrade means rebuilding it. All plugins share one
Python environment, so two that need different versions of a dependency cannot
both work. A plugin that raises its settings version leaves saved connections
unusable.

## Decision

1. **Solarr manages plugins on the data volume.** `solarr plugin` adds, updates,
   rolls back and removes them; a restart applies the change. Plugins installed
   in the Python environment keep working.

2. **No API route installs, updates or removes code.** An API key held by a
   connected app must not become a way to run code. The commands run locally,
   refuse `--server` and `--database`, and do not open the database. Plugins
   remain trusted code: `add`, and an `update` that changes a version, ask for
   confirmation first.

3. **Each install is one immutable folder** under `SOLARR_PLUGINS_DIR`, holding
   the plugin, its dependencies and its built wheel:

   ```text
   plugins/
     plugins.json                 the list: the only file worth backing up
     .lock
     solarr-ntfy/
       1.2.0-4be1f0c93a7d2e58/    one install
       1.1.0-91d0c2e7b3f6a045/    the previous one
   ```

   A folder is completed elsewhere, synced and renamed into place before the
   list names it. It is never overwritten. Commands never delete one, because a
   running host may restart a worker from it; at its next start the host removes
   folders the list no longer names, except builds of a listed version for
   another Python or processor, which an older or newer Solarr uses. The lock
   admits one change at a time.

4. **uv is the only installer**, and installs dependencies from ready-made
   wheels only, so a plugin behaves the same with and without a compiler. It
   uses the package index uv is configured with.

5. **The contract package and the packages the worker runtime imports are
   shared.** The worker has loaded Solarr's copies before any plugin code runs,
   so a second copy could never be used. They are not installed in the folder;
   the plugin's declared ranges are checked against Solarr's copies, and an
   unmet range is refused by name.

6. **A managed plugin's folder travels with its factory reference.** The
   inspection child and the worker put it first on their import path. Nothing
   from it is imported in the host or the fork server, so two plugins can use
   different versions of one dependency.

7. **When a plugin ID appears more than once, the built-in wins, then a managed
   plugin, then the Python environment.** The ignored copy is reported by the
   Plugins health check. Two copies from the same place are both switched off,
   as before, because nothing says which one was meant.

8. **Settings are converted by the plugin, at start.** A definition may offer
   `upgrade_configuration(from_version, configuration)`. It runs in a child
   process of its own, from the plugin's folder, under the activation time
   limit, and its result is validated. The old
   settings and the new ones are stored in one transaction, so a rollback can
   restore the old. A missing or failing function stores nothing and leaves the
   connection unavailable. Kept settings hold secrets: no API returns them, and
   they are deleted with their connection.

9. **Solarr accepts the current contract version and the one before it**, the
   older with a health warning. When the contract becomes N+1, the contract
   package keeps version N's names working until N+2. Compatible additions do
   not change the version, so it stays 1.

A plugin problem never stops the host starting and never deletes settings.

## Alternatives considered

- **A plugin list built into the image.** Least to build, but every change is a
  rebuild, a broken plugin blocks an upgrade, and dependencies stay shared.
- **A drop-in folder.** Simplest to explain, but leaves dependencies, updates
  and compatibility checks to the user.
- **Installing from the web UI or API.** Turns any API key into code execution.
- **Keeping every repeated plugin ID switched off.** A Solarr release that adds
  a built-in would then break working connections.

## Consequences

- The image gains uv and git. Outside Docker, Linux is supported and uv is
  already required.
- Each plugin carries its own dependencies, so disk use grows with each one.
- Plugins cannot choose their own version of a shared package, and a Solarr
  upgrade can leave a declared range unmet. The host reports this at start.
- A managed folder can hold compiled code for one Python version; the host
  rebuilds it after an upgrade that changes Python, within two minutes for all
  rebuilds at a start. One whose folder is lost can be rebuilt only on the
  Python it was installed for.
- The contract package owes one version of backward compatibility.

# Solarr — Product direction

Solarr is unified household media management across movies, TV, and optional
media shelves (such as audiobooks), built around one host with two intentional
surfaces — a daily-driver Frontend (`/discover`, `/requests`) and a back-office
Manage console (`/library`, queue, calendar, activity history, and settings) —
plus native API/CLI clients and qualified Sonarr/Radarr compatibility surfaces.

## Focus

We are polishing a working product. Prioritize reliable household operation,
useful features, and clear daily workflows on desktop and phone. Maintainer
observations drive small improvements; missing host capabilities ship as
complete domain-to-UI slices.

Delivery priority is data integrity and recovery first, frequent task friction
and demonstrated adoption blockers next, then convenience and broader parity.
Scope and dependencies determine implementation; upstream screen layouts do
not determine product design.

## Where things live

| Need | Read or update |
| --- | --- |
| Pick work, report a bug, capture UX friction | [Issues](https://github.com/solarr-app/solarr/issues) |
| Develop a feature and record its decisions | [Development workflow](docs/development.md) |
| Change UI behavior or presentation | [DESIGN.md](DESIGN.md) |
| Understand module boundaries | [Architecture](docs/architecture.md) |
| Understand a consequential decision | [Decision records](docs/adr/README.md) |

## Product commitments

- Unify movie and TV workflows while keeping media-specific rules in their
  owning modules. Core policy and durable state belong to Python.
- Preserve supported ecosystem behavior. Compatibility claims name tested
  integrations, versions and workflows, with known limitations.
- Keep the parser independently consumable and integrations replaceable
  through public plugin contracts. Solarr remains one deployable host.
- Make migration and recovery understandable: preserve source data, report
  unsupported settings, explain failures and verify recovery on copied data.
- Design for accessibility, localization and bounded rendering from the first
  implementation, following DESIGN.md.

## Architectural direction

As acquisition, import, reorganization and cleanup grow, make four concepts
explicit: what the user wants, what exists, what work is underway, and what
needs intervention. This lets new workflows share reliable guarantees while
preserving media-specific behavior and one deployable host.

- Give substantial operations consistent identity, progress, retry, cancellation
  and restart guarantees. Keep recovery and durable state owned by each domain;
  search, transfers and filesystem imports need different recovery strategies.
- Distinguish catalog identity, desired library policy and physical inventory.
  Evolve asset ownership when cleanup or reorganization needs to reason about
  shared files, hardlinks and editions; qualify schema changes on copied data.
- Make plugin execution and availability guarantees explicit before broadening
  the external-plugin commitment. Evaluate supervised calls and adapter-state
  ownership separately from trust; process isolation alone is not a sandbox.
  Managed plugins install third-party plugins on the data volume, each with its
  own dependencies, and stay trusted code
  ([ADR-0082](docs/adr/0082-managed-plugins.md)).
- Connect user intent, operation, outcome and recovery in the domain
  workspaces. Host-owned projections should explain what needs
  attention, with native UI/CLI workflows and qualified compatibility adapters
  calling the same application capabilities.

Each direction becomes bounded design slices tracked as issues, which own
their priority and triggers. Start with operation guarantees, then apply them to selected journeys;
asset and plugin redesigns require their own evidence and ADRs. These directions
do not expand the v1 gate or replace the current ready queue.

## Household acceptance and v1

Automated household qualification across these journeys has passed. It
establishes a baseline; release qualification needs evidence for the candidate
being shipped.

The required journeys are migration; configuration and add/monitor/search/grab;
automatic import and upgrade across restart; diagnosis and recovery; and backup,
restore and version upgrade. Record representative library composition, tool
versions, hardware, browser/device, outcomes and declared performance budgets.
UX observations include task completion, interaction count, hesitation/errors
and clarity on desktop and phone, plus keyboard and screen-reader evidence.

The maintainer accepted household use on 2026-12-20, after months of running Solarr as
their main manager. Broader parity enters v1 scope only for a named blocked journey with acceptance evidence.
Open release work is in the issue tracker.

Contribution follows [CONTRIBUTING.md](CONTRIBUTING.md). Retain GPLv3 and a single repository. Parser publication remains deferred until
a real consumer or announcement warrants it (ADR-0012).

v1's anime support is its depth on 2026-11-28:
absolute numbering, ordinal and season-title seasons and packs, and per-episode
scene numbering (manual ADR-0077, plus automatic TheXEM population delivered in
ADR-0080). Full AniDB mapping remains post-v1.

Audiobook support entered active post-v1 architectural work on 2026-12-27
([ADR-0089](docs/adr/0089-audiobook-media-model-and-first-party-types.md),
[ADR-0090](docs/adr/0090-media-reader-seam-and-quality-domains.md)). Music
and ebook modules, Nuitka distribution and a built-in indexer manager remain
post-v1 candidates. User accounts with built-in roles entered scope on
2026-10-10 at the maintainer's request
([ADR-0054](docs/adr/0054-user-accounts-and-built-in-roles.md)). Prowlarr is the current
indexer
management integration. Large-library expansion follows a documented household
operating envelope; 50k+ episodes / 10k+ movies are expansion targets.

Pick the next slice from the [issues](https://github.com/solarr-app/solarr/issues); change this file only when
product direction or release commitments change.

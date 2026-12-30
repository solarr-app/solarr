# Decision records

ADRs preserve consequential choices and their reasons. Read the relevant
record before changing its contract; create the next unused numbered Markdown
file when the model, persistence, public API, compatibility, security or module
boundary changes. Include status/date, context, decision, alternatives and
consequences; link the issue and superseded decisions.

For smaller choices, use the owning document or code/commit rationale, following
[the development workflow](../development.md#record-decisions-where-they-belong).

## Find a decision

| Area | Starting points |
| --- | --- |
| Parser API and interpretation | [0001 public API](0001-parser-public-api.md), [0010 candidates](0010-release-interpretation-candidates.md), [0011 contexts](0011-target-scoped-parser-context.md), [0075 season-title packs](0075-season-title-packs.md), [0077 per-episode scene numbering](0077-per-episode-scene-numbering.md), [0080 TheXEM scene numbering](0080-thexem-scene-numbering.md), [0073 internal structure](0073-parser-internal-structure.md), [0095 audiobook names](0095-audiobook-names-in-the-parser.md), [0097 one parser per kind](0097-parsers-of-one-kind.md) |
| Publication and old automation | [0012 publication](0012-defer-parser-pypi-publication.md), [0013 Phase 0 retirement](0013-sunset-phase-0-ralph.md), [0014 local gates](0014-local-gates-and-sliced-phase-1.md), [0064 pyrefly type checker](0064-pyrefly-type-checker.md) |
| Media, host and persistence | [0015 claims](0015-target-local-media-claims.md), [0016 storage](0016-sqlite-library-record-adapters.md), [0076 one transaction per host write](0076-one-transaction-per-host-write.md), [0078 files deleted outside Solarr](0078-files-deleted-outside-solarr.md), [0079 per-target change stamps](0079-per-target-change-stamps.md), [0081 file records, not physical assets](0081-item-file-asset-ownership.md) (superseded by [0091](0091-multi-file-item-assets.md)), [0091 multi-file item assets and publication journal](0091-multi-file-item-assets.md), [0088 background library removal](0088-background-library-removal.md), [0089 audiobook media model and first-party types](0089-audiobook-media-model-and-first-party-types.md), [0093 optional media kinds](0093-optional-media-kinds.md), [0018 host/plugins](0018-server-plugin-host-before-prowlarr-sync.md), [0050 naming](0050-media-owned-configurable-naming.md), [0065 plugin configuration schema](0065-plugin-configuration-as-json-schema.md), [0067 out-of-process plugins](0067-out-of-process-plugin-execution.md), [0082 managed plugins](0082-managed-plugins.md), [0083 default metadata sources](0083-default-metadata-sources.md) |
| Acquisition and policy | [0021 pipeline](0021-minimal-acquisition-pipeline.md), [0022 profiles/formats and human gates](0022-phase-1d-decision-policy.md), [0023 claim selection](0023-claim-selection-policy.md), [0040 reconciliation](0040-completed-download-monitor.md), [0043 notifier events](0043-notifier-event-subscriptions.md), [0046 release blocklist](0046-durable-release-blocklist.md), [0047 reviewed import](0047-reviewed-import-of-existing-files.md), [0048 size limits](0048-enforced-quality-size-limits.md), [0058 cutoff unmet and upgrade parity](0058-cutoff-unmet-and-upgrade-parity.md), [0060 movie minimum availability](0060-movie-minimum-availability.md), [0061 season searches and packs](0061-season-searches-and-packs.md), [0064 stalled downloads](0064-stalled-download-handling.md), [0071 freeing download-client space](0071-freeing-download-client-space.md), [0069 subtitle files follow their video](0069-subtitle-files-follow-their-video.md), [0070 probed media facts](0070-probed-media-facts.md), [0074 subtitle language condition](0074-subtitle-language-condition.md), [0084 original language fallback](0084-original-language-fallback.md), [0085 partial season packs](0085-partial-season-packs.md), [0090 media reader seam and quality domains](0090-media-reader-seam-and-quality-domains.md), [0092 audiobook acquisition](0092-audiobook-acquisition.md) |
| Compatibility | [0025 IDs](0025-compat-resource-id-projection.md), [0026 library reads](0026-compat-library-read-projection.md), [0028 profiles/formats](0028-compat-profile-and-format-surface.md), [0029 writes/jobs](0029-compat-library-writes-and-jobs.md), [0042 native tags](0042-native-tags.md) |
| UI foundations | [0030 runtime](0030-frontend-build-and-runtime-boundary.md), [0031 components/tokens](0031-semantic-tokens-and-owned-primitives.md), [0032 localization](0032-lingui-owns-frontend-message-catalogs.md), [0033 artifacts](0033-web-client-is-a-distribution-build-artifact.md), [0086 compressed responses](0086-compressed-responses.md) |
| UI actions and state | [0035 recovery](0035-manual-acquisition-and-recovery.md), [0036 grouping](0036-item-grouping-is-a-media-type-facet.md), [0037 change feed](0037-native-change-feed.md), [0038 artwork](0038-host-owned-artwork.md), [0039 configuration](0039-configuration-surface-and-bulk-edits.md), [0062 per-account interface preferences](0062-per-account-interface-preferences.md), [0068 remembered page views](0068-remembered-page-views.md), [0063 background activity notices](0063-background-activity-notices.md) |
| Credential safety and access | [0041 retained secrets](0041-retained-secret-destinations.md), [0054 user accounts and roles](0054-user-accounts-and-built-in-roles.md), [0066 generated API key and first-run setup code](0066-generated-api-key-and-open-first-run.md), [0094 requester role](0094-requester-role.md) |
| Clients and packaging | [0072 Python SDK and standalone CLI](0072-python-sdk-and-standalone-cli.md) |
| Application code layout | [0096 one package per subject, in layers](0096-application-package-layout.md) |
| Operations and diagnosis | [0049 diagnostics and health checks](0049-host-diagnostics-and-health-checks.md), [0051 operation guarantees](0051-domain-owned-operation-guarantees.md), [0052 file organization](0052-recoverable-managed-file-organization.md), [0053 cleanup review](0053-review-only-media-server-cleanup.md), [0055 scheduled tasks and search sweep](0055-scheduled-host-tasks-and-missing-search-sweep.md), [0056 catalog refresh](0056-catalog-refresh.md), [0057 RSS sync](0057-rss-sync.md), [0059 indexer failure back-off](0059-indexer-failure-backoff.md), [0087 update check](0087-update-check.md) |

All numbered records remain in this directory; this is a topic index, not a
replacement for their text. Old “PLAN.md §…” references refer to the
plan as it stood on 2026-09-25, which is no longer maintained. Historical execution instructions
are read in their phase context; current work follows
[ongoing development](../development.md).

- [ADR-0054: Bounded media-owned alternate-title searches](0054-alternate-title-search.md)

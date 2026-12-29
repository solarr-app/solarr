# ADR-0093: optional media kinds

- Status: accepted; implemented
- Date: 2026-12-29
- Scope: switching a built-in media kind on and off; audiobooks are the only
  optional one
- Builds on: [ADR-0083](0083-default-metadata-sources.md),
  [ADR-0089](0089-audiobook-media-model-and-first-party-types.md)

## Context

Most people keep films and series only, and must not meet a third kind in
searches, filters and settings. Audiobooks are also new, and are marked beta.

## Decision

- A kind's descriptor says that it is optional; a host setting
  (`media_kind.enabled.<owner>`) says whether it is on, and unsaved is off. Core
  asks the registry and never names a kind.
- It is a **setting and not a build flag**: many will want it off after the beta
  as well, and one build serves both.
- It is switched under Settings, General, or through
  `/api/v1/media-kinds/{owner}`, which also reports `enabled`; the web app
  follows that.
- **On gives everything**, automatic search, download and upgrade included.
  There is no second switch; unmonitoring a title stops it for that title.
- **Off** lists, searches, refreshes, matches and imports nothing new of the
  kind, and refuses new requests for it. A download already sent is finished,
  since leaving its files behind is worse than one late import. Nothing is
  deleted.
- Quality profiles, definitions and custom format scopes stay in the native API
  while a kind is off, so a client that edits them sees them whole. The web app
  hides them.
- A kind's own metadata source (Audible) is added when the kind is first switched
  on, not to a new host, unless a source already serves it. One a person removes
  stays removed.
- A kind's built-in quality profile ("Any Audiobook") is stored whenever the kind
  is switched on and its quality domain has no profile, so that a title can be
  added at once and the profile edited. Unlike the source, a removed one returns
  at the next switch-on, because nothing can be added without one; a restart does
  not bring it back. A host that had audiobooks on before this gets it once, at
  its next start.
- Upgrading turns audiobooks on where the library already holds one (migration
  `0067`).

## Alternatives considered

- **A build flag or environment variable.** It needs a restart or another build
  for a choice a person makes in the application.
- **Accepting the built-in profile as an assignment.** A listed profile that is
  not stored could not be edited, or its first edit would have to store it, and
  every read of an assignment would need the exception.
- **A second switch for automatic downloads.** Monitoring already says, per
  title, what may be searched.

## Consequences

- Every list and every new request of a kind has to ask whether it is on.
- A book may still arrive after audiobooks are switched off.
- An API client sees audiobook quality profiles while audiobooks are off.

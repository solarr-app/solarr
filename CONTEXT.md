# Solarr Domain Language

Terms shared by the standalone parser and the application modules that consume
its output. They keep release-name evidence distinct from library identity.

## Release interpretation

**Release name**:
The noisy published or filesystem name from which quality, title, numbering,
and other release facts are read.
_Avoid_: Media item, library item

**Release interpretation**:
One coherent, immutable reading of a release name, represented by a
`ParsedRelease`. A release name may support several interpretations.
_Avoid_: Parse mode, movie result, TV result

**Primary interpretation**:
The highest-ranked release interpretation and the compatibility answer returned
by `parse()` or `parse_path()`.
_Avoid_: Correct interpretation, detected media type

**Candidate interpretation**:
A distinct release interpretation retained for a consumer that can resolve it
against library facts. Only its rank relative to the primary is meaningful.
_Avoid_: Alternative media type, confidence result

**Title context**:
Immutable parser context for exactly one library target: its canonical title,
aliases, and optional preferred interpretation shape. It can protect title
text, add an interpretation, or change target-local ranking without removing a
neutral interpretation.
_Avoid_: Title bag, media-type hint, forced result

**Interpretation shape**:
The release structure a target prefers: unnumbered, season/episode, absolute
episode, or dated episode. It is a ranking predicate over parsed evidence, not
a statement that the target is a movie, series, or anime.
_Avoid_: Media kind, TV/movie flag, target type

## Library matching

**Library target**:
A title-bearing matching scope owned by one media-type module: one series or
one movie work. The common value is an opaque handle; aliases, numbering maps,
editions, and catalog metadata remain in the owning module.
_Avoid_: Parser target, media-kind tag

**Target scope**:
Zero or more library targets already made plausible by queue, library-root, or
other source provenance. Empty scope requests whole-library discovery; non-empty
scope evaluates exactly those targets. Scope never forces a claim or combines
their parser contexts.
_Avoid_: Forced match, parser context bag

**Target evaluation**:
One library target paired with the ephemeral reason it is being evaluated:
lexically discovered or explicitly scoped. Discovered targets require matching
title evidence; explicit scope may admit a titleless interpretation but never a
conflicting title.
_Avoid_: Selected target, parser verdict

**Media item**:
The smallest independently monitored, searched, acquired, imported, and
upgraded unit. An episode is one item. A movie work normally has one default
item and has one item per edition when editions are managed independently.
_Avoid_: Release interpretation, library target

**Media claim**:
One media-type module's target-local assertion that a release interpretation
covers a non-empty tuple of canonical media items belonging to that target. A
claim is immutable resolution evidence, not an acquisition decision.
_Avoid_: Parser media kind, confidence score, selected release

**Claim set**:
The unordered set of every valid media claim produced for one release value.
Competing movie, episode, or other target claims remain present; there is no
global primary claim.
_Avoid_: Ranked candidates, winning media type

**Media-type module**:
The owner of target discovery, parser-context construction, target expansion,
and target-local claiming for one family of library records. Core calls the
common interface and never branches on the module's owner key.
_Avoid_: Parser mode, core media-type switch

## Application extensibility

**Solarr host**:
The single long-running application process whose composition root assembles
transports, storage, write ownership, jobs, and installed plugin adapters. It
does not implement any integration.
_Avoid_: Integration manager, plugin implementation

**Plugin contract**:
The public interface for one kind of integration, defined by the independently
versioned `solarr-plugin-api`. Contract values contain no Solarr application,
HTTP-framework, command-line, or ORM types.
_Avoid_: Universal plugin interface, internal protocol

**Plugin adapter**:
An installed implementation of one plugin contract, discovered through package
metadata and validated identically whether shipped with Solarr or separately.
_Avoid_: Privileged built-in, integration special case

**Managed plugin**:
A plugin package that `solarr plugin` installs, with its own dependencies, into
a folder of its own under the plugin folder, and records in `plugins.json`.
Its adapters are discovered and validated like any other.
_Avoid_: Plugin instance, managed indexer

**Plugin manifest**:
The immutable identity and compatibility declaration for a plugin adapter:
stable plugin ID, contract kind and version, implementation version,
capabilities, configuration-schema version, and secret-marked fields.
_Avoid_: Display metadata, plugin instance

**Plugin registry**:
The host-owned view of valid discovered plugin adapters. It rejects unsupported
contracts. When a stable plugin ID repeats, a built-in wins, then a managed
plugin, then the Python environment; two copies from the same place are both
quarantined rather than chosen by discovery order.
_Avoid_: Built-in table, import switch

**Plugin instance**:
A durable, configured use of one plugin adapter. One adapter may back several
instances with different endpoints, credentials, or policy assignments.
_Avoid_: Plugin class, integration type

**Running adapter**:
The host-owned realization of one plugin instance at one configuration
generation. It is runtime state, not installed code or durable configuration.
_Avoid_: Plugin instance, adapter package

**Managed indexer**:
An indexer plugin instance whose declared fields and lifecycle are authoritative
in an external indexer manager such as Prowlarr. Sync provenance is retained
without making Prowlarr part of acquisition logic.
_Avoid_: Prowlarr indexer plugin, unmanaged local indexer

**Compatibility adapter**:
An inbound transport module that preserves Sonarr or Radarr HTTP behavior while
translating requests into native application commands. It does not implement an
indexer, download client, or other plugin contract.
_Avoid_: Compatibility plugin, alternate core

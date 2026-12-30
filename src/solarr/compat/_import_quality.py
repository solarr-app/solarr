"""Custom-format and quality-profile import passes for Sonarr and Radarr."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Protocol

from solarr.policy.formats import CustomFormat, Specification
from solarr.policy.profiles import CustomFormatService, QualityProfileService
from solarr.quality.definitions import VIDEO_DOMAIN, QualityGroup, QualityProfile, QualityRegistry
from solarr.storage.imports import ImportMappingStore

from ._import_source import (
    as_integer,
    as_object,
    as_sequence,
    as_text,
    decode_json,
    fields_map,
    free_key,
    quality_id,
    quality_name,
    read,
    slug,
)
from .qualities import native_definition
from .specifications import read_specification
from .vocabulary import SURFACE_KINDS


class ImportReportSink(Protocol):
    def count(self, kind: str, *, existed: bool) -> None: ...
    def note(self, kind: str, detail: str, source_id: int | None = None) -> None: ...


def import_formats(
    formats_service: CustomFormatService,
    mappings: ImportMappingStore,
    *,
    recover_unmapped: bool,
    source: str,
    database: Path,
    report: ImportReportSink,
) -> None:
    # Each application's formats judge the kind it manages: Sonarr's guide
    # and Radarr's define a format of one name differently.
    kind = SURFACE_KINDS[source]
    for row in read(database, "SELECT Id, Name, Specifications FROM CustomFormats"):
        source_id = as_integer(row.get("Id"))
        name = as_text(row.get("Name"))
        if source_id is None or not name:
            report.note("custom-format", "row has no id or name", source_id)
            continue
        specifications, lost = _specifications(source, source_id, row, report)
        if not specifications:
            report.note(
                "custom-format",
                f"{name!r} has no specification this host can express",
                source_id,
            )
            continue
        base_slug = slug(name, f"format-{source_id}")
        formats = formats_service.list()
        existing = mappings.resolve(source, "custom-format", source_id) or _recover_named(
            mappings,
            recover_unmapped=recover_unmapped,
            source=source,
            kind="custom-format",
            label="custom format",
            source_id=source_id,
            name=name,
            base_slug=base_slug,
            records=[(item.key, item.name) for item in formats if item.applies_to(kind)],
            report=report,
        )
        held = next((stored for stored in formats if stored.key == existing), None)
        if held is not None and not held.applies_to(kind):
            # Removed from this source's kind since it was imported (a compat
            # delete narrows a shared format): the other kinds keep theirs, and
            # this kind gets a new one.
            existing = None
        key = existing or free_key({item.key for item in formats}, base_slug, source, source_id)
        # A format that lost a specification is stored disabled (ADR-0022
        # Decision 1). What is left of it is a weaker test than the one the
        # user wrote — it matches releases the original refused — and scoring
        # a library with it while the report says a condition was dropped would
        # be the silent weakening the ADR rules out.
        item = CustomFormat(
            None, key, name, specifications, enabled=not lost, media_kinds=frozenset({kind})
        )
        if existing is None:
            formats_service.add(item)
        elif held is not None and held.media_kinds - {kind}:
            # Imported before formats had kinds, so other kinds judge it too:
            # this source's kind gets its own copy, scores and all, rather than
            # taking the format from the others.
            key = free_key({stored.key for stored in formats}, base_slug, source, source_id)
            try:
                formats_service.fork(existing, frozenset({kind}), replace(item, key=key))
            except ValueError as error:
                # Another format of this name already judges the kind. One
                # format is not worth the rest of the import.
                report.note("custom-format", f"{name!r} left as it was: {error}", source_id)
                continue
        else:
            formats_service.replace(item)
        mappings.remember(source, "custom-format", source_id, key)
        report.count("custom-format", existed=existing is not None)


def import_profiles(
    profiles_service: QualityProfileService,
    formats_service: CustomFormatService,
    mappings: ImportMappingStore,
    *,
    recover_unmapped: bool,
    source: str,
    database: Path,
    report: ImportReportSink,
) -> None:
    statement = (
        "SELECT Id, Name, Cutoff, Items, MinFormatScore, CutoffFormatScore, "
        "UpgradeAllowed, FormatItems FROM QualityProfiles"
    )
    registry = profiles_service.registry
    for row in read(database, statement):
        source_id = as_integer(row.get("Id"))
        name = as_text(row.get("Name"))
        if source_id is None or not name:
            report.note("quality-profile", "row has no id or name", source_id)
            continue
        groups, cutoff = _groups(registry, source, source_id, row, report)
        if not groups:
            report.note(
                "quality-profile", f"{name!r} allows no quality this host defines", source_id
            )
            continue
        base_slug = slug(name, f"profile-{source_id}")
        profiles = profiles_service.list()
        existing = mappings.resolve(source, "quality-profile", source_id) or _recover_named(
            mappings,
            recover_unmapped=recover_unmapped,
            source=source,
            kind="quality-profile",
            label="quality profile",
            source_id=source_id,
            name=name,
            base_slug=base_slug,
            records=[(item.key, item.name) for item in profiles if item.domain == VIDEO_DOMAIN],
            report=report,
        )
        key = existing or free_key({item.key for item in profiles}, base_slug, source, source_id)
        profile = QualityProfile(
            None,
            key,
            name,
            groups,
            None,
            _scores(mappings, source, source_id, row, report),
            as_integer(row.get("MinFormatScore")) or 0,
            cutoff,
            as_integer(row.get("CutoffFormatScore")) or 0,
            as_integer(row.get("UpgradeAllowed")) != 0,
        )
        if existing is None:
            profiles_service.add(profile)
        else:
            # The source never saw a format of another media kind, so the
            # scores it leaves out for those are not scores it cleared, as on
            # the compat profile write.
            held = next((item for item in profiles if item.key == existing), None)
            if held is not None:
                kind = SURFACE_KINDS[source]
                unseen = {item.key for item in formats_service.list() if not item.applies_to(kind)}
                kept = {
                    format_key: score
                    for format_key, score in held.format_scores.items()
                    if format_key in unseen
                }
                profile = replace(profile, format_scores={**kept, **profile.format_scores})
            profiles_service.replace(profile)
        mappings.remember(source, "quality-profile", source_id, key)
        report.count("quality-profile", existed=existing is not None)


def _specifications(
    source: str,
    source_id: int,
    row: Mapping[str, object],
    report: ImportReportSink,
) -> tuple[tuple[Specification, ...], bool]:
    """Every specification this host can express, and whether any was lost.

    The flag is not derivable from the count: a format whose every
    specification translated and one that lost two of five both answer a
    non-empty tuple, and only the second must be stored disabled.
    """

    translated: list[Specification] = []
    lost = False
    for entry in as_sequence(decode_json(row.get("Specifications"))):
        item = as_object(entry)
        # Live databases serialize each specification as its class name plus a
        # flat body; API exports carry ``implementation`` and a ``fields`` list
        # instead. Both are real inputs.
        body = as_object(item.get("body"))
        if body:
            implementation = as_text(item.get("type")) or "an unnamed specification"
            values: Mapping[str, object] = body
            flags: Mapping[str, object] = body
        else:
            implementation = as_text(item.get("implementation")) or "an unnamed specification"
            values = fields_map(item)
            flags = item
        parsed = read_specification(
            source,
            implementation,
            values,
            negate=flags.get("negate") is True,
            required=flags.get("required") is True,
        )
        if parsed.specification is None:
            report.note("custom-format", parsed.note, source_id)
            lost = True
            continue
        translated.append(parsed.specification)
    return tuple(translated), lost


def _recover_named(
    mappings: ImportMappingStore,
    *,
    recover_unmapped: bool,
    source: str,
    kind: str,
    label: str,
    source_id: int,
    name: str,
    base_slug: str,
    records: Sequence[tuple[str, str]],
    report: ImportReportSink,
) -> str | None:
    """The key an earlier import gave this row, when its mapping was lost."""

    if not recover_unmapped:
        return None

    numbered = re.compile(rf"{re.escape(base_slug)}-{re.escape(source)}-{source_id}(?:-(\d+))?")
    candidates: list[tuple[int, int, str]] = []
    for key, record_name in records:
        if record_name != name:
            continue
        if match := numbered.fullmatch(key):
            tier, order = 0, int(match.group(1) or 1)
        elif key == f"{base_slug}-{source}":
            tier, order = 1, 0
        elif key == base_slug:
            tier, order = 2, 0
        else:
            continue
        if not mappings.claimed(kind, key):
            candidates.append((tier, order, key))
    if not candidates:
        return None
    candidates.sort()
    key = candidates[0][2]
    detail = f"recovered existing {label} {key} for {name!r}"
    if leftovers := [other for *_, other in candidates[1:]]:
        detail += f" (also unclaimed and left alone: {', '.join(leftovers)})"
    report.note("recovered", detail, source_id)
    return key


def _groups(
    registry: QualityRegistry,
    source: str,
    source_id: int,
    row: Mapping[str, object],
    report: ImportReportSink,
) -> tuple[tuple[QualityGroup, ...], str | None]:
    """Upstream's ordered items, keeping the allowed ones this host defines."""

    groups: list[QualityGroup] = []
    cutoff_id = as_integer(row.get("Cutoff"))
    cutoff: str | None = None
    for entry in as_sequence(decode_json(row.get("Items"))):
        item = as_object(entry)
        if item.get("allowed") is not True:
            continue
        members: list[str] = []
        for candidate in (item, *(as_object(nested) for nested in as_sequence(item.get("items")))):
            q_name = quality_name(source, candidate.get("quality"))
            if not q_name:
                continue
            definition_id = native_definition(registry, q_name)
            if definition_id is None:
                report.note(
                    "quality-profile",
                    f"quality {q_name!r} has no definition here",
                    source_id,
                )
            elif definition_id not in members:
                members.append(definition_id)
        if not members:
            continue
        groups.append(QualityGroup(tuple(members)))
        # Upstream's cutoff names either a group or a bare quality; either way
        # every member of the group it lands in has the rank it means.
        if cutoff_id is not None and cutoff is None and cutoff_id in _identifiers(item):
            cutoff = members[0]
    if cutoff_id is not None and cutoff is None and groups:
        report.note(
            "quality-profile",
            f"cutoff {cutoff_id} is not among the qualities this host kept",
            source_id,
        )
    return tuple(groups), cutoff


def _identifiers(item: Mapping[str, object]) -> frozenset[int]:
    """Every upstream id one profile item answers to."""

    found = {as_integer(item.get("id")), quality_id(item.get("quality"))}
    for nested in as_sequence(item.get("items")):
        found.add(quality_id(as_object(nested).get("quality")))
    return frozenset(identifier for identifier in found if identifier is not None)


def _scores(
    mappings: ImportMappingStore,
    source: str,
    source_id: int,
    row: Mapping[str, object],
    report: ImportReportSink,
) -> dict[str, int]:
    scores: dict[str, int] = {}
    for entry in as_sequence(decode_json(row.get("FormatItems"))):
        item = as_object(entry)
        format_id = as_integer(item.get("format"))
        score = as_integer(item.get("score"))
        if format_id is None or score is None:
            continue
        key = mappings.resolve(source, "custom-format", format_id)
        if key is None:
            # A zero score for a format that was not imported changes nothing,
            # so only a real score is worth a note.
            if score != 0:
                report.note(
                    "quality-profile",
                    f"score {score} names custom format {format_id}, which was not imported",
                    source_id,
                )
            continue
        scores[key] = score
    return scores

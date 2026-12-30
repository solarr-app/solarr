"""The ordered release-decision gates and ranking (ADR-0022 Decision 3).

Pure over its inputs: a quality registry, one profile, and one parsed
interpretation. Every rejection carries the gate's reason, because the first
question about a release that was not grabbed is always "why not".
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, time, timedelta

from solarr.files.records import ItemFile
from solarr.media import FileFacts
from solarr.media.reader import (
    DEFAULT_VIDEO_READER,
    ReleaseReader,
    ReleaseReading,
    VideoReleaseReader,
    unmatched_quality_label,
)
from solarr.policy.formats import CustomFormat, ReleaseContext, format_score, names_language
from solarr.policy.season_packs import PackUpgradeRule
from solarr.quality.definitions import QualityDefinition, QualityProfile, QualityRegistry
from solarr.queue import RejectionCategory
from solarr_parser import Language, Revision

__all__ = [
    "PROPER_FILE_AGE",
    "DecisionPolicy",
    "PackScope",
    "ReleaseAssessment",
    "ReleaseGrade",
    "feed_since",
    "revision_bar",
    "revision_key",
]

#: How recently a file must have been added for RSS sync to take a proper or
#: repack of it (upstream's ``ProperSpecification``: seven days before today).
PROPER_FILE_AGE = timedelta(days=7)


def feed_since(now: datetime) -> datetime:
    """The oldest file RSS sync may take a proper of: ``DateTime.Today.AddDays(-7)``."""

    return datetime.combine(now.astimezone(UTC).date(), time(), UTC) - PROPER_FILE_AGE


@dataclass(frozen=True, slots=True)
class ReleaseGrade:
    """How good a release is, under one profile."""

    definition: QualityDefinition
    group_rank: int
    revision: Revision
    format_score: int = 0
    matched_formats: tuple[str, ...] = ()

    @property
    def ordering(self) -> tuple[int, int, int, int]:
        """Descending-comparable ranking key; higher is better.

        Quality rank first, then the revision (``revision_key``), then the
        custom-format score, as upstream's ``QualityModelComparer`` and
        ``UpgradableSpecification.IsUpgradable`` compare them (ADR-0022
        Decision 3). The revision never enters
        the rank, so a repack of a worse quality stays worse than the better
        quality; and the score never outranks the quality, so a heavily scored
        CAM does not beat a plain Bluray in a profile that allows both.
        """

        return (self.group_rank, *revision_key(self.revision), self.format_score)


@dataclass(frozen=True, slots=True)
class ReleaseAssessment:
    """A gate verdict: a grade, or the reason there is none."""

    grade: ReleaseGrade | None
    reason: str
    #: Which gate refused it; None when accepted.
    category: RejectionCategory | None = None
    #: Items of a pack whose present file it was not taken for: as good, better
    #: or past the cutoff. Import decides by itself which of them it replaces.
    kept: int = 0

    @property
    def accepted(self) -> bool:
        return self.grade is not None


@dataclass(frozen=True, slots=True)
class PackScope:
    """A release that brings a file per item, and how many it must improve."""

    #: How many items it covers, with or without a present file.
    total: int
    #: What a refusal calls them.
    noun: str
    rule: PackUpgradeRule


def _no_language() -> Language | None:
    return None


class DecisionPolicy:
    """Applies one profile's gates to parsed interpretations.

    ``original_language`` answers the judged title's own language. The policy
    supplies it to everything it judges, a release and a present file alike, so
    the two cannot score differently (ADR-0084). It is asked only about a name
    that states no language.
    """

    def __init__(
        self,
        registry: QualityRegistry,
        profile: QualityProfile,
        formats: tuple[CustomFormat, ...] = (),
        original_language: Callable[[], Language | None] = _no_language,
        *,
        reader: ReleaseReader | None = None,
    ) -> None:
        self._registry = registry
        self._profile = profile
        self._formats = formats
        self._original_language = original_language
        self._reader: ReleaseReader = VideoReleaseReader(registry) if reader is None else reader

    def _judged(self, context: ReleaseContext) -> ReleaseContext:
        """The context as this policy's title is judged."""

        if names_language(context.reading):
            return context
        return replace(context, original_language=self._original_language())

    @property
    def profile(self) -> QualityProfile:
        return self._profile

    @property
    def reader(self) -> ReleaseReader:
        return self._reader

    def grade_present(self, item_file: ItemFile) -> ReleaseGrade | None:
        """Grade what is on disk, or None if this profile no longer allows it.

        The score is recomputed from the retained release title rather than
        read from the file's stored score, so editing a format changes what
        counts as an upgrade without a rescan. The stored score stays what it
        is: a fact about the import, not a live measurement.
        """

        try:
            definition = self._registry.get(item_file.quality)
        except LookupError:
            return None
        rank = self._profile.rank(definition.id)
        if rank is None:
            return None
        score, matched = self._score_present(item_file)
        return ReleaseGrade(definition, rank, item_file.revision, score, matched)

    def _score_present(self, item_file: ItemFile) -> tuple[int, tuple[str, ...]]:
        return self.title_score(item_file.release_title, item_file.size)

    def title_score(self, title: str | None, size: int | None) -> tuple[int, tuple[str, ...]]:
        """What the profile's custom formats make of a release name, and which matched."""

        reading = self._reader.parse_title(title) if title else None
        if reading is None:
            return 0, ()
        return format_score(
            self._formats,
            self._profile.format_scores,
            self._judged(ReleaseContext(reading, size)),
        )

    def naming_facts(
        self, quality: str, revision: Revision, release_title: str, size: int | None = None
    ) -> FileFacts | None:
        """What a file name may say about this file (ADR-0050 Decision 9).

        The quality's title, the revision, the release group the release
        title states, and every enabled format the release matches that is
        marked *include when renaming* — upstream evaluates all formats here,
        not only the ones the profile scores. None when the quality is unknown.
        """

        try:
            definition = self._registry.get(quality)
        except LookupError:
            return None
        title = release_title
        reading = self._reader.parse_title(title) if title else None
        formats: tuple[str, ...] = ()
        if reading is not None:
            context = self._judged(ReleaseContext(reading, size))
            formats = tuple(
                item.name
                for item in self._formats
                if item.enabled and item.include_when_renaming and item.matches(context)
            )
        group = reading.release_group if reading is not None else None
        return FileFacts(
            definition.name,
            version=revision.version,
            real=revision.real,
            release_title=title,
            release_group=group or (self._reader.release_group(title) if title else None),
            custom_formats=formats,
        )

    def meets_cutoff(self, item_file: ItemFile) -> bool:
        """Whether a present file is good enough to stop searching for better."""

        return self.cutoff_grade(item_file)[0]

    def cutoff_grade(self, item_file: ItemFile) -> tuple[bool, QualityDefinition | None]:
        """Whether a present file meets the cutoff, and the quality it counts as.

        The quality is None when this profile no longer allows the file. The
        title is parsed and scored only once the quality reaches the cutoff:
        below it no score can meet the cutoff, and grading every present file
        of a library is the cost of the wanted list.
        """

        try:
            definition = self._registry.get(item_file.quality)
        except LookupError:
            return False, None
        rank = self._profile.rank(definition.id)
        if rank is None:
            return False, None
        if rank < self._profile.cutoff_rank:
            return False, definition
        score, _ = self._score_present(item_file)
        return score >= self._profile.cutoff_format_score, definition

    def cutoff_shortfall(self, item_file: ItemFile, *, formats: bool = False) -> str | None:
        """Why a present file is below its profile's cutoff, or None when it is not.

        Without ``formats`` this is upstream's Wanted → Cutoff Unmet
        (``EpisodeCutoffService``, ``MovieCutoffService``): quality alone,
        against the profile's cutoff when it allows upgrades and its lowest
        allowed quality when it does not, so a profile that allows no upgrades
        wants nothing better than any quality it allows. A quality the
        profile does not allow is below the cutoff only when it ranks below it;
        the registry's order stands in for upstream's profile order, which keeps
        disallowed qualities in place.

        With ``formats`` a profile that allows upgrades also wants a file whose
        custom-format score is below its cutoff score, as upstream's
        ``UpgradableSpecification.CutoffNotMet`` does for automatic grabs. The
        title is parsed and scored only then, and only at or above the cutoff
        quality.
        """

        try:
            definition = self._registry.get(item_file.quality)
        except LookupError:
            return "the present file's quality is not allowed by the profile"
        profile = self._profile
        cutoff_rank = profile.cutoff_rank if profile.upgrade_allowed else 0
        rank = profile.rank(definition.id)
        if rank is None:
            if self._ranks_below(definition, cutoff_rank):
                return (
                    f"the present {definition.name} file is not allowed by the profile "
                    "and ranks below the cutoff"
                )
            return None
        if rank < cutoff_rank:
            return f"the present {definition.name} file is below the cutoff"
        if not formats or not profile.upgrade_allowed:
            return None
        score, _ = self._score_present(item_file)
        if score < profile.cutoff_format_score:
            return (
                f"the present {definition.name} file scores {score}, below the "
                f"{profile.cutoff_format_score} cutoff format score"
            )
        return None

    def identify(self, context: ReleaseContext) -> QualityDefinition | None:
        """What quality a release is, before any profile gate has an opinion.

        A manual grab overrules the gates but still has to file what it
        imported under a quality, so identification is separable from
        judgement: the registry either recognizes the reading or it does
        not, and that answer does not depend on the profile.
        """

        quality_id = context.reading.quality_definition_id
        if quality_id is None:
            return None
        try:
            return self._registry.get(quality_id)
        except LookupError:
            return None

    def _ranks_below(self, definition: QualityDefinition, group_rank: int) -> bool:
        """Whether a quality this profile does not list ranks below one of its groups.

        Solarr profiles list only allowed qualities, so the registry's order
        stands in for upstream's profile order, which keeps disallowed
        qualities in place: below the group's lowest member is below the group.
        """

        lowest = min(
            self._registry.rank(member)
            for member in self._profile.groups[group_rank].definition_ids
        )
        return self._registry.rank(definition.id) < lowest

    def assess(
        self,
        context: ReleaseContext,
        present: ItemFile | Sequence[ItemFile] | None = None,
        *,
        feed_since: datetime | None = None,
        pack: PackScope | None = None,
        repairing: Collection[str] = (),
    ) -> ReleaseAssessment:
        """Grade a release, or refuse it, against the files already present.

        Several present files (a pack's items) are each a bar, as upstream's
        upgrade specifications check every episode file the release covers; a
        file shared by several items is one bar. ``feed_since`` is RSS sync's
        question: a proper or repack replaces only a file added at or after it
        (upstream's ``ProperSpecification``); a file of unknown age is old.

        ``pack`` lets a release that brings a file per item keep some present
        files, as its rule says (ADR-0085). ``present`` then holds one entry
        per item with a file, and the other items count as improved.

        ``repairing`` names the items whose files are partly gone and due a
        repair (ADR-0091): any release no worse than what is left may replace
        those.
        """

        context = self._judged(context)
        reading = context.reading
        definition = self.identify(context)
        if definition is None:
            return ReleaseAssessment(
                None,
                f"quality {unmatched_quality_label(reading)} matches no quality definition",
                RejectionCategory.QUALITY,
            )
        rank = self._profile.rank(definition.id)
        if rank is None:
            return ReleaseAssessment(
                None,
                f"quality {definition.name} is not allowed by profile {self._profile.name!r}",
                RejectionCategory.QUALITY,
            )
        language = self._profile.language
        if language is not None and language not in context.languages:
            spoken = ", ".join(item.value for item in context.languages)
            return ReleaseAssessment(
                None,
                f"profile {self._profile.name!r} requires language {language.value}, "
                f"release offers {spoken}",
                RejectionCategory.LANGUAGE,
            )
        score, matched = format_score(self._formats, self._profile.format_scores, context)
        if score < self._profile.min_format_score:
            # Which formats produced the score is the "why" a manual search
            # shows: a total alone cannot say "these subtitles are unwanted".
            matched_detail = f" (formats {', '.join(matched)})" if matched else ""
            return ReleaseAssessment(
                None,
                f"custom-format score {score}{matched_detail} is below the "
                f"{self._profile.min_format_score} profile {self._profile.name!r} requires",
                RejectionCategory.FORMAT_SCORE,
            )
        grade = ReleaseGrade(definition, rank, reading.revision, score, matched)
        presents = (
            () if present is None else (present,) if isinstance(present, ItemFile) else present
        )
        # A multi-item file is the present file of each of its items.
        distinct = {(item_file.path, item_file.quality): item_file for item_file in presents}
        refusals: dict[tuple[str, str], str] = {}
        for key, item_file in distinct.items():
            refusal = (
                self._repair_refusal(grade, item_file)
                if item_file.item_key in repairing
                else self._upgrade_refusal(grade, item_file, reading, feed_since)
            )
            if refusal is None:
                continue
            if pack is None:
                return ReleaseAssessment(None, refusal, RejectionCategory.NOT_UPGRADE)
            refusals[key] = refusal
        detail = f" with formats {', '.join(matched)}" if matched else ""
        accepted = f"accepted as {definition.name} scoring {score}{detail}"
        if pack is None or not refusals:
            return ReleaseAssessment(grade, accepted)
        kept = sum((item_file.path, item_file.quality) in refusals for item_file in presents)
        share = f"{pack.total - kept} of its {pack.total} {pack.noun}"
        if not pack.rule.admits(pack.total - kept, pack.total):
            return ReleaseAssessment(
                None,
                f"the pack would add or improve {share}, and {pack.rule.requirement}: "
                f"{next(iter(refusals.values()))}",
                RejectionCategory.NOT_UPGRADE,
                kept,
            )
        for item_file in distinct.values():
            barred = self._pack_bar(grade, item_file, reading, feed_since)
            if barred is not None:
                return ReleaseAssessment(
                    None,
                    f"the pack would add or improve {share}, but {barred}",
                    RejectionCategory.NOT_UPGRADE,
                    kept,
                )
        return ReleaseAssessment(grade, f"{accepted}; adds or improves {share}", kept=kept)

    def _repair_refusal(self, grade: ReleaseGrade, present: ItemFile) -> str | None:
        """Why this release must not replace a file set that lost some files.

        Neither the cutoff nor the upgrade setting is asked: the item is not
        whole. The release must only be no worse than what is left, by the
        terms import compares them on (``_not_an_upgrade``).
        """

        current = self.grade_present(present)
        if current is None:
            worse = self.ranks_below_unlisted(grade.definition.id, present.quality)
        else:
            worse = grade.group_rank < current.group_rank or (
                grade.group_rank == current.group_rank
                and (
                    revision_key(grade.revision) < revision_key(current.revision)
                    or grade.format_score < current.format_score
                )
            )
        if not worse:
            return None
        return (
            f"{grade.definition.name} scoring {grade.format_score} is worse than the incomplete "
            f"{self.quality_name(present)} file it would replace"
        )

    def _upgrade_refusal(
        self,
        grade: ReleaseGrade,
        present: ItemFile,
        reading: ReleaseReading,
        feed_since: datetime | None,
    ) -> str | None:
        """Why this release must not replace the present file, if it must not.

        A proper or repack of the present quality may, whatever the cutoff and
        the upgrade setting: upstream's ``UpgradableSpecification.IsRevisionUpgrade``
        passes it through ``CutoffNotMet``, ``IsUpgradeAllowed`` and
        ``IsUpgradable`` alike, subject to ``_revision_refusal``. A
        present file the profile does not list is compared by profile order,
        the registry standing in for it (``_ranks_below``); one the registry
        does not know is no bar.
        """

        try:
            present_definition: QualityDefinition | None = self._registry.get(present.quality)
        except LookupError:
            present_definition = None
        same_quality = (
            present_definition is not None and present_definition.id == grade.definition.id
        )
        if same_quality and revision_key(grade.revision) > revision_key(present.revision):
            return self._revision_refusal(grade, present, reading, feed_since)
        # Upstream's UpgradeAllowedSpecification: a profile that allows no
        # upgrades replaces a present file only with a revision of its quality,
        # whatever that quality is.
        if not self._profile.upgrade_allowed:
            return (
                f"profile {self._profile.name!r} does not allow upgrading the "
                f"present {self.quality_name(present)} file"
            )
        if present_definition is None:
            return None
        current = self.grade_present(present)
        if current is None:
            if not self._ranks_below(present_definition, self._profile.cutoff_rank):
                return (
                    f"the present {present_definition.name} file is not allowed by the "
                    f"profile and does not rank below the {self._profile.name!r} cutoff"
                )
            if not self._ranks_below(present_definition, grade.group_rank):
                return (
                    f"{grade.definition.name} does not improve on the present "
                    f"{present_definition.name} file, which the profile does not allow"
                )
            return None
        if self.meets_cutoff(present):
            return (
                f"the present {current.definition.name} file already meets the "
                f"{self._profile.name!r} cutoff"
            )
        # Upstream's ``IsUpgradable`` compares the revision across the whole
        # quality group, before any score. A lower one is
        # ``UpgradeableRejectReason.BetterRevision``.
        same_group = grade.group_rank == current.group_rank
        revision = revision_key(grade.revision)
        present_revision = revision_key(present.revision)
        if same_group and revision < present_revision:
            return (
                f"the present {current.definition.name} file is a higher revision than this release"
            )
        # A higher one is an upgrade whatever the minimum increase says, but
        # import refuses a lower score in the same group (``_not_an_upgrade``),
        # so the gate refuses it first, as ``_revision_refusal`` does.
        if same_group and revision > present_revision:
            if grade.format_score < current.format_score:
                return (
                    f"{grade.definition.name} scoring {grade.format_score} is a higher "
                    f"revision than the present {current.definition.name} file but scores "
                    f"below its {current.format_score}"
                )
            return None
        if grade.ordering <= current.ordering:
            return (
                f"{grade.definition.name} scoring {grade.format_score} does not improve on "
                f"the present {current.definition.name} scoring {current.format_score}"
            )
        # At equal quality the improvement has to be worth the download: the
        # profile's minimum increase applies to the custom-format score alone
        # (ADR-0028 Decision 7). It deliberately does not gate an improvement in
        # quality rank — a Bluray replacing an HDTV is an upgrade whatever the
        # formats say — and its default of 1 is what "strictly better" already
        # meant, so a profile that never set it behaves exactly as before.
        increase = grade.format_score - current.format_score
        if (
            grade.group_rank == current.group_rank
            and increase > 0
            and increase < self._profile.min_upgrade_format_score
        ):
            return (
                f"{grade.definition.name} scoring {grade.format_score} beats the present "
                f"{current.definition.name} scoring {current.format_score} by {increase}, "
                f"below the {self._profile.min_upgrade_format_score} profile "
                f"{self._profile.name!r} requires"
            )
        return None

    def _pack_bar(
        self,
        grade: ReleaseGrade,
        present: ItemFile,
        reading: ReleaseReading,
        feed_since: datetime | None,
    ) -> str | None:
        """Why one present file refuses a whole pack, however many it may keep.

        Import would replace these files, and only the gate knows it must not:
        upstream's ``RepackSpecification``, ``ProperSpecification`` and
        ``UpgradeAllowedSpecification`` stand apart from the season pack rule.
        The last asks only about a release better than the file.
        """

        same_quality = present.quality == grade.definition.id
        if same_quality and revision_key(grade.revision) > revision_key(present.revision):
            return revision_bar(reading, present, feed_since, reader=self._reader)
        if self._profile.upgrade_allowed:
            return None
        current = self.grade_present(present)
        if current is not None:
            better = grade.ordering > current.ordering or grade.format_score > current.format_score
        else:
            better = not self.ranks_below_unlisted(grade.definition.id, present.quality)
        if not better:
            return None
        return (
            f"profile {self._profile.name!r} does not allow upgrading the "
            f"present {self.quality_name(present)} file"
        )

    def _revision_refusal(
        self,
        grade: ReleaseGrade,
        present: ItemFile,
        reading: ReleaseReading,
        feed_since: datetime | None,
    ) -> str | None:
        """Why a proper or repack of the present quality must not replace it.

        ``revision_bar`` first (release group and file age). Upstream's search
        gate skips the format score for a revision upgrade, but its import
        ``UpgradeSpecification`` refuses a lower score at the same quality,
        leaving the download blocked in its queue. Solarr's import refuses the
        same file, so the gate refuses it first: grabbing a release that can
        never import is what loops.
        """

        refusal = revision_bar(reading, present, feed_since, reader=self._reader)
        if refusal is not None:
            return refusal
        name = grade.definition.name
        current = self.grade_present(present)
        if current is not None and grade.format_score < current.format_score:
            return (
                f"{name} scoring {grade.format_score} is a revision of the present file but "
                f"scores below its {current.format_score}"
            )
        return None

    def ranks_below_unlisted(self, incoming: str, present: str) -> bool:
        """Whether a quality ranks below a present one this profile does not list.

        The profile cannot grade such a file, so the registry's order decides,
        as at the search gate (``_ranks_below``). A quality the registry does
        not know is no bar there either.
        """

        try:
            new, current = self._registry.get(incoming), self._registry.get(present)
        except LookupError:
            return False
        return self._profile.rank(current.id) is None and self._registry.rank(
            new.id
        ) < self._registry.rank(current.id)

    def quality_name(self, present: ItemFile) -> str:
        """The file's quality as the registry names it, or its key when it knows none."""

        return self.name_of(present.quality)

    def name_of(self, quality: str) -> str:
        """A quality as the registry names it, or its key when it knows none."""

        try:
            return self._registry.get(quality).name
        except LookupError:
            return quality


def revision_bar(
    reading: ReleaseReading,
    present: ItemFile,
    feed_since: datetime | None,
    *,
    reader: ReleaseReader | None = None,
) -> str | None:
    """Why a revision of the present file's quality must not replace it, by itself.

    Upstream's ``RepackSpecification``: a repack only of the same release
    group, compared case-insensitively, and never when either group is
    unknown (a PROPER may be any group's). Upstream's ``ProperSpecification``,
    in RSS sync only: not for a file added before ``feed_since``; a file of
    unknown age is old. Needs no profile, so RSS sync asks it before judging.
    """

    if reading.revision.is_repack:
        ours = (reading.release_group or "").strip()
        active_reader = DEFAULT_VIDEO_READER if reader is None else reader
        parsed = active_reader.parse_title(present.release_title) if present.release_title else None
        theirs = ((parsed.release_group if parsed is not None else None) or "").strip()
        if not theirs:
            return "the present file's release group is unknown, so no repack can match it"
        if not ours:
            return "this repack's release group is unknown"
        if ours.casefold() != theirs.casefold():
            return f"this repack is by {ours}, not {theirs}, who released the present file"
    if feed_since is not None and (present.added is None or present.added < feed_since):
        return "the present file is too old for a proper or repack from RSS sync"
    return None


def revision_key(revision: Revision) -> tuple[int, int]:
    """Upstream's ``Revision.CompareTo``: REAL count first, then the version.

    The one revision order: the gate, the ranking and the import check all
    use it, so they cannot disagree about which of two revisions is better
    (where the revision sits among the other keys is each caller's).
    """

    return revision.real, revision.version

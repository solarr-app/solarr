"""Materialized per-target summaries for SQL-paged combined-library reads."""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from math import ceil
from typing import Any

from sqlalchemy import ColumnElement, Engine, case, delete, exists, func, insert, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from solarr.files.records import ItemFile, sizes_by_path
from solarr.library.search import library_match_rank
from solarr.media import (
    LibraryFactsModule,
    LibraryTarget,
    PresentableModule,
    TargetPresentation,
    WantedScopedModule,
)
from solarr.quality.definitions import DEFAULT_PROFILE, QualityProfile
from solarr.transaction import acquire_write_lock, holds_uncommitted, store_session
from solarr_plugin_api import MetadataResult

from .details import ItemMonitoringStore, TargetDetails, TargetDetailStore
from .files import ItemFileStore
from .generation import (
    PATCH_LIMIT,
    TARGET_REVISIONS,
    changed_targets,
    read_generation,
    target_conditions,
)
from .metadata import TargetMetadataStore
from .schema import (
    LibrarySummaryRow,
    LibrarySummaryStateRow,
    QualityProfileRow,
    TargetDetailRow,
    TargetQualityProfileRow,
    TargetTagAssignmentRow,
)
from .snapshot import read_snapshot

_NULLABLE_SORTS = frozenset(
    {
        "year",
        "kind",
        "profile",
        "status",
        "network",
        "release",
        "aired",
        "rating",
        "path",
        "added",
        "author",
        "narrator",
        "runtime",
    }
)


@dataclass(frozen=True, slots=True)
class LibrarySummaryRecord:
    """One paged combined-library row read from ``library_summaries``."""

    target: LibraryTarget
    kind: str
    title: str
    sort_title: str
    year: int | None
    details: TargetDetails | None
    item_count: int
    file_count: int
    missing_count: int
    tag_ids: tuple[int, ...]
    poster: bool
    size: int
    profile: str
    status: str
    origin: str
    release: date | None
    aired: date | None
    rating: float | None
    author: str = ""
    narrator: str = ""
    runtime_minutes: int | None = None


@dataclass(frozen=True, slots=True)
class LibrarySummaryPage:
    """One SQL-paged slice of combined-library summaries."""

    items: tuple[LibrarySummaryRecord, ...]
    page: int
    page_size: int
    total: int


def _text_sort(value: str) -> str | None:
    return " ".join(value.casefold().split()) or None


def _has_poster(summary: MetadataResult | None) -> bool:
    return summary is not None and any(
        image.kind == "poster" and image.remote_url for image in summary.images
    )


def _rating(summary: MetadataResult | None) -> float | None:
    if summary is None or not summary.ratings:
        return None
    rating = summary.ratings[0]
    return None if rating.value == 0 and rating.votes == 0 else rating.value


def _summary_values(
    module: PresentableModule,
    presentation: TargetPresentation,
    details: TargetDetails | None,
    present: Mapping[str, ItemFile],
    flags: Mapping[str, bool],
    summary: MetadataResult | None,
    today: date,
) -> dict[str, Any]:
    target = presentation.target
    monitored = details is None or details.monitored
    absent = (
        {
            item.item.key
            for item in presentation.items
            if item.item.key not in present and flags.get(item.item.key) is not False
        }
        if monitored
        else set[str]()
    )
    if absent and isinstance(module, WantedScopedModule):
        absent -= module.wanted_exclusions(target, today).unreleased
    facts = (
        module.library_facts(
            target,
            summary,
            frozenset(key for key, flag in flags.items() if not flag),
            today,
        )
        if isinstance(module, LibraryFactsModule)
        else None
    )
    status = "" if summary is None else summary.status
    origin = "" if facts is None else facts.origin
    author = "" if facts is None else facts.author
    narrator = "" if facts is None else facts.narrator
    runtime_minutes = None if facts is None else facts.runtime_minutes
    release_date = None if facts is None else facts.upcoming
    aired_date = None if facts is None else facts.latest
    return {
        "owner": target.owner,
        "target_key": target.key,
        "target_key_sort": target.key.casefold(),
        "kind": presentation.kind,
        "kind_sort": _text_sort(presentation.kind),
        "title": presentation.title,
        "sort_title": presentation.sort_title,
        "year": presentation.year,
        "monitored": monitored,
        "item_count": len(presentation.items),
        "file_count": sum(1 for item in presentation.items if item.item.key in present),
        "missing_count": len(absent),
        "size_bytes": sum(sizes_by_path(present.values()).values()),
        "has_remote_poster": _has_poster(summary),
        "status": status,
        "status_sort": _text_sort(status),
        "origin": origin,
        "origin_sort": _text_sort(origin),
        "author": author,
        "author_sort": _text_sort(author),
        "narrator": narrator,
        "narrator_sort": _text_sort(narrator),
        "runtime_minutes": runtime_minutes,
        "release_date": release_date,
        "aired_date": aired_date,
        "rating": _rating(summary),
        "summary_date": today,
        "next_date_change": (
            None
            if release_date is None or release_date == date.max
            else release_date + timedelta(days=1)
        ),
    }


class LibrarySummaryStore:
    """Keep per-target summaries in SQLite and serve paged Library queries directly."""

    def __init__(
        self,
        engine: Engine,
        run_write: Callable[[Callable[[], None]], None],
        modules: Callable[[], Sequence[PresentableModule]],
        target_modules: Callable[[LibraryTarget], Sequence[PresentableModule]],
        details: TargetDetailStore,
        monitoring: ItemMonitoringStore,
        files: ItemFileStore,
        metadata: TargetMetadataStore,
        *,
        today: Callable[[], date] = lambda: datetime.now(UTC).date(),
        default_profiles: Mapping[str, QualityProfile] | None = None,
    ) -> None:
        self._engine = engine
        self._run_write = run_write
        self._modules = modules
        self._target_modules = target_modules
        self._details = details
        self._monitoring = monitoring
        self._files = files
        self._metadata = metadata
        self._today = today
        self._default_profiles: Mapping[str, QualityProfile] = (
            {} if default_profiles is None else dict(default_profiles)
        )

    def sync_in_transaction(self, today: date | None = None) -> None:
        """Catch up ``library_summaries`` inside the active write transaction.

        Registered on ``WriteCoordinator.on_before_commit`` so every host write
        commits its affected target summaries atomically with the write itself.
        Writes that touched no target-watched table return immediately.
        """

        day = self._today() if today is None else today
        with store_session(self._engine) as session, session.begin():
            self._sync_session(session, day, check_dates=today is not None)

    def page(
        self,
        *,
        kind: str | None,
        query: str,
        monitored: bool | None,
        missing_only: bool,
        tag_ids: Collection[int],
        sort: str,
        descending: bool,
        page: int,
        page_size: int,
        max_page_size: int,
        today: date,
        excluding: Collection[str] = (),
    ) -> LibrarySummaryPage:
        """Filter, order, count and page combined-library rows in SQL."""

        size = max(1, min(page_size, max_page_size))

        def read_page(session: Session) -> LibrarySummaryPage:
            return self._query_page(
                session,
                kind=kind,
                query=query,
                monitored=monitored,
                missing_only=missing_only,
                tag_ids=tag_ids,
                sort=sort,
                descending=descending,
                page=page,
                size=size,
                excluding=excluding,
            )

        for _ in range(3):
            with read_snapshot(self._engine) as session:
                if not self._needs_sync(session, today):
                    return read_page(session)
            if holds_uncommitted(self._engine):
                self.sync_in_transaction(today)
            else:
                self._run_write(lambda: self.sync_in_transaction(today))
        with read_snapshot(self._engine) as session:
            return read_page(session)

    def _needs_sync(self, session: Session, today: date) -> bool:
        state = session.get(LibrarySummaryStateRow, 1)
        if state is None or state.revision is None:
            return True
        if read_generation(session, TARGET_REVISIONS) != state.revision:
            return True
        if state.max_summary_date is not None and state.max_summary_date > today:
            return True
        rolled = session.scalar(
            select(1)
            .select_from(LibrarySummaryRow)
            .where(
                LibrarySummaryRow.next_date_change.is_not(None),
                LibrarySummaryRow.next_date_change <= today,
            )
            .limit(1)
        )
        return rolled is not None

    def _sync_session(self, session: Session, today: date, *, check_dates: bool) -> None:
        acquire_write_lock(session)
        state = session.get(LibrarySummaryStateRow, 1)
        if state is None:
            state = LibrarySummaryStateRow(id=1, revision=None, max_summary_date=None)
            session.add(state)
            session.flush()
        current_rev = read_generation(session, TARGET_REVISIONS)
        if state.revision is None or current_rev < state.revision:
            self._rebuild_all(session, state, current_rev, today)
            return

        dirty: set[LibraryTarget] = set()
        if current_rev > state.revision:
            changed = changed_targets(session, state.revision, current_rev)
            if changed is None:
                self._rebuild_all(session, state, current_rev, today)
                return
            dirty.update(changed)

        if check_dates:
            if state.max_summary_date is not None and state.max_summary_date > today:
                future_rows = session.execute(
                    select(LibrarySummaryRow.owner, LibrarySummaryRow.target_key).where(
                        LibrarySummaryRow.summary_date > today
                    )
                ).all()
                dirty.update(LibraryTarget(owner, key) for owner, key in future_rows)
            rolled_rows = session.execute(
                select(LibrarySummaryRow.owner, LibrarySummaryRow.target_key).where(
                    LibrarySummaryRow.next_date_change.is_not(None),
                    LibrarySummaryRow.next_date_change <= today,
                )
            ).all()
            dirty.update(LibraryTarget(owner, key) for owner, key in rolled_rows)

        if not dirty:
            if check_dates and state.max_summary_date and state.max_summary_date > today:
                state.max_summary_date = today
            state.revision = current_rev
            return
        if len(dirty) > PATCH_LIMIT:
            self._rebuild_all(session, state, current_rev, today)
            return

        to_upsert: list[dict[str, Any]] = []
        to_delete: list[LibraryTarget] = []
        for target in sorted(dirty, key=lambda t: (t.owner, t.key)):
            found = self._resolve_single(target)
            if found is None:
                to_delete.append(target)
                continue
            module, presentation = found
            details = self._details.get(target)
            present = {item.item_key: item for item in self._files.list(target)}
            flags = {row.item_key: row.monitored for row in self._monitoring.list(target)}
            summary = self._metadata.summary(target)
            to_upsert.append(
                _summary_values(module, presentation, details, present, flags, summary, today)
            )

        if to_delete:
            for condition in target_conditions(
                to_delete, LibrarySummaryRow.owner, LibrarySummaryRow.target_key
            ):
                session.execute(delete(LibrarySummaryRow).where(*condition))
        for start in range(0, len(to_upsert), 200):
            batch = to_upsert[start : start + 200]
            stmt = sqlite_insert(LibrarySummaryRow).values(batch)
            update_cols = {
                col.name: getattr(stmt.excluded, col.name)
                for col in LibrarySummaryRow.__table__.columns
                if col.name not in {"owner", "target_key"}
            }
            session.execute(
                stmt.on_conflict_do_update(
                    index_elements=["owner", "target_key"],
                    set_=update_cols,
                )
            )
        state.revision = current_rev
        # A deletion or clock reversal can lower or clear the high-water mark.
        if to_delete or (check_dates and state.max_summary_date and state.max_summary_date > today):
            state.max_summary_date = session.scalar(
                select(func.max(LibrarySummaryRow.summary_date))
            )
        elif to_upsert:
            state.max_summary_date = max(state.max_summary_date or today, today)

    def _rebuild_all(
        self, session: Session, state: LibrarySummaryStateRow, current_rev: int, today: date
    ) -> None:
        present_files = self._files.present()
        stored_details = self._details.by_target()
        item_flags = self._monitoring.flags()
        summaries = self._metadata.summaries()
        rows: list[dict[str, Any]] = []
        for module in self._modules():
            for presentation in module.presentations():
                target = presentation.target
                rows.append(
                    _summary_values(
                        module,
                        presentation,
                        stored_details.get(target),
                        present_files.get(target, {}),
                        item_flags.get(target, {}),
                        summaries.get(target),
                        today,
                    )
                )
        session.execute(delete(LibrarySummaryRow))
        if rows:
            session.execute(insert(LibrarySummaryRow), rows)
        state.revision = current_rev
        state.max_summary_date = today if rows else None

    def _resolve_single(
        self, target: LibraryTarget
    ) -> tuple[PresentableModule, TargetPresentation] | None:
        for module in self._target_modules(target):
            if module.owner != target.owner:
                continue
            try:
                return module, module.presentation(target)
            except (LookupError, ValueError):
                continue
        return None

    def _query_page(
        self,
        session: Session,
        *,
        kind: str | None,
        query: str,
        monitored: bool | None,
        missing_only: bool,
        tag_ids: Collection[int],
        sort: str,
        descending: bool,
        page: int,
        size: int,
        excluding: Collection[str],
    ) -> LibrarySummaryPage:
        s = LibrarySummaryRow
        d = TargetDetailRow
        qpa = TargetQualityProfileRow

        profile_rows = session.execute(
            select(QualityProfileRow.profile_key, QualityProfileRow.name, QualityProfileRow.domain)
        ).all()
        profile_names: dict[str, str] = {}
        profile_domains: dict[str, str] = {}
        for key, name, domain in profile_rows:
            profile_names[key] = name
            profile_domains[key] = domain

        def resolved_default_name(default: QualityProfile) -> str:
            if profile_domains.get(default.key) == default.domain:
                return profile_names[default.key]
            return default.name

        fallback_default_name = resolved_default_name(DEFAULT_PROFILE)
        default_names_by_owner = {
            owner: resolved_default_name(default)
            for owner, default in self._default_profiles.items()
        }

        conditions: list[ColumnElement[bool]] = []
        if excluding:
            conditions.append(s.owner.not_in(sorted(excluding)))
        if kind is not None:
            conditions.append(s.kind == kind)
        if monitored is not None:
            conditions.append(s.monitored.is_(monitored))
        if missing_only:
            conditions.append(s.missing_count > 0)
        if tag_ids:
            conditions.append(
                exists(
                    select(1).where(
                        TargetTagAssignmentRow.owner == s.owner,
                        TargetTagAssignmentRow.target_key == s.target_key,
                        TargetTagAssignmentRow.tag_id.in_(sorted(tag_ids)),
                    )
                )
            )

        rows: list[tuple[LibrarySummaryRow, TargetDetailRow | None, str | None]]
        if query.strip():
            matched_targets = self._matching_targets(
                session,
                query=query,
                conditions=conditions,
                sort=sort,
                descending=descending,
                profile_names=profile_names,
                default_names_by_owner=default_names_by_owner,
                fallback_default_name=fallback_default_name,
            )
            total = len(matched_targets)
            last = max(1, ceil(total / size))
            index = min(max(1, page), last)
            if total == 0:
                return LibrarySummaryPage((), index, size, 0)
            offset = (index - 1) * size
            page_targets = matched_targets[offset : offset + size]
            rows = self._hydrate_targets(session, page_targets)
        else:
            total = int(session.scalar(select(func.count()).select_from(s).where(*conditions)) or 0)
            last = max(1, ceil(total / size))
            index = min(max(1, page), last)
            if total == 0:
                return LibrarySummaryPage((), index, size, 0)

            offset = (index - 1) * size
            order_columns = self._order_columns(
                sort,
                descending,
                profile_names,
                default_names_by_owner,
                fallback_default_name,
            )
            rows = [
                (summary_row, detail_row, assigned_profile)
                for summary_row, detail_row, assigned_profile in session.execute(
                    select(s, d, qpa.profile_key)
                    .outerjoin(d, (d.owner == s.owner) & (d.target_key == s.target_key))
                    .outerjoin(qpa, (qpa.owner == s.owner) & (qpa.target_key == s.target_key))
                    .where(*conditions)
                    .order_by(*order_columns)
                    .limit(size)
                    .offset(offset)
                ).all()
            ]

        page_targets = [LibraryTarget(summary.owner, summary.target_key) for summary, _, _ in rows]
        tags_by_target: dict[LibraryTarget, list[int]] = {}
        for where in target_conditions(
            page_targets, TargetTagAssignmentRow.owner, TargetTagAssignmentRow.target_key
        ):
            tag_rows = session.execute(
                select(
                    TargetTagAssignmentRow.owner,
                    TargetTagAssignmentRow.target_key,
                    TargetTagAssignmentRow.tag_id,
                )
                .where(*where)
                .order_by(TargetTagAssignmentRow.tag_id)
            ).all()
            for owner, key, tag_id in tag_rows:
                tags_by_target.setdefault(LibraryTarget(owner, key), []).append(tag_id)

        items: list[LibrarySummaryRecord] = []
        for summary, detail_row, assigned_profile in rows:
            target = LibraryTarget(summary.owner, summary.target_key)
            details = (
                None
                if detail_row is None
                else TargetDetails(
                    target,
                    detail_row.path,
                    detail_row.monitored,
                    None if detail_row.added is None else detail_row.added.replace(tzinfo=UTC),
                    detail_row.root_folder_key,
                    detail_row.monitor_new_items is not False,
                )
            )
            owner_default_name = default_names_by_owner.get(summary.owner, fallback_default_name)
            profile = (
                owner_default_name
                if assigned_profile is None
                else profile_names.get(assigned_profile, owner_default_name)
            )
            items.append(
                LibrarySummaryRecord(
                    target=target,
                    kind=summary.kind,
                    title=summary.title,
                    sort_title=summary.sort_title,
                    year=summary.year,
                    details=details,
                    item_count=summary.item_count,
                    file_count=summary.file_count,
                    missing_count=summary.missing_count,
                    tag_ids=tuple(tags_by_target.get(target, ())),
                    poster=summary.has_remote_poster,
                    size=summary.size_bytes,
                    profile=profile,
                    status=summary.status,
                    origin=summary.origin,
                    release=summary.release_date,
                    aired=summary.aired_date,
                    rating=summary.rating,
                    author=summary.author or "",
                    narrator=summary.narrator or "",
                    runtime_minutes=summary.runtime_minutes,
                )
            )
        return LibrarySummaryPage(tuple(items), index, size, total)

    def _matching_targets(
        self,
        session: Session,
        *,
        query: str,
        conditions: Sequence[ColumnElement[bool]],
        sort: str,
        descending: bool,
        profile_names: Mapping[str, str],
        default_names_by_owner: Mapping[str, str],
        fallback_default_name: str,
    ) -> list[LibraryTarget]:
        s = LibrarySummaryRow
        d = TargetDetailRow
        qpa = TargetQualityProfileRow
        if sort == "title" and not descending:
            candidate_rows = session.execute(
                select(s.owner, s.target_key, s.title, s.sort_title, s.year).where(*conditions)
            ).all()
            scored: list[tuple[int, str, bool, int, str, str, LibraryTarget]] = []
            for owner, key, title, sort_title, year in candidate_rows:
                rank = library_match_rank(query, title=title, sort_title=sort_title, key=key)
                if rank is None:
                    continue
                scored.append(
                    (
                        rank,
                        sort_title,
                        year is None,
                        year or 0,
                        key,
                        owner,
                        LibraryTarget(owner, key),
                    )
                )
            scored.sort(key=lambda item: item[:6])
            return [item[6] for item in scored]

        order_columns = self._order_columns(
            sort,
            descending,
            profile_names,
            default_names_by_owner,
            fallback_default_name,
        )
        ordered_rows = session.execute(
            select(s.owner, s.target_key, s.title, s.sort_title)
            .outerjoin(d, (d.owner == s.owner) & (d.target_key == s.target_key))
            .outerjoin(qpa, (qpa.owner == s.owner) & (qpa.target_key == s.target_key))
            .where(*conditions)
            .order_by(*order_columns)
        ).all()
        return [
            LibraryTarget(owner, key)
            for owner, key, title, sort_title in ordered_rows
            if library_match_rank(query, title=title, sort_title=sort_title, key=key) is not None
        ]

    def _hydrate_targets(
        self, session: Session, targets: Sequence[LibraryTarget]
    ) -> list[tuple[LibrarySummaryRow, TargetDetailRow | None, str | None]]:
        s = LibrarySummaryRow
        d = TargetDetailRow
        qpa = TargetQualityProfileRow
        by_target: dict[
            LibraryTarget, tuple[LibrarySummaryRow, TargetDetailRow | None, str | None]
        ] = {}
        for where in target_conditions(targets, s.owner, s.target_key):
            chunk_rows = session.execute(
                select(s, d, qpa.profile_key)
                .outerjoin(d, (d.owner == s.owner) & (d.target_key == s.target_key))
                .outerjoin(qpa, (qpa.owner == s.owner) & (qpa.target_key == s.target_key))
                .where(*where)
            ).all()
            for summary_row, detail_row, assigned_profile in chunk_rows:
                by_target[LibraryTarget(summary_row.owner, summary_row.target_key)] = (
                    summary_row,
                    detail_row,
                    assigned_profile,
                )
        return [by_target[target] for target in targets if target in by_target]

    @staticmethod
    def _order_columns(
        sort: str,
        descending: bool,
        profile_names: Mapping[str, str],
        default_names_by_owner: Mapping[str, str],
        fallback_default_name: str,
    ) -> tuple[ColumnElement[Any], ...]:
        s = LibrarySummaryRow
        d = TargetDetailRow
        qpa = TargetQualityProfileRow
        year_tie: tuple[ColumnElement[Any], ...] = (
            case((s.year.is_(None), 1), else_=0).asc(),
            func.coalesce(s.year, 0).asc(),
            s.target_key.asc(),
            s.owner.asc(),
        )
        base_tie: tuple[ColumnElement[Any], ...] = (s.sort_title.asc(), *year_tie)
        if sort == "title":
            return (s.sort_title.desc(), *year_tie) if descending else base_tie

        primary: Any
        if sort == "year":
            primary = s.year
        elif sort == "kind":
            primary = s.kind_sort
        elif sort == "items":
            primary = s.item_count
        elif sort == "files":
            primary = s.file_count
        elif sort == "missing":
            primary = s.missing_count
        elif sort == "monitored":
            primary = s.monitored
        elif sort == "size":
            primary = s.size_bytes
        elif sort == "profile":
            fallback_sort = _text_sort(fallback_default_name)
            owner_default_expr: Any = (
                case(
                    {owner: _text_sort(name) for owner, name in default_names_by_owner.items()},
                    value=s.owner,
                    else_=fallback_sort,
                )
                if default_names_by_owner
                else fallback_sort
            )
            primary = (
                case(
                    {key: _text_sort(name) for key, name in profile_names.items()},
                    value=qpa.profile_key,
                    else_=owner_default_expr,
                )
                if profile_names
                else owner_default_expr
            )
        elif sort == "status":
            primary = s.status_sort
        elif sort == "network":
            primary = s.origin_sort
        elif sort == "author":
            primary = s.author_sort
        elif sort == "narrator":
            primary = s.narrator_sort
        elif sort == "runtime":
            primary = s.runtime_minutes
        elif sort == "release":
            primary = s.release_date
        elif sort == "aired":
            primary = s.aired_date
        elif sort == "rating":
            primary = s.rating
        elif sort == "path":
            primary = d.path
        elif sort == "added":
            primary = d.added
        else:
            raise ValueError(f"unsupported sort: {sort!r}")

        ordered_primary = primary.desc() if descending else primary.asc()
        if sort in _NULLABLE_SORTS:
            return (case((primary.is_(None), 1), else_=0).asc(), ordered_primary, *base_tie)
        return (ordered_primary, *base_tie)

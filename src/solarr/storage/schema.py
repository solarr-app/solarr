"""Relational schema shared by the runtime adapter and Alembic migrations."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    false,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class TargetRow(Base):
    __tablename__ = "library_targets"
    __table_args__ = (UniqueConstraint("owner", "target_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    owner: Mapped[str] = mapped_column(String, nullable=False)
    target_key: Mapped[str] = mapped_column(String, nullable=False)


class ItemRow(Base):
    __tablename__ = "media_items"
    __table_args__ = (UniqueConstraint("target_id", "item_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    target_id: Mapped[int] = mapped_column(
        ForeignKey("library_targets.id", ondelete="CASCADE"), nullable=False
    )
    item_key: Mapped[str] = mapped_column(String, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)


class MovieTargetRow(Base):
    __tablename__ = "movie_targets"

    target_id: Mapped[int] = mapped_column(
        ForeignKey("library_targets.id", ondelete="CASCADE"), primary_key=True
    )
    title: Mapped[str] = mapped_column(String, nullable=False)
    year: Mapped[int | None] = mapped_column(Integer)
    tmdb_id: Mapped[int | None] = mapped_column(Integer)
    imdb_id: Mapped[str | None] = mapped_column(String)
    #: The release stage automatic acquisition waits for (ADR-0060).
    minimum_availability: Mapped[str] = mapped_column(
        String, nullable=False, server_default=text("'released'")
    )


class MovieAliasRow(Base):
    __tablename__ = "movie_title_aliases"
    __table_args__ = (UniqueConstraint("target_id", "position"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    target_id: Mapped[int] = mapped_column(
        ForeignKey("movie_targets.target_id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)


class MovieEditionRow(Base):
    __tablename__ = "movie_editions"

    item_id: Mapped[int] = mapped_column(
        ForeignKey("media_items.id", ondelete="CASCADE"), primary_key=True
    )
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False)


class MovieEditionAliasRow(Base):
    __tablename__ = "movie_edition_aliases"
    __table_args__ = (UniqueConstraint("item_id", "position"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(
        ForeignKey("movie_editions.item_id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)


class TvTargetRow(Base):
    __tablename__ = "tv_targets"

    target_id: Mapped[int] = mapped_column(
        ForeignKey("library_targets.id", ondelete="CASCADE"), primary_key=True
    )
    title: Mapped[str] = mapped_column(String, nullable=False)
    preferred_shape: Mapped[str | None] = mapped_column(String)
    # The external ids a series is identified by, mirroring the movie columns.
    # NULL is "we were never told", never "this series has none".
    tvdb_id: Mapped[int | None] = mapped_column(Integer)
    tmdb_id: Mapped[int | None] = mapped_column(Integer)
    imdb_id: Mapped[str | None] = mapped_column(String)
    # The provider's ISO 3166-1 alpha-2 origin country; NULL when unknown. The
    # TV module derives the country-qualified title from it.
    original_country: Mapped[str | None] = mapped_column(String)
    # The metadata year, for year naming tokens; NULL when unknown.
    year: Mapped[int | None] = mapped_column(Integer)


class TvAliasRow(Base):
    __tablename__ = "tv_title_aliases"
    __table_args__ = (UniqueConstraint("target_id", "position"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    target_id: Mapped[int] = mapped_column(
        ForeignKey("tv_targets.target_id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String, nullable=False)
    season: Mapped[int | None] = mapped_column(Integer)
    # The season releases under this title number ``season`` as.
    scene_season: Mapped[int | None] = mapped_column(Integer)
    position: Mapped[int] = mapped_column(Integer, nullable=False)


class TvRemovedAliasRow(Base):
    """A title a person removed from a series' aliases, kept from a refresh."""

    __tablename__ = "tv_removed_aliases"
    __table_args__ = (UniqueConstraint("target_id", "position"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    target_id: Mapped[int] = mapped_column(
        ForeignKey("tv_targets.target_id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String, nullable=False)
    # What the title stood for, so restoring it restores that too.
    season: Mapped[int | None] = mapped_column(Integer)
    scene_season: Mapped[int | None] = mapped_column(Integer)
    position: Mapped[int] = mapped_column(Integer, nullable=False)


class TvEpisodeRow(Base):
    __tablename__ = "tv_episodes"

    item_id: Mapped[int] = mapped_column(
        ForeignKey("media_items.id", ondelete="CASCADE"), primary_key=True
    )
    season: Mapped[int] = mapped_column(Integer, nullable=False)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    air_date: Mapped[date | None] = mapped_column(Date)
    daily_part: Mapped[int] = mapped_column(Integer, nullable=False)
    # The metadata episode title, for episode-title naming tokens.
    title: Mapped[str | None] = mapped_column(String)
    # Scene numbering (ADR-0080): a season with a number, and/or an
    # absolute number; null when release names follow TVDB. ``scene_source``
    # distinguishes manual overrides from TheXEM mappings; ``scene_unverified``
    # marks numbers extrapolated beyond the last mapped episode.
    scene_season: Mapped[int | None] = mapped_column(Integer)
    scene_number: Mapped[int | None] = mapped_column(Integer)
    scene_absolute: Mapped[int | None] = mapped_column(Integer)
    scene_source: Mapped[str | None] = mapped_column(String)
    scene_unverified: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )


class TvAbsoluteLocatorRow(Base):
    __tablename__ = "tv_absolute_locators"
    __table_args__ = (UniqueConstraint("item_id", "is_special", "position"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(
        ForeignKey("tv_episodes.item_id", ondelete="CASCADE"), nullable=False
    )
    # Text preserves fractional special locators without a database-side cast or
    # truncation. The Phase 1A value boundary remains int/float on rehydration.
    number: Mapped[str] = mapped_column(String, nullable=False)
    is_special: Mapped[bool] = mapped_column(Boolean, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)


class AudiobookTargetRow(Base):
    __tablename__ = "audiobook_targets"

    target_id: Mapped[int] = mapped_column(
        ForeignKey("library_targets.id", ondelete="CASCADE"), primary_key=True
    )
    title: Mapped[str] = mapped_column(String, nullable=False)
    year: Mapped[int | None] = mapped_column(Integer)
    series_name: Mapped[str | None] = mapped_column(String)
    series_position: Mapped[str | None] = mapped_column(String)


class AudiobookAuthorRow(Base):
    __tablename__ = "audiobook_authors"
    __table_args__ = (UniqueConstraint("target_id", "position"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    target_id: Mapped[int] = mapped_column(
        ForeignKey("audiobook_targets.target_id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)


class AudiobookEditionRow(Base):
    __tablename__ = "audiobook_editions"
    __table_args__ = (Index("ix_audiobook_editions_audible", "audible_region", "audible_asin"),)

    item_id: Mapped[int] = mapped_column(
        ForeignKey("media_items.id", ondelete="CASCADE"), primary_key=True
    )
    language: Mapped[str | None] = mapped_column(String)
    abridged: Mapped[bool | None] = mapped_column(Boolean)
    runtime_minutes: Mapped[int | None] = mapped_column(Integer)
    release_date: Mapped[date | None] = mapped_column(Date)
    audible_asin: Mapped[str | None] = mapped_column(String)
    audible_region: Mapped[str | None] = mapped_column(String)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False)


class AudiobookEditionNarratorRow(Base):
    __tablename__ = "audiobook_edition_narrators"
    __table_args__ = (UniqueConstraint("item_id", "position"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(
        ForeignKey("audiobook_editions.item_id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)


class CatalogGenerationRow(Base):
    """Change counters, one per row, that triggers advance.

    Row 1 counts changes to the catalog tables above, row 2 to stored target
    metadata (``storage/generation.py`` names them). Triggers keep them, so a
    write from any connection or process — the server, the CLI, a migration —
    moves its counter in the same transaction. A reader that holds a value
    built at one count can reuse it until the counter moves, instead of
    reading everything again.
    """

    __tablename__ = "catalog_generation"

    id: Mapped[int] = mapped_column(primary_key=True)
    generation: Mapped[int] = mapped_column(Integer, nullable=False)


class TargetRevisionRow(Base):
    """When anything about one target last changed (ADR-0079).

    Triggers on the catalog tables and on the target-keyed host facts stamp a
    target with counter row 6 whenever a row about it is inserted, updated or
    deleted. A reader holding a whole-library read asks which targets were
    stamped since it read and reads only those again. Rows are never deleted.
    """

    __tablename__ = "target_revisions"
    __table_args__ = (Index("ix_target_revisions_revision", "revision"),)

    owner: Mapped[str] = mapped_column(String, primary_key=True)
    target_key: Mapped[str] = mapped_column(String, primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)


class CompatibilityIndexerRow(Base):
    """One indexer resource owned by a compatibility surface.

    Remote IDs are integers the compatibility client keeps as its only
    correlation handle, and each surface numbers its own resources, so two
    surfaces holding the same upstream indexer stay independent (ADR-0018
    Decision 5).
    """

    __tablename__ = "compat_indexer_resources"
    __table_args__ = (UniqueConstraint("surface", "remote_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    surface: Mapped[str] = mapped_column(String, nullable=False)
    remote_id: Mapped[int] = mapped_column(Integer, nullable=False)
    instance_key: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    # The upstream definition exactly as received, so a read answers with what
    # the client sent rather than with a lossy round trip through the host.
    document_json: Mapped[str] = mapped_column(Text, nullable=False)


class CompatibilityTagRow(Base):
    """One surface-scoped projection of a native tag identity."""

    __tablename__ = "compat_tags"
    __table_args__ = (
        UniqueConstraint("surface", "remote_id"),
        Index(
            "uq_compat_tags_live_label",
            "surface",
            "label",
            unique=True,
            sqlite_where=text("retired = 0"),
        ),
        Index(
            "uq_compat_tags_live_identity",
            "surface",
            "tag_id",
            unique=True,
            sqlite_where=text("retired = 0"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    surface: Mapped[str] = mapped_column(String, nullable=False)
    remote_id: Mapped[int] = mapped_column(Integer, nullable=False)
    label: Mapped[str] = mapped_column(String, nullable=False)
    tag_id: Mapped[int | None] = mapped_column(
        ForeignKey("native_tags.id", ondelete="RESTRICT"), nullable=True
    )
    retired: Mapped[bool] = mapped_column(Boolean, nullable=False)


class NativeTagRow(Base):
    __tablename__ = "native_tags"
    __table_args__ = ({"sqlite_autoincrement": True},)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    label: Mapped[str] = mapped_column(String, nullable=False)
    label_key: Mapped[str] = mapped_column(String, nullable=False)


class TargetTagAssignmentRow(Base):
    __tablename__ = "target_tag_assignments"

    owner: Mapped[str] = mapped_column(String, primary_key=True)
    target_key: Mapped[str] = mapped_column(String, primary_key=True)
    tag_id: Mapped[int] = mapped_column(
        ForeignKey("native_tags.id", ondelete="RESTRICT"), primary_key=True
    )


class CompatibilityUnresolvedTagAssignmentRow(Base):
    __tablename__ = "compat_unresolved_tag_assignments"

    surface: Mapped[str] = mapped_column(String, primary_key=True)
    owner: Mapped[str] = mapped_column(String, primary_key=True)
    target_key: Mapped[str] = mapped_column(String, primary_key=True)
    remote_id: Mapped[int] = mapped_column(Integer, primary_key=True)


class IndexerTagScopeRow(Base):
    __tablename__ = "indexer_tag_scopes"

    instance_key: Mapped[str] = mapped_column(
        ForeignKey("plugin_instances.instance_key", ondelete="CASCADE"), primary_key=True
    )
    tag_id: Mapped[int] = mapped_column(
        ForeignKey("native_tags.id", ondelete="RESTRICT"), primary_key=True
    )


class CompatResourceRow(Base):
    """One compatibility surface's integer id for one native record.

    The id is a stored fact allocated once, never a function of ``id`` on the
    native row, of a hash, or of the native key: an ecosystem tool keeps the
    integer it was handed for the life of its own database, so a derived id
    would silently rebind that reference the first time the native sequence
    moved (ADR-0025 Decision 1).

    Each ``(surface, resource)`` pair numbers independently, because that is
    what upstream does — one surface's series 1 and another's movie 1 are
    unrelated resources that happen to share an integer (ADR-0025 Decision 2).

    ``native_key`` is nullable so retirement can NULL it while keeping the row:
    the row goes on reserving its integer forever, and SQLite permits several
    NULLs in a unique column, so a genuinely re-created record takes a fresh id
    instead of colliding with the tombstone (ADR-0025 Decision 5).
    """

    __tablename__ = "compat_resource_ids"
    __table_args__ = (
        UniqueConstraint("surface", "resource", "remote_id"),
        UniqueConstraint("surface", "resource", "native_key"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    surface: Mapped[str] = mapped_column(String, nullable=False)
    resource: Mapped[str] = mapped_column(String, nullable=False)
    remote_id: Mapped[int] = mapped_column(Integer, nullable=False)
    native_key: Mapped[str | None] = mapped_column(String, nullable=True)
    retired: Mapped[bool] = mapped_column(Boolean, nullable=False)


class PluginInstanceRow(Base):
    __tablename__ = "plugin_instances"

    id: Mapped[int] = mapped_column(primary_key=True)
    instance_key: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    # Backfilling pre-1C.3 rows is migration 0003's job; a live default here
    # would only let a forgotten kind land silently in the indexer namespace.
    kind: Mapped[str] = mapped_column(String, nullable=False)
    name: Mapped[str] = mapped_column(String, nullable=False)
    plugin_id: Mapped[str] = mapped_column(String, nullable=False)
    config_schema_version: Mapped[int] = mapped_column(Integer, nullable=False)
    configuration_json: Mapped[str] = mapped_column(Text, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False)
    provenance: Mapped[str | None] = mapped_column(String)
    notification_events_json: Mapped[str | None] = mapped_column(Text)


class PluginConfigurationHistoryRow(Base):
    """A connection's settings from before its plugin changed them, kept for rollback.

    One copy per connection, plugin and settings version (ADR-0082). The copies
    hold secrets: no API returns them, they go with their connection or when it
    switches plugin, and the snapshot scrubber empties the table.
    """

    __tablename__ = "plugin_configuration_history"
    __table_args__ = (UniqueConstraint("instance_id", "plugin_id", "config_schema_version"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    instance_id: Mapped[int] = mapped_column(
        ForeignKey("plugin_instances.id", ondelete="CASCADE"), nullable=False
    )
    plugin_id: Mapped[str] = mapped_column(String, nullable=False)
    config_schema_version: Mapped[int] = mapped_column(Integer, nullable=False)
    configuration_json: Mapped[str] = mapped_column(Text, nullable=False)
    saved_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class QualityProfileRow(Base):
    """One host-owned selection policy over quality definitions (ADR-0022)."""

    __tablename__ = "quality_profiles"

    id: Mapped[int] = mapped_column(primary_key=True)
    profile_key: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    domain: Mapped[str] = mapped_column(
        String, nullable=False, default="video", server_default=text("'video'")
    )
    # NULL means any language, which is not the same as a profile that requires
    # the parser's own "unknown" language.
    language: Mapped[str | None] = mapped_column(String)
    min_format_score: Mapped[int] = mapped_column(Integer, nullable=False)
    # NULL means "the best quality this profile allows" rather than "no cutoff":
    # a profile is never satisfied by less than what it ranks highest.
    cutoff: Mapped[str | None] = mapped_column(String)
    cutoff_format_score: Mapped[int] = mapped_column(Integer, nullable=False)
    upgrade_allowed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    # The smallest custom-format score increase an upgrade must show at equal
    # quality (ADR-0028 Decision 7). Upstream's default is 1, which is what
    # "strictly better" already meant before this column existed.
    min_upgrade_format_score: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class QualityProfileGroupRow(Base):
    __tablename__ = "quality_profile_groups"
    __table_args__ = (UniqueConstraint("profile_id", "position"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    profile_id: Mapped[int] = mapped_column(
        ForeignKey("quality_profiles.id", ondelete="CASCADE"), nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)


class QualityProfileGroupItemRow(Base):
    __tablename__ = "quality_profile_group_items"
    __table_args__ = (UniqueConstraint("group_id", "position"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int] = mapped_column(
        ForeignKey("quality_profile_groups.id", ondelete="CASCADE"), nullable=False
    )
    # Definition ids are registry data, not rows: a profile referencing an id the
    # registry no longer defines is a validation failure, not a dangling key.
    definition_id: Mapped[str] = mapped_column(String, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)


class TargetQualityProfileRow(Base):
    """Which profile a library target uses.

    Keyed on the target's opaque owner and key rather than on the module-owned
    target row, so replacing a whole aggregate does not silently drop the
    assignment along with it.
    """

    __tablename__ = "target_quality_profiles"
    __table_args__ = (UniqueConstraint("owner", "target_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    owner: Mapped[str] = mapped_column(String, nullable=False)
    target_key: Mapped[str] = mapped_column(String, nullable=False)
    profile_key: Mapped[str] = mapped_column(String, nullable=False)


class CustomFormatRow(Base):
    __tablename__ = "custom_formats"

    id: Mapped[int] = mapped_column(primary_key=True)
    format_key: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False)
    # Carried for a syncing client that sets it; nothing reads it until this
    # host has a naming configuration (ADR-0028 Decisions 11 and 12).
    include_when_renaming: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # The media kinds the format judges, sorted and comma-joined. Migration
    # 0060 backfilled legacy empty values ("") to "movie,tv" (ADR-0090).
    media_kinds: Mapped[str] = mapped_column(String, nullable=False, default="", server_default="")


class CustomFormatSpecificationRow(Base):
    __tablename__ = "custom_format_specifications"
    __table_args__ = (UniqueConstraint("format_id", "position"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    format_id: Mapped[int] = mapped_column(
        ForeignKey("custom_formats.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String, nullable=False)
    # The untyped parameter mapping lives at this edge only; every consumer
    # rehydrates one typed specification value from it (ADR-0022 Decision 1).
    parameters_json: Mapped[str] = mapped_column(Text, nullable=False)
    # What the specification is called. Decides nothing; preserved so a client
    # reading back what it wrote sees its own labels (ADR-0028 Decision 12).
    label: Mapped[str] = mapped_column(String, nullable=False, default="")
    negate: Mapped[bool] = mapped_column(Boolean, nullable=False)
    required: Mapped[bool] = mapped_column(Boolean, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)


class QualityProfileFormatScoreRow(Base):
    __tablename__ = "quality_profile_format_scores"
    __table_args__ = (UniqueConstraint("profile_id", "format_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    profile_id: Mapped[int] = mapped_column(
        ForeignKey("quality_profiles.id", ondelete="CASCADE"), nullable=False
    )
    format_key: Mapped[str] = mapped_column(String, nullable=False)
    score: Mapped[int] = mapped_column(Integer, nullable=False)


class AcquisitionRow(Base):
    """One acquisition, keyed on the target's opaque owner and key.

    No episode number, edition, or media-kind field is persisted here: the
    owning module re-expands the target from ``owner`` and ``target_key`` on
    rehydration, which is what lets a second host resume a transfer without
    knowing what kind of thing it is transferring (ADR-0022 Decision 4).
    """

    __tablename__ = "acquisitions"
    __table_args__ = {"sqlite_autoincrement": True}  # noqa: RUF012

    id: Mapped[int] = mapped_column(primary_key=True)
    owner: Mapped[str] = mapped_column(String, nullable=False)
    target_key: Mapped[str] = mapped_column(String, nullable=False)
    state: Mapped[str] = mapped_column(String, nullable=False)
    query: Mapped[str] = mapped_column(String, nullable=False)
    message: Mapped[str] = mapped_column(String, nullable=False)
    profile_key: Mapped[str] = mapped_column(String, nullable=False)
    quality_definition_id: Mapped[str | None] = mapped_column(String, nullable=True)
    format_score: Mapped[int] = mapped_column(Integer, nullable=False)
    release_title: Mapped[str | None] = mapped_column(String, nullable=True)
    release_download_url: Mapped[str | None] = mapped_column(String, nullable=True)
    release_info_url: Mapped[str | None] = mapped_column(String, nullable=True)
    release_size: Mapped[int | None] = mapped_column(Integer, nullable=True)
    release_seeders: Mapped[int | None] = mapped_column(Integer, nullable=True)
    release_protocol: Mapped[str | None] = mapped_column(String, nullable=True)
    indexer_key: Mapped[str | None] = mapped_column(String, nullable=True)
    download_client_key: Mapped[str | None] = mapped_column(String, nullable=True)
    handle: Mapped[str | None] = mapped_column(String, nullable=True)
    # Resolved once at grab time, so a pending acquisition holds one path
    # instead of pinning the library snapshot it came from.
    layout: Mapped[str | None] = mapped_column(String, nullable=True)
    #: Leading segments of ``layout`` that are the title's folder; null means one.
    layout_folder_depth: Mapped[int | None] = mapped_column(Integer, nullable=True)
    superseded_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    superseded_reason: Mapped[str | None] = mapped_column(String, nullable=True)
    manual: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=false())
    # ``SearchFailure``: why the search led to no transfer. Null when a
    # client took or refused its release, and on rows written before the column existed.
    search_failure: Mapped[str | None] = mapped_column(String, nullable=True)
    # ``ImportFailure`` rows as JSON: the files the last import could not place. Null when it placed
    # them all, and before the column existed.
    import_failures_json: Mapped[str | None] = mapped_column(Text, nullable=True)


class ActiveTransferRow(Base):
    __tablename__ = "active_transfers"

    download_client_key: Mapped[str] = mapped_column(String, primary_key=True)
    handle: Mapped[str] = mapped_column(String, primary_key=True)
    acquisition_id: Mapped[int] = mapped_column(
        ForeignKey("acquisitions.id", ondelete="CASCADE"), nullable=False, unique=True
    )


class AcquisitionItemRow(Base):
    __tablename__ = "acquisition_items"
    __table_args__ = (UniqueConstraint("acquisition_id", "position"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    acquisition_id: Mapped[int] = mapped_column(
        ForeignKey("acquisitions.id", ondelete="CASCADE"), nullable=False
    )
    item_key: Mapped[str] = mapped_column(String, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)


class AcquisitionRejectionRow(Base):
    __tablename__ = "acquisition_rejections"
    __table_args__ = (UniqueConstraint("acquisition_id", "position"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    acquisition_id: Mapped[int] = mapped_column(
        ForeignKey("acquisitions.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String, nullable=False)
    indexer_key: Mapped[str] = mapped_column(String, nullable=False)
    reason: Mapped[str] = mapped_column(String, nullable=False)
    category: Mapped[str] = mapped_column(String, nullable=False, server_default="other")
    position: Mapped[int] = mapped_column(Integer, nullable=False)


class AcquisitionMatchedFormatRow(Base):
    __tablename__ = "acquisition_matched_formats"
    __table_args__ = (UniqueConstraint("acquisition_id", "position"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    acquisition_id: Mapped[int] = mapped_column(
        ForeignKey("acquisitions.id", ondelete="CASCADE"), nullable=False
    )
    format_key: Mapped[str] = mapped_column(String, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)


class AcquisitionFileRow(Base):
    __tablename__ = "acquisition_files"
    __table_args__ = (UniqueConstraint("acquisition_id", "position"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    acquisition_id: Mapped[int] = mapped_column(
        ForeignKey("acquisitions.id", ondelete="CASCADE"), nullable=False
    )
    path: Mapped[str] = mapped_column(String, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)


class AcquisitionHistoryRow(Base):
    """Append-only transitions.

    Never updated and never cascaded away with its acquisition: what happened
    stays answerable after the queue entry is gone.

    ``recorded`` is nullable because the column arrived after the rows did.
    Every row this host writes carries an instant; the ones written before the
    column existed carry nothing, and a backfilled guess would turn "we never
    wrote this down" into a time that reads like a measurement.
    """

    __tablename__ = "acquisition_history"
    __table_args__ = (Index("ix_acquisition_history_acquisition", "acquisition_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    acquisition_id: Mapped[int] = mapped_column(Integer, nullable=False)
    state: Mapped[str] = mapped_column(String, nullable=False)
    message: Mapped[str] = mapped_column(String, nullable=False)
    recorded: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class RemovedAcquisitionRow(Base):
    """What an acquisition was about, kept once its queue entry is removed.

    Written in the transaction that removes the entry, so its history still
    names the title, items and release. No foreign key: the acquisition is gone
    and its id is never reused (``sqlite_autoincrement``).
    """

    __tablename__ = "removed_acquisitions"
    __table_args__ = (Index("ix_removed_acquisitions_target", "owner", "target_key"),)

    acquisition_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    owner: Mapped[str] = mapped_column(String, nullable=False)
    target_key: Mapped[str] = mapped_column(String, nullable=False)
    item_keys_json: Mapped[str] = mapped_column(Text, nullable=False)
    query: Mapped[str] = mapped_column(String, nullable=False)
    quality_definition_id: Mapped[str | None] = mapped_column(String, nullable=True)
    format_score: Mapped[int] = mapped_column(Integer, nullable=False)
    release_title: Mapped[str | None] = mapped_column(String, nullable=True)


class SearchOperationRow(Base):
    __tablename__ = "search_operations"
    __table_args__ = (Index("ix_search_operations_target", "owner", "target_key", "job_id"),)

    id: Mapped[str] = mapped_column(String, primary_key=True)
    job_id: Mapped[int] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    owner: Mapped[str] = mapped_column(String, nullable=False)
    target_key: Mapped[str] = mapped_column(String, nullable=False)
    category: Mapped[str] = mapped_column(String, nullable=False)
    item_keys_json: Mapped[str] = mapped_column(String, nullable=False)
    phase: Mapped[str] = mapped_column(String, nullable=False)
    generation: Mapped[int] = mapped_column(Integer, nullable=False)
    deadline: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, nullable=False)
    acquisition_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reused: Mapped[bool] = mapped_column(Boolean, nullable=False)
    outcome: Mapped[str] = mapped_column(String, nullable=False)
    late_acquisition_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class SearchReservationRow(Base):
    __tablename__ = "search_reservations"

    owner: Mapped[str] = mapped_column(String, primary_key=True)
    target_key: Mapped[str] = mapped_column(String, primary_key=True)
    item_key: Mapped[str] = mapped_column(String, primary_key=True)
    operation_id: Mapped[str] = mapped_column(
        ForeignKey("search_operations.id", ondelete="CASCADE"), nullable=False, index=True
    )


class ItemFileRow(Base):
    """The one present file for one media item.

    Keyed on the item's opaque owner, target key, and item key rather than on
    the module-owned item row, so replacing a whole aggregate does not silently
    discard what is on disk.
    """

    __tablename__ = "item_files"
    __table_args__ = (
        UniqueConstraint("owner", "target_key", "item_key"),
        Index("ix_item_files_path", "path"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    owner: Mapped[str] = mapped_column(String, nullable=False)
    target_key: Mapped[str] = mapped_column(String, nullable=False)
    item_key: Mapped[str] = mapped_column(String, nullable=False)
    path: Mapped[str] = mapped_column(String, nullable=False)
    quality_definition_id: Mapped[str] = mapped_column(String, nullable=False)
    revision_version: Mapped[int] = mapped_column(Integer, nullable=False)
    revision_real: Mapped[int] = mapped_column(Integer, nullable=False)
    revision_is_repack: Mapped[bool] = mapped_column(Boolean, nullable=False)
    size: Mapped[int | None] = mapped_column(Integer, nullable=True)
    format_score: Mapped[int] = mapped_column(Integer, nullable=False)
    release_title: Mapped[str] = mapped_column(String, nullable=False)
    acquisition_id: Mapped[str | None] = mapped_column(String, nullable=True)
    #: When an import made this the item's file, UTC; None when unknown.
    added: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class ItemFilePartRow(Base):
    """One physical file of an item file record (ADR-0091)."""

    __tablename__ = "item_file_parts"
    __table_args__ = (
        UniqueConstraint("item_file_id", "position"),
        UniqueConstraint("item_file_id", "path"),
        Index("ix_item_file_parts_path", "path"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    item_file_id: Mapped[int] = mapped_column(
        ForeignKey("item_files.id", ondelete="CASCADE"), nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    path: Mapped[str] = mapped_column(String, nullable=False)
    role: Mapped[str] = mapped_column(String, nullable=False)
    size: Mapped[int | None] = mapped_column(Integer, nullable=True)
    missing: Mapped[bool] = mapped_column(Boolean, nullable=False)
    #: When a scan first found it gone, UTC; None while it is there.
    missing_since: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class ImportUnitJournalRow(Base):
    """One journaled multi-part publication (ADR-0091); kept once closed."""

    __tablename__ = "import_unit_journals"
    __table_args__ = (
        Index("ix_import_unit_journals_phase", "phase"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    owner: Mapped[str] = mapped_column(String, nullable=False)
    target_key: Mapped[str] = mapped_column(String, nullable=False)
    item_keys_json: Mapped[str] = mapped_column(Text, nullable=False)
    acquisition_id: Mapped[str] = mapped_column(String, nullable=False)
    root_path: Mapped[str] = mapped_column(Text, nullable=False)
    phase: Mapped[str] = mapped_column(String, nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    created: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    #: What a manual import's records will say; NULL for a download's entry.
    inventory_json: Mapped[str | None] = mapped_column(Text, nullable=True)


class ImportUnitJournalPartRow(Base):
    """A file of an open entry: one to publish, or one it supersedes.

    ``path`` is the destination of the first and the recorded name of the
    second, which has no source, staged name or role.
    """

    __tablename__ = "import_unit_journal_parts"
    __table_args__ = (UniqueConstraint("journal_id", "superseded", "position"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    journal_id: Mapped[int] = mapped_column(
        ForeignKey("import_unit_journals.id", ondelete="CASCADE"), nullable=False
    )
    superseded: Mapped[bool] = mapped_column(Boolean, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    path: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str | None] = mapped_column(Text, nullable=True)
    staged: Mapped[str | None] = mapped_column(Text, nullable=True)
    role: Mapped[str | None] = mapped_column(String, nullable=True)
    #: As text: some mounts number files past what a signed 64-bit column holds.
    inode: Mapped[str | None] = mapped_column(String, nullable=True)
    size: Mapped[int | None] = mapped_column(Integer, nullable=True)


class FileOrganizationOperationRow(Base):
    """One durable target-scoped managed-file organization manifest."""

    __tablename__ = "file_organization_operations"
    __table_args__ = (Index("ix_file_organization_target", "owner", "target_key", "created"),)

    id: Mapped[str] = mapped_column(String, primary_key=True)
    owner: Mapped[str] = mapped_column(String, nullable=False)
    target_key: Mapped[str] = mapped_column(String, nullable=False)
    target_path: Mapped[str] = mapped_column(Text, nullable=False)
    root_key: Mapped[str] = mapped_column(String, nullable=False)
    root_path: Mapped[str] = mapped_column(Text, nullable=False)
    state: Mapped[str] = mapped_column(String, nullable=False)
    job_id: Mapped[int | None] = mapped_column(
        ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True
    )
    created: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    selected_entry_ids_json: Mapped[str] = mapped_column(Text, nullable=False)


class FileOrganizationEntryRow(Base):
    """One physical source and every item-file row that shares it."""

    __tablename__ = "file_organization_entries"
    __table_args__ = (Index("ix_file_organization_entries_operation", "operation_id", "position"),)

    id: Mapped[str] = mapped_column(String, primary_key=True)
    operation_id: Mapped[str] = mapped_column(
        ForeignKey("file_organization_operations.id", ondelete="CASCADE"), nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    item_keys_json: Mapped[str] = mapped_column(Text, nullable=False)
    item_labels_json: Mapped[str] = mapped_column(Text, nullable=False)
    item_file_ids_json: Mapped[str] = mapped_column(Text, nullable=False)
    records_json: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    destination: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_device: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # As text: an inode number is unsigned, and SQLite integers are signed.
    source_inode: Mapped[str | None] = mapped_column(String, nullable=True)
    source_size: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_mtime_ns: Mapped[int | None] = mapped_column(Integer, nullable=True)
    phase: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)


class CleanupScanRow(Base):
    __tablename__ = "cleanup_scans"
    __table_args__ = (Index("ix_cleanup_scans_created", "created"),)

    id: Mapped[str] = mapped_column(String, primary_key=True)
    instance_key: Mapped[str] = mapped_column(String, nullable=False)
    age_days: Mapped[int] = mapped_column(Integer, nullable=False)
    state: Mapped[str] = mapped_column(String, nullable=False)
    job_id: Mapped[int] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    created: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    completed: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    user_count: Mapped[int] = mapped_column(Integer, nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False)
    configuration_identity: Mapped[str] = mapped_column(String, nullable=False)
    inventory_revision: Mapped[int | None] = mapped_column(Integer, nullable=True)


class CleanupCandidateRow(Base):
    __tablename__ = "cleanup_candidates"
    __table_args__ = (
        Index("ix_cleanup_candidates_scan", "scan_id", "position"),
        Index(
            "ix_cleanup_candidates_scan_status_title",
            "scan_id",
            "status",
            "title_sort",
            "owner",
            "target_key",
        ),
        Index(
            "ix_cleanup_candidates_scan_title",
            "scan_id",
            "title_sort",
            "owner",
            "target_key",
        ),
        Index(
            "ix_cleanup_candidates_scan_size",
            "scan_id",
            "size_bytes",
            "title_sort",
            "owner",
            "target_key",
        ),
        UniqueConstraint("scan_id", "owner", "target_key"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    scan_id: Mapped[str] = mapped_column(
        ForeignKey("cleanup_scans.id", ondelete="CASCADE"), nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    owner: Mapped[str] = mapped_column(String, nullable=False)
    target_key: Mapped[str] = mapped_column(String, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    title_sort: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    preset: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    match_reason: Mapped[str] = mapped_column(Text, nullable=False)
    external_id: Mapped[str | None] = mapped_column(String, nullable=True)
    added_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    age_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    file_count: Mapped[int] = mapped_column(Integer, nullable=False)
    inventory_identity: Mapped[str] = mapped_column(String, nullable=False)


class CleanupExclusionRow(Base):
    __tablename__ = "cleanup_exclusions"

    owner: Mapped[str] = mapped_column(String, primary_key=True)
    target_key: Mapped[str] = mapped_column(String, primary_key=True)


class RootFolderRow(Base):
    """One directory the library's content sits under (ADR-0026 Decision 1).

    A root folder is a record rather than the process-level ``--library-root``
    path because the ecosystem addresses it: a tool asks which roots exist
    before it offers to add anything to one. The path is unique because two
    keys naming one directory would answer as two collections of the same
    files.

    Since migration 0042 the path *is* the key: ``folder_key`` always
    equals ``path`` and stays only because ``target_details.root_folder_key``
    references it. ``name`` is an optional label nothing references.
    """

    __tablename__ = "root_folders"

    id: Mapped[int] = mapped_column(primary_key=True)
    folder_key: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    path: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    name: Mapped[str | None] = mapped_column(String, nullable=True)


class TargetDetailRow(Base):
    """Where one library target lives and how the host treats it.

    Keyed on the target's opaque owner and key rather than on the module-owned
    target row, for the reason ``TargetQualityProfileRow`` and ``ItemFileRow``
    are: replacing a whole aggregate must not silently discard facts the host
    owns rather than the media-type module. Nothing here is media-kind
    specific, so no core read has to know what kind of target it is describing.

    ``added`` is stored as a UTC instant; the store normalizes on the way in
    and re-attaches UTC on the way out, because SQLite keeps no timezone and a
    naive value read back would mean local time to the next reader.
    """

    __tablename__ = "target_details"
    __table_args__ = (UniqueConstraint("owner", "target_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    owner: Mapped[str] = mapped_column(String, nullable=False)
    target_key: Mapped[str] = mapped_column(String, nullable=False)
    path: Mapped[str | None] = mapped_column(String, nullable=True)
    monitored: Mapped[bool] = mapped_column(Boolean, nullable=False)
    added: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    #: Whether items a catalog refresh discovers in a new group (a new season)
    #: start monitored: upstream's ``monitorNewItems`` (ADR-0056). Kept out of
    #: ``TargetDetails`` so writers that replace a target's details keep it.
    monitor_new_items: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("1")
    )
    # Nullable both ways round: an imported target may name a path whose root
    # we were never told about, and deleting a root folder must not delete the
    # targets that sat under it.
    root_folder_key: Mapped[str | None] = mapped_column(
        ForeignKey("root_folders.folder_key", ondelete="SET NULL"), nullable=True
    )


class ItemMonitoringRow(Base):
    """Whether the host wants a better file for one item.

    Separate from ``TargetDetailRow`` because upstream's consumers monitor an
    episode independently of its series, and keyed on the opaque item triple
    for the same reason ``ItemFileRow`` is.
    """

    __tablename__ = "item_monitoring"
    __table_args__ = (UniqueConstraint("owner", "target_key", "item_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    owner: Mapped[str] = mapped_column(String, nullable=False)
    target_key: Mapped[str] = mapped_column(String, nullable=False)
    item_key: Mapped[str] = mapped_column(String, nullable=False)
    monitored: Mapped[bool] = mapped_column(Boolean, nullable=False)


class TargetMetadataRow(Base):
    """Strict provider-neutral metadata for one opaque library target."""

    __tablename__ = "target_metadata"
    __table_args__ = (UniqueConstraint("owner", "target_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    owner: Mapped[str] = mapped_column(String, nullable=False)
    target_key: Mapped[str] = mapped_column(String, nullable=False)
    provider_instance_key: Mapped[str] = mapped_column(String, nullable=False)
    refreshed: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    result_json: Mapped[str] = mapped_column(Text, nullable=False)
    #: Stamped by a trigger with the metadata counter whenever the row is
    #: inserted or its document or target changes, so a reader
    #: holding decoded documents re-decodes only the changed ones.
    revision: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))


class CompatQualitySizeRow(Base):
    """One surface's size limits for one upstream quality (ADR-0028, ADR-0048).

    Upstream states these as megabytes per *minute of runtime*. ADR-0048 made
    this table the native size policy as well: each media kind enforces the
    rows of the application that manages it, divided by the runtime recorded
    metadata states, so what a compat read answers is what acquisition applies.

    Keyed on ``(surface, quality_id)`` because the two applications number
    their qualities independently and ship different defaults for the same
    quality; one native row could not answer both. A missing row means the
    generated asset's captured default. ``max_size`` and ``preferred_size`` are
    nullable and mean "no limit", which upstream answers by omitting the key
    entirely.
    """

    __tablename__ = "compat_quality_sizes"
    __table_args__ = (UniqueConstraint("surface", "quality_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    surface: Mapped[str] = mapped_column(String, nullable=False)
    quality_id: Mapped[int] = mapped_column(Integer, nullable=False)
    min_size: Mapped[float] = mapped_column(Float, nullable=False)
    max_size: Mapped[float | None] = mapped_column(Float, nullable=True)
    preferred_size: Mapped[float | None] = mapped_column(Float, nullable=True)


class ImportMappingRow(Base):
    """What one upstream row became here (ADR-0022 Decision 6).

    The mapping is explicit rather than inferred from titles so a second import
    reconciles the same rows it created the first time, even after either side
    has been renamed.
    """

    __tablename__ = "import_mappings"
    __table_args__ = (UniqueConstraint("source", "source_kind", "source_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String, nullable=False)
    source_kind: Mapped[str] = mapped_column(String, nullable=False)
    source_id: Mapped[int] = mapped_column(Integer, nullable=False)
    native_key: Mapped[str] = mapped_column(String, nullable=False)


class JobRow(Base):
    """One host-owned background operation and its latest durable state.

    Jobs describe host work, not acquisition transfers. Their opaque request
    and result documents let transport adapters expose pollable commands
    without teaching this generic table about media kinds or command shapes.
    """

    __tablename__ = "jobs"
    __table_args__ = (Index("ix_jobs_state", "state"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String, nullable=False)
    request_json: Mapped[str] = mapped_column(Text, nullable=False)
    state: Mapped[str] = mapped_column(String, nullable=False)
    created: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    started: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    ended: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    message: Mapped[str] = mapped_column(String, nullable=False)
    result_json: Mapped[str] = mapped_column(Text, nullable=False)


class ReleaseBlocklistRow(Base):
    """One release a person refused for one target (ADR-0046).

    Keyed on the target's opaque owner and key like every acquisition row, and
    deliberately without a foreign key to the acquisition it came from: an
    entry outlives the queue entry it was blocked from. The release's download
    and info URLs are never stored, because indexer URLs carry credentials; the
    identity is the title, protocol, indexer, size and any magnet info hash.
    """

    __tablename__ = "release_blocklist"
    __table_args__ = (
        Index("ix_release_blocklist_target", "owner", "target_key"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    owner: Mapped[str] = mapped_column(String, nullable=False)
    target_key: Mapped[str] = mapped_column(String, nullable=False)
    item_keys_json: Mapped[str] = mapped_column(String, nullable=False)
    title: Mapped[str] = mapped_column(String, nullable=False)
    protocol: Mapped[str] = mapped_column(String, nullable=False)
    indexer_key: Mapped[str | None] = mapped_column(String, nullable=True)
    size: Mapped[int | None] = mapped_column(Integer, nullable=True)
    info_hash: Mapped[str | None] = mapped_column(String, nullable=True)
    quality_definition_id: Mapped[str | None] = mapped_column(String, nullable=True)
    reason: Mapped[str] = mapped_column(String, nullable=False)
    acquisition_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class NamingSettingRow(Base):
    """One saved naming setting of one media owner (ADR-0050).

    Keyed on the owner and the setting key a media module declares, so storage
    holds no kind-specific column: a module adding a template adds a key, not
    a migration. A setting with no row renders with its module default, which
    is how an install that never saved naming keeps its pre-existing names.
    """

    __tablename__ = "naming_settings"

    owner: Mapped[str] = mapped_column(String, primary_key=True)
    setting_key: Mapped[str] = mapped_column(String, primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)


class UserRow(Base):
    """One person who signs in to the web UI (ADR-0054, ADR-0101).

    ``username_key`` is the case-folded name the uniqueness rule is enforced
    on, so ``Alice`` and ``alice`` are one account while the name keeps the
    spelling its owner chose. Every account authenticates either locally
    (``password_hash`` set, no external link) or through a media server
    (``auth_server_key`` and ``external_user_id`` set, non-admin role).
    """

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "(password_hash IS NOT NULL AND auth_server_key IS NULL AND external_user_id IS NULL) "
            "OR (password_hash IS NULL AND auth_server_key IS NOT NULL "
            "AND external_user_id IS NOT NULL AND role != 'admin')",
            name="ck_users_auth_source",
        ),
        Index(
            "uq_users_external_identity",
            "auth_server_key",
            "external_user_id",
            unique=True,
            sqlite_where=text("auth_server_key IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String, nullable=False)
    username_key: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    password_hash: Mapped[str | None] = mapped_column(String, nullable=True)
    auth_server_key: Mapped[str | None] = mapped_column(String, nullable=True)
    external_user_id: Mapped[str | None] = mapped_column(String, nullable=True)
    role: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class UserSessionRow(Base):
    """One signed-in browser, keyed by the SHA-256 digest of its cookie token.

    The token itself is never stored: a copy of the database must not be a
    set of working cookies.
    """

    __tablename__ = "user_sessions"
    __table_args__ = (Index("ix_user_sessions_user", "user_id"),)

    token_digest: Mapped[str] = mapped_column(String, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    last_used_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class RequestRow(Base):
    """One title, or one part of it, that a person asked for (issue #106).

    ``owner`` and ``target_key`` name the title without referencing its row: a
    metadata refresh deletes and reinserts that. Removing the title clears them.
    """

    __tablename__ = "requests"
    __table_args__ = (
        Index(
            "ix_requests_title",
            "user_id",
            "owner",
            "target_key",
            "part",
            unique=True,
            sqlite_where=text("target_key IS NOT NULL AND cancelled_at IS NULL"),
        ),
        Index("ix_requests_counted", "user_id", "kind", "requested_at"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    owner: Mapped[str | None] = mapped_column(String)
    target_key: Mapped[str | None] = mapped_column(String)
    kind: Mapped[str] = mapped_column(String, nullable=False)
    #: ``[namespace, value]`` pairs, the requested one first.
    identifiers_json: Mapped[str] = mapped_column("identifiers", Text, nullable=False)
    title: Mapped[str] = mapped_column(String, nullable=False)
    year: Mapped[int | None] = mapped_column(Integer)
    #: An item group key; "" for a title that is not divided.
    part: Mapped[str] = mapped_column(String, nullable=False, server_default=text("''"))
    part_label: Mapped[str | None] = mapped_column(String)
    requested_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    #: Soft-delete timestamp (UTC); cancelled rows stay hidden but still count toward weekly limits.
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime)


class RequestAllowanceRow(Base):
    """Whether one requester may ask for one media type, and how often."""

    __tablename__ = "request_allowances"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    kind: Mapped[str] = mapped_column(String, primary_key=True)
    allowed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    weekly_limit: Mapped[int | None] = mapped_column(Integer)


class HostSettingRow(Base):
    """One saved host-wide setting (ADR-0049).

    Keyed by name, so a later setting adds a key rather than a migration. A
    setting with no row takes its default, which is how an install that never
    saved one keeps its earlier behavior.
    """

    __tablename__ = "host_settings"

    setting_key: Mapped[str] = mapped_column(String, primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)


class ScheduledTaskRow(Base):
    """When one periodic host task last ran (ADR-0055).

    Only the schedule is durable: a pass interrupted by shutdown keeps its
    start time and is not replayed, because each task's own records say what
    is left to do.
    """

    __tablename__ = "scheduled_tasks"

    task_key: Mapped[str] = mapped_column(String, primary_key=True)
    last_started: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    last_finished: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_summary: Mapped[str] = mapped_column(Text, nullable=False)


class SearchSweepItemRow(Base):
    """The sweep's backoff for one item it searched without a grab (ADR-0055).

    Keyed on the item's opaque owner, target and item keys, like item files,
    so a module rewriting its catalog does not discard the schedule.
    """

    __tablename__ = "search_sweep_items"

    owner: Mapped[str] = mapped_column(String, primary_key=True)
    target_key: Mapped[str] = mapped_column(String, primary_key=True)
    item_key: Mapped[str] = mapped_column(String, primary_key=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False)
    last_searched: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    next_due: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    #: The item's date when it was searched; a different date resets the backoff.
    dated: Mapped[date | None] = mapped_column(Date, nullable=True)


class ProviderStatusRow(Base):
    """One plugin instance's failure back-off (ADR-0059).

    Upstream's ``IndexerStatus``/``DownloadClientStatus`` rows, keyed on the
    instance's kind and stable key rather than a foreign key, so the row
    outlives an instance that is briefly unavailable and is removed with it.
    """

    __tablename__ = "provider_status"

    kind: Mapped[str] = mapped_column(String, primary_key=True)
    instance_key: Mapped[str] = mapped_column(String, primary_key=True)
    escalation_level: Mapped[int] = mapped_column(Integer, nullable=False)
    initial_failure: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    most_recent_failure: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    disabled_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class UserInterfacePreferencesRow(Base):
    """One account's interface preferences document (ADR-0062).

    The document is JSON the host validated before writing; its shape and
    versioning are owned by :mod:`solarr.preferences`, so a later preference
    adds a key to the document rather than a column. Removing the account
    removes its preferences with it.
    """

    __tablename__ = "user_interface_preferences"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    document: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class MediaInfoRow(Base):
    """What ffprobe read from one managed file (ADR-0070).

    Keyed by path, not by item: several items can share one file. The size and
    modification time say which version of the file was read, so a replaced or
    rewritten file reads as unanalysed again; ``error`` holds why the last read
    failed, with no facts.
    """

    __tablename__ = "media_info"

    path: Mapped[str] = mapped_column(String, primary_key=True)
    size: Mapped[int] = mapped_column(Integer, nullable=False)
    mtime_ns: Mapped[int] = mapped_column(Integer, nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    analysed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    facts_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class LibrarySummaryStateRow(Base):
    """Sync watermark for the materialized ``library_summaries`` table."""

    __tablename__ = "library_summary_state"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    revision: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_summary_date: Mapped[date | None] = mapped_column(Date, nullable=True)


class LibrarySummaryRow(Base):
    """Per-target materialized summary for SQL-paged combined-library reads."""

    __tablename__ = "library_summaries"
    __table_args__ = (
        Index("ix_library_summaries_title_order", "sort_title", "year", "target_key", "owner"),
        Index("ix_library_summaries_date_rollover", "next_date_change"),
    )

    owner: Mapped[str] = mapped_column(String, primary_key=True)
    target_key: Mapped[str] = mapped_column(String, primary_key=True)
    target_key_sort: Mapped[str] = mapped_column(String, nullable=False)
    kind: Mapped[str] = mapped_column(String, nullable=False)
    kind_sort: Mapped[str | None] = mapped_column(String, nullable=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    sort_title: Mapped[str] = mapped_column(Text, nullable=False)
    year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    monitored: Mapped[bool] = mapped_column(Boolean, nullable=False)
    item_count: Mapped[int] = mapped_column(Integer, nullable=False)
    file_count: Mapped[int] = mapped_column(Integer, nullable=False)
    missing_count: Mapped[int] = mapped_column(Integer, nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    has_remote_poster: Mapped[bool] = mapped_column(Boolean, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False)
    status_sort: Mapped[str | None] = mapped_column(String, nullable=True)
    origin: Mapped[str] = mapped_column(String, nullable=False)
    origin_sort: Mapped[str | None] = mapped_column(String, nullable=True)
    author: Mapped[str | None] = mapped_column(Text, nullable=True, server_default=text("''"))
    author_sort: Mapped[str | None] = mapped_column(Text, nullable=True)
    narrator: Mapped[str | None] = mapped_column(Text, nullable=True, server_default=text("''"))
    narrator_sort: Mapped[str | None] = mapped_column(Text, nullable=True)
    runtime_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    release_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    aired_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    rating: Mapped[float | None] = mapped_column(Float, nullable=True)
    summary_date: Mapped[date] = mapped_column(Date, nullable=False)
    next_date_change: Mapped[date | None] = mapped_column(Date, nullable=True)

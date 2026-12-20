"""Configurable naming for future imports (ADR-0050).

The host owns persistence, validation order and the write seam; each media
module owns what its settings mean. This service reads no media kind: it is
handed one :class:`~solarr.media.NamingScheme` per library owner and asks it
every question about tokens, requirements, samples and folders.

Saving settings changes how the *next* target folder and the *next* imported
file are named. It never touches a file already on disk and never moves a
target's recorded folder; adopting new names for existing files is a separate,
explicit operation.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from solarr.host import WriteCoordinator
from solarr.media import NamingExample, NamingField, NamingScheme
from solarr.media._naming import resolve_values
from solarr.storage.naming import NamingSettingsStore
from solarr_plugin_api import MetadataResult

__all__ = ["NamingConfig", "NamingPreview", "NamingRejectedError", "NamingService"]


@dataclass(frozen=True, slots=True)
class NamingConfig:
    """One owner's saved naming: its fields, current values and examples."""

    owner: str
    fields: tuple[NamingField, ...]
    values: Mapping[str, str]
    examples: tuple[NamingExample, ...]


@dataclass(frozen=True, slots=True)
class NamingPreview:
    """What saving these values would do, without saving them.

    ``examples`` is empty whenever ``problems`` is not: a sample rendered from
    a template that would be refused shows a destination nothing will ever
    write, which is the one thing a preview must not do.
    """

    owner: str
    values: Mapping[str, str]
    problems: Mapping[str, str]
    examples: tuple[NamingExample, ...]


class NamingRejectedError(ValueError):
    """Settings refused before anything was stored, field by field."""

    def __init__(self, owner: str, problems: Mapping[str, str]) -> None:
        self.owner = owner
        self.problems = dict(problems)
        detail = "; ".join(f"{key}: {message}" for key, message in sorted(self.problems.items()))
        super().__init__(f"naming settings for {owner} were refused: {detail}")


class NamingService:
    def __init__(
        self,
        schemes: Mapping[str, NamingScheme],
        store: NamingSettingsStore,
        writes: WriteCoordinator,
    ) -> None:
        self._schemes = dict(schemes)
        self._store = store
        self._writes = writes

    def owners(self) -> tuple[str, ...]:
        return tuple(self._schemes)

    def values(self, owner: str) -> dict[str, str]:
        """The owner's complete settings, stored values over defaults.

        A stored key the scheme no longer declares is ignored rather than
        failing every import: it was valid when saved, and nothing reads it.
        """

        return resolve_values(self._scheme(owner).fields, self.stored(owner))

    def stored(self, owner: str) -> dict[str, str]:
        """The settings saved for ``owner``, without the defaults of unsaved ones."""

        known = {field.key for field in self._scheme(owner).fields}
        return {key: value for key, value in self._store.values(owner).items() if key in known}

    def config(self, owner: str) -> NamingConfig:
        scheme = self._scheme(owner)
        values = self.values(owner)
        return NamingConfig(owner, scheme.fields, values, scheme.examples(values))

    def preview(self, owner: str, changes: Mapping[str, str]) -> NamingPreview:
        scheme = self._scheme(owner)
        values = resolve_values(scheme.fields, {**self.values(owner), **changes})
        problems = scheme.problems(values)
        examples = () if problems else scheme.examples(values)
        return NamingPreview(owner, values, problems, examples)

    def save(self, owner: str, changes: Mapping[str, str]) -> NamingConfig:
        """Validate and store settings; a refused field stores nothing at all."""

        def write() -> NamingConfig:
            preview = self.preview(owner, changes)
            if preview.problems:
                raise NamingRejectedError(owner, preview.problems)
            self._store.replace(owner, preview.values)
            return self.config(owner)

        return self._writes.run(write)

    def folder_name(
        self, owner: str, title: str, year: int | None, identifiers: Mapping[str, str]
    ) -> str:
        """The folder a new target of ``owner`` is filed under, by current settings."""

        return self._scheme(owner).folder_name(self.values(owner), title, year, identifiers)

    def metadata_folder(self, owner: str, metadata: MetadataResult) -> str:
        """:meth:`folder_name` for a work as a metadata provider resolved it."""

        identifiers: dict[str, str] = {}
        for identifier in metadata.identifiers:
            identifiers.setdefault(identifier.namespace.casefold(), identifier.value)
        return self.folder_name(owner, metadata.title, metadata.year, identifiers)

    def _scheme(self, owner: str) -> NamingScheme:
        try:
            return self._schemes[owner]
        except KeyError:
            raise LookupError(f"no naming settings for owner: {owner!r}") from None

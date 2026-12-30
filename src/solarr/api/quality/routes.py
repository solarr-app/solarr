"""Quality definitions, size limits, profiles, custom formats and assignments."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from solarr.api.kernel import (
    MAX_NAME_LENGTH,
    LibraryManage,
    LibraryRead,
    Runtime,
    RuntimeDep,
    SettingsManage,
    parse_target,
    problem,
)
from solarr.api.quality.models import (
    CustomFormatExportResponse,
    CustomFormatImportResponse,
    CustomFormatResponse,
    CustomFormatTranslationResponse,
    FormatTestResponse,
    QualityAssignmentResponse,
    QualityDefinitionResponse,
    QualityProfileResponse,
    QualitySizeResponse,
)
from solarr.api.quality.payloads import (
    custom_format_payload,
    format_test_payload,
    quality_assignment_payload,
    quality_definition_payload,
    quality_profile_payload,
    specification_payload,
)
from solarr.api.shared import RemovedResponse
from solarr.compat.format_transfer import (
    FormatExport,
    FormatImport,
    FormatTranslation,
    ImportedFormat,
    SpecificationLoss,
    TranslatedFormat,
    export_formats,
    import_documents,
    translate_documents,
)
from solarr.media import ClaimCoordinator, LibraryTarget, TargetPresentation
from solarr.policy.formats import (
    DEFAULT_VIDEO_KINDS,
    CustomFormat,
    ReleaseContext,
    SpecificationKind,
    evaluate,
    names_language,
    specification,
)
from solarr.policy.profiles import QualitySizeService, SizeChange, name_slug
from solarr.quality.definitions import (
    DEFAULT_AUDIOBOOK_PROFILE_KEY,
    DEFAULT_PROFILE_KEY,
    VIDEO_DOMAIN,
    QualityGroup,
    QualityProfile,
    QualityProfileInUseError,
)
from solarr.quality.sizes import SizeLimit
from solarr_parser import Language, parse


def _titled(host: Runtime, release: str, media_kind: str | None) -> TargetPresentation | None:
    """The one library title a release name belongs to; None for none or several."""

    modules = {
        module.owner: module
        for module in host.media_types.modules()
        if media_kind is None or module.owner == media_kind
    }
    claims = ClaimCoordinator(tuple(modules.values())).resolve(release)
    targets = {claim.target for claim in claims}
    if len(targets) != 1:
        return None
    target = targets.pop()
    return modules[target.owner].presentation(target)


def _specification_loss_payload(loss: SpecificationLoss) -> dict[str, object]:
    """One condition that did not survive, named and classified.

    ``reason`` is a token, never a sentence. The client renders it in its
    reader's own language; a host that shipped the prose would be writing
    English into every interface that ever displays this.
    """

    return {"implementation": loss.implementation, "reason": loss.reason}


def _translated_format_payload(item: TranslatedFormat) -> dict[str, object]:
    """What one document would become, before anything is written.

    The conditions come back in the native shape the ordinary per-format write
    accepts, so a caller can show the preview and then store exactly what it
    showed rather than re-sending the document and hoping for the same answer.
    """

    return {
        "name": item.name,
        "key": item.key,
        "conflict": item.conflict,
        "enabled": item.enabled,
        "include_when_renaming": item.include_when_renaming,
        "specifications": [specification_payload(entry) for entry in item.specifications],
        "losses": [_specification_loss_payload(loss) for loss in item.losses],
    }


def _format_translation_payload(report: FormatTranslation) -> dict[str, object]:
    """Every document's projected outcome. Nothing has been written."""

    return {"formats": [_translated_format_payload(item) for item in report.formats]}


def _imported_format_payload(item: ImportedFormat) -> dict[str, object]:
    """What became of one submitted document, stored or not."""

    return {
        "name": item.name,
        "key": item.key,
        "stored": item.stored,
        "replaced": item.replaced,
        "enabled": item.enabled,
        "specifications": item.specifications,
        "losses": [_specification_loss_payload(loss) for loss in item.losses],
        "refusal": item.refusal,
    }


def _format_import_payload(report: FormatImport) -> dict[str, object]:
    """Every document's outcome, with the counts a reader needs first.

    ``disabled`` is stated rather than left to be counted off the rows: those
    formats are stored and are scoring nothing, and that is the part of the
    answer a person has to act on.
    """

    return {
        "stored": report.stored,
        "refused": report.refused,
        "disabled": report.disabled,
        "formats": [_imported_format_payload(item) for item in report.formats],
    }


def _format_export_payload(report: FormatExport) -> dict[str, object]:
    """Stored formats as upstream documents, each with its own omissions."""

    return {
        "formats": [
            {
                "key": item.key,
                "name": item.name,
                "document": item.document,
                "losses": [_specification_loss_payload(loss) for loss in item.losses],
            }
            for item in report.formats
        ]
    }


_RESERVED_PROFILE_KEYS = frozenset({DEFAULT_PROFILE_KEY, DEFAULT_AUDIOBOOK_PROFILE_KEY})


class ProfileBody(BaseModel):
    #: Omitted on create, the host derives it from ``name`` (see ``_free_key``).
    key: str | None = None
    name: str
    groups: list[list[str]]
    #: Omitted on create, defaults to ``video``; omitted on update, keeps the stored domain.
    domain: str | None = None
    language: str | None = None
    format_scores: dict[str, int] = Field(default_factory=dict[str, int])
    min_format_score: int = 0
    cutoff: str | None = None
    cutoff_format_score: int = 0
    upgrade_allowed: bool = True
    min_upgrade_format_score: int = 1


class QualitySizeBody(BaseModel):
    """One media kind's limit for one quality, in MB per minute (ADR-0048)."""

    kind: str
    definition: str
    minimum: float = Field(allow_inf_nan=False)
    #: ``None`` (or ``0``) is unlimited.
    maximum: float | None = Field(default=None, allow_inf_nan=False)
    #: The size releases are ranked towards; ``None`` prefers the
    #: largest. Omitted, the row keeps its preference, clamped into the range.
    preferred: float | None = Field(default=None, allow_inf_nan=False)


class SpecificationBody(BaseModel):
    kind: str
    parameters: dict[str, str]
    negate: bool = False
    required: bool = False
    label: str = ""


class FormatBody(BaseModel):
    #: Omitted on create, the host derives it from ``name`` (see ``_free_key``).
    key: str | None = None
    name: str
    specifications: list[SpecificationBody]
    enabled: bool = True
    include_when_renaming: bool = False
    #: The media kinds (``GET /api/v1/media-kinds``) whose releases the format
    #: judges. Left out or empty on create, defaults to the video kinds
    #: (``movie``, ``tv``); left out on update, keeps the kinds it had.
    media_kinds: list[str] | None = None


class FormatTestBody(BaseModel):
    """One release to explain, and the profile to score it under.

    ``size`` is separate because a size specification tests a fact no title
    carries; ``profile`` is optional because "which formats match this" is a
    question worth asking before any profile scores them.
    """

    title: str = Field(max_length=MAX_NAME_LENGTH)
    size: int | None = None
    profile: str | None = None
    #: Explain only the formats judging this media kind, as a title of that
    #: kind would be judged; every format when omitted.
    media_kind: str | None = None


class FormatImportBody(BaseModel):
    """Upstream custom-format documents to translate into stored formats.

    ``surface`` is required and never guessed. The two applications number
    their sources differently, so the same document read against the wrong one
    yields a format that tests the wrong thing — a failure nothing downstream
    can detect, which is exactly the kind this host refuses to risk on a
    default.

    ``documents`` is declared as open objects on purpose. What they carry is
    upstream's own resource shape, key for key, and naming those keys in this
    module would move upstream's vocabulary into core. The translation and the
    keys both live behind the compatibility boundary; what comes back is a
    typed native report.

    ``replace`` decides what an existing key means. Left alone, a document
    whose name is already stored is refused and said so, because overwriting a
    format someone has since edited by hand is not what "import a guide"
    usually means. Set, it overwrites deliberately.
    """

    surface: str
    documents: list[dict[str, Any]]
    replace: bool = False
    #: The media kinds a new format judges; omitted or empty defaults to the
    #: video kinds (``movie``, ``tv``). A guide written for one application is
    #: usually imported for its kind alone.
    media_kinds: list[str] = Field(default_factory=list)


class FormatExportBody(BaseModel):
    """Which stored formats to write back out, and for which application.

    ``keys`` left null exports the whole library of formats, which is the
    common request; naming keys exports exactly those, and an unknown one is a
    404 rather than a silently shorter file.
    """

    surface: str
    keys: list[str] | None = None


class ProfileAssignmentBody(BaseModel):
    """The profile one target selects releases with, or no profile at all.

    ``profile`` is nullable for the same reason it is on
    :class:`BulkEditBody`, and clearing it means the same thing here: a null
    drops the target's own assignment so it inherits the default profile
    again, which is a real editorial decision and not a way of saying nothing.
    A deployment that redefines the default is the whole point of inheriting
    it, so returning a target to the default has to be sayable.

    The field is required, though, where the bulk body's is optional. A bulk
    edit carries two independent edits and has to distinguish leaving the
    assignment alone from clearing it; this body edits one thing, so a request
    that omits it is not an edit at all and is refused rather than answered
    with a no-op that reads like success.
    """

    target: str
    profile: str | None


def _quality_sizes(service: QualitySizeService) -> list[dict[str, object]]:
    return [
        {
            "kind": entry.kind,
            "definition": entry.definition,
            "minimum": entry.limit.minimum,
            "maximum": entry.limit.maximum,
            "preferred": entry.limit.preferred,
            "configured": entry.configured,
            "default_minimum": entry.default.minimum,
            "default_maximum": entry.default.maximum,
            "default_preferred": entry.default.preferred,
        }
        for kind in service.kinds
        for entry in service.limits(kind)
    ]


def _assignment_payload(host: Runtime, target: LibraryTarget) -> dict[str, object]:
    return quality_assignment_payload(
        target, host.profiles.assignment(target), host.profiles.effective(target)
    )


def _free_key(name: str, taken: frozenset[str], fallback: str) -> str:
    """The key a new named setting takes: a slug of its name, disambiguated.

    A person names a profile or format; the key is the host's stable handle for
    it, so the web UI asks only for the name. ``taken`` holds the keys already
    in use; a race between two creates is :func:`_add_named`'s to settle.
    """

    slug = name_slug(name, fallback)
    if slug not in taken:
        return slug
    suffix = 2
    while f"{slug}-{suffix}" in taken:
        suffix += 1
    return f"{slug}-{suffix}"


#: Derivations a create tries before giving up; each loss means another create
#: took the key between this one's read and its write.
_KEY_ATTEMPTS = 5


def _add_named[ItemT](
    name: str,
    fallback: str,
    taken: Callable[[], frozenset[str]],
    add: Callable[[str], ItemT],
) -> ItemT:
    """Store a new named setting under a key derived from its name.

    Nobody typed the key, so a conflict over it is not theirs to resolve: two
    concurrent creates of one name both read the same free key, and the loser
    derives again from the library as it now stands. Anything the name itself
    is refused for still reaches the caller.
    """

    for _ in range(_KEY_ATTEMPTS - 1):
        try:
            return add(_free_key(name, taken(), fallback))
        except FileExistsError:
            continue
    return add(_free_key(name, taken(), fallback))


def _validate_domain(host: Runtime, domain: str) -> None:
    if domain not in host.profiles.domains:
        raise ValueError(f"unknown quality domain: {domain!r}")


def _profile(body: ProfileBody, key: str, *, default_domain: str = VIDEO_DOMAIN) -> QualityProfile:
    return QualityProfile(
        None,
        key,
        body.name,
        tuple(QualityGroup(tuple(group)) for group in body.groups),
        Language(body.language) if body.language is not None else None,
        dict(body.format_scores),
        body.min_format_score,
        body.cutoff,
        body.cutoff_format_score,
        body.upgrade_allowed,
        body.min_upgrade_format_score,
        domain=default_domain if body.domain is None else body.domain,
    )


def _known_kinds(host: Runtime, kinds: Sequence[str]) -> frozenset[str]:
    """``kinds`` as a scope, or a refusal naming the first the host does not run."""

    known = host.formats.known_media_kinds()
    unknown = [kind for kind in kinds if kind not in known]
    if unknown:
        raise ValueError(f"unknown media kind: {unknown[0]!r}")
    return frozenset(kinds)


def _format(body: FormatBody, key: str, kept: frozenset[str] = DEFAULT_VIDEO_KINDS) -> CustomFormat:
    """The format ``body`` describes; ``kept`` is its scope when the body states none."""

    if body.media_kinds is None:
        kinds = kept or DEFAULT_VIDEO_KINDS
    else:
        kinds = frozenset(body.media_kinds) or DEFAULT_VIDEO_KINDS
    return CustomFormat(
        None,
        key,
        body.name,
        tuple(
            specification(
                SpecificationKind(entry.kind),
                entry.parameters,
                negate=entry.negate,
                required=entry.required,
                label=entry.label,
            )
            for entry in body.specifications
        ),
        body.enabled,
        body.include_when_renaming,
        kinds,
    )


def build_router() -> APIRouter:
    router = APIRouter()

    @router.get(
        "/api/v1/quality-definitions",
        operation_id="listQualityDefinitions",
        response_model=list[QualityDefinitionResponse],
        dependencies=[LibraryRead],
    )
    def list_quality_definitions(host: RuntimeDep) -> list[dict[str, object]]:
        return [
            quality_definition_payload(definition)
            for domain in host.profiles.domains
            for definition in host.profiles.registry_for(domain).definitions
        ]

    @router.get(
        "/api/v1/quality-sizes",
        operation_id="listQualitySizes",
        response_model=list[QualitySizeResponse],
        dependencies=[LibraryRead],
    )
    def list_quality_sizes(host: RuntimeDep) -> list[dict[str, object]]:
        """Every media kind's effective size limits, per native quality (ADR-0048)."""

        return _quality_sizes(host.quality_sizes)

    @router.put(
        "/api/v1/quality-sizes",
        operation_id="updateQualitySizes",
        response_model=list[QualitySizeResponse],
        dependencies=[SettingsManage],
    )
    def update_quality_sizes(
        body: list[QualitySizeBody], host: RuntimeDep
    ) -> list[dict[str, object]]:
        """Store the named limits, leaving every other quality as it is.

        Every entry is validated before any is stored, so a refused request
        changes nothing; the answer is the whole table as it now stands.
        """

        try:
            changes = [
                SizeChange(
                    entry.kind,
                    entry.definition,
                    SizeLimit(entry.minimum, entry.maximum, entry.preferred),
                    "preferred" in entry.model_fields_set,
                )
                for entry in body
            ]
            host.quality_sizes.configure(changes)
        except (LookupError, ValueError) as error:
            # An unknown kind or quality in a body is a malformed request, not
            # a missing resource: the path names the whole table.
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from None
        return _quality_sizes(host.quality_sizes)

    @router.delete(
        "/api/v1/quality-sizes",
        operation_id="resetQualitySizes",
        response_model=list[QualitySizeResponse],
        dependencies=[SettingsManage],
    )
    def reset_quality_sizes(host: RuntimeDep) -> list[dict[str, object]]:
        """Forget every stored limit of every media kind in one write.

        Every row answers its captured upstream default again, on the native
        and compat reads alike; a table already at its defaults succeeds
        unchanged. The answer is the whole table, as the PUT's is.
        """

        host.quality_sizes.reset_all()
        return _quality_sizes(host.quality_sizes)

    @router.delete(
        "/api/v1/quality-sizes/{kind}/{definition}",
        operation_id="resetQualitySize",
        response_model=list[QualitySizeResponse],
        dependencies=[SettingsManage],
    )
    def reset_quality_size(kind: str, definition: str, host: RuntimeDep) -> list[dict[str, object]]:
        """Forget one stored limit, so it reads the captured upstream default again.

        Resetting a row that already holds its default changes nothing and
        succeeds; an unknown kind or quality is 404. Native and compat reads
        both answer the default afterwards. The answer is the whole table, as
        the PUT's is.
        """

        try:
            host.quality_sizes.reset(kind, definition)
        except LookupError as error:
            raise problem(error) from None
        return _quality_sizes(host.quality_sizes)

    @router.post(
        "/api/v1/quality-profiles",
        operation_id="addQualityProfile",
        response_model=QualityProfileResponse,
        status_code=status.HTTP_201_CREATED,
        dependencies=[SettingsManage],
    )
    def add_profile(body: ProfileBody, host: RuntimeDep) -> dict[str, object]:
        try:
            _validate_domain(host, VIDEO_DOMAIN if body.domain is None else body.domain)
            if body.key:
                if body.key == DEFAULT_AUDIOBOOK_PROFILE_KEY:
                    raise ValueError(f"quality profile key {body.key!r} is reserved")
                return quality_profile_payload(
                    host.profiles.add(_profile(body, body.key), distinct_name=True)
                )
            stored = _add_named(
                body.name,
                "profile",
                lambda: (
                    frozenset(item.key for item in host.profiles.list()) | _RESERVED_PROFILE_KEYS
                ),
                lambda key: host.profiles.add(_profile(body, key), distinct_name=True),
            )
            return quality_profile_payload(stored)
        except (FileExistsError, LookupError, TypeError, ValueError) as error:
            raise problem(error) from None

    @router.get(
        "/api/v1/quality-profiles",
        operation_id="listQualityProfiles",
        response_model=list[QualityProfileResponse],
        dependencies=[LibraryRead],
    )
    def list_profiles(host: RuntimeDep) -> list[dict[str, object]]:
        return [quality_profile_payload(profile) for profile in host.profiles.list()]

    @router.get(
        "/api/v1/quality-profiles/{key}",
        operation_id="getQualityProfile",
        response_model=QualityProfileResponse,
        dependencies=[LibraryRead],
    )
    def get_profile(key: str, host: RuntimeDep) -> dict[str, object]:
        try:
            return quality_profile_payload(host.profiles.get(key))
        except LookupError as error:
            raise problem(error) from None

    @router.put(
        "/api/v1/quality-profiles/{key}",
        operation_id="updateQualityProfile",
        response_model=QualityProfileResponse,
        dependencies=[SettingsManage],
    )
    def update_profile(key: str, body: ProfileBody, host: RuntimeDep) -> dict[str, object]:
        if body.key not in (None, key):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "path and body keys differ")
        try:
            held = host.profiles.get(key)
            if body.domain is not None:
                _validate_domain(host, body.domain)
            return quality_profile_payload(
                host.profiles.replace(
                    _profile(body, key, default_domain=held.domain), distinct_name=True
                )
            )
        except (LookupError, TypeError, ValueError) as error:
            raise problem(error) from None

    @router.delete(
        "/api/v1/quality-profiles/{key}",
        operation_id="removeQualityProfile",
        response_model=RemovedResponse,
        dependencies=[SettingsManage],
    )
    def remove_profile(key: str, host: RuntimeDep) -> dict[str, object]:
        try:
            host.profiles.remove(key)
        except (LookupError, QualityProfileInUseError) as error:
            raise problem(error) from None
        return {"key": key, "removed": True}

    @router.post(
        "/api/v1/custom-formats",
        operation_id="addCustomFormat",
        response_model=CustomFormatResponse,
        status_code=status.HTTP_201_CREATED,
        dependencies=[SettingsManage],
    )
    def add_format(body: FormatBody, host: RuntimeDep) -> dict[str, object]:
        try:
            if body.key:
                stored = host.formats.add(_format(body, body.key), distinct_name=True)
            else:
                stored = _add_named(
                    body.name,
                    "format",
                    lambda: frozenset(item.key for item in host.formats.list()),
                    lambda key: host.formats.add(_format(body, key), distinct_name=True),
                )
            return custom_format_payload(stored)
        except (FileExistsError, LookupError, ValueError) as error:
            raise problem(error) from None

    @router.post(
        "/api/v1/custom-formats/test",
        operation_id="testCustomFormats",
        response_model=FormatTestResponse,
        dependencies=[LibraryRead],
    )
    def test_formats(body: FormatTestBody, host: RuntimeDep) -> dict[str, object]:
        """Explain one release against the stored formats, storing nothing.

        The same parse and the same arithmetic the decision path runs, reported
        instead of acted on: a format written against a release nobody has yet
        is otherwise only testable by waiting for that release to appear.
        """

        if not body.title.strip():
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "title must be non-blank")
        if body.size is not None and body.size < 0:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "size must not be negative")
        if body.media_kind is not None:
            try:
                _known_kinds(host, (body.media_kind,))
            except ValueError as error:
                raise problem(error) from None
        scores: Mapping[str, int] | None = None
        if body.profile is not None:
            try:
                scores = host.profiles.get(body.profile).format_scores
            except LookupError as error:
                raise problem(error) from None
        interpretation = parse(body.title)
        if interpretation is None:
            # Not a failure of the formats: the host could not read this string
            # as a release at all, and saying so beats reporting eight formats
            # that "did not match" something that was never parsed.
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"{body.title!r} is not recognizable as a release name",
            )
        formats = tuple(
            item
            for item in host.formats.list()
            if body.media_kind is None or item.applies_to(body.media_kind)
        )
        # A release that names no language is judged in its title's own, so the
        # tester finds the title as the decision path would be given it.
        title = (
            None if names_language(interpretation) else _titled(host, body.title, body.media_kind)
        )
        context = ReleaseContext(
            interpretation,
            body.size,
            None if title is None else host.profiles.original_language(title.target),
        )
        return format_test_payload(context, evaluate(formats, context), scores, body.profile, title)

    @router.get(
        "/api/v1/custom-formats",
        operation_id="listCustomFormats",
        response_model=list[CustomFormatResponse],
        dependencies=[LibraryRead],
    )
    def list_formats(host: RuntimeDep) -> list[dict[str, object]]:
        return [custom_format_payload(item) for item in host.formats.list()]

    @router.post(
        "/api/v1/custom-formats/translate",
        operation_id="translateCustomFormats",
        response_model=CustomFormatTranslationResponse,
        dependencies=[LibraryRead],
    )
    def translate_formats(body: FormatImportBody, host: RuntimeDep) -> dict[str, object]:
        """Say what these documents would become, without storing any of them.

        The preview exists so a person can see what a guide costs before it
        costs them: which conditions this host cannot express, and therefore
        which formats would arrive switched off. A route that stored as it
        translated would have spent that decision by the time it reported.

        The conditions come back in the shape ``POST /api/v1/custom-formats``
        accepts, so a caller stores exactly what it previewed rather than
        re-sending the document and trusting it to translate the same way
        twice.
        """

        try:
            report = translate_documents(
                host.formats,
                body.surface,
                body.documents,
                _known_kinds(host, body.media_kinds) or DEFAULT_VIDEO_KINDS,
            )
        except ValueError as error:
            raise problem(error) from None
        return _format_translation_payload(report)

    @router.post(
        "/api/v1/custom-formats/import",
        operation_id="importCustomFormats",
        response_model=CustomFormatImportResponse,
        dependencies=[SettingsManage],
    )
    def import_formats(body: FormatImportBody, host: RuntimeDep) -> dict[str, object]:
        """Translate upstream format documents, storing what can be stored.

        The same translation ``translateCustomFormats`` answers with, followed
        by the write, so the preview and the store cannot disagree about what a
        document means. Offered for a script or a CLI, which has nobody to show
        a preview to; a client with a person in front of it should translate
        first and write through the per-format routes.

        Answered with a report rather than a status code for the batch. One
        unexpressible condition in a forty-format guide must not refuse the
        other thirty-nine (ADR-0022 Decision 1), so a caller is told what was
        stored, what was refused, and every condition that did not survive.
        """

        try:
            report = import_documents(
                host.formats,
                body.surface,
                body.documents,
                replace=body.replace,
                media_kinds=_known_kinds(host, body.media_kinds) or DEFAULT_VIDEO_KINDS,
            )
        except ValueError as error:
            raise problem(error) from None
        return _format_import_payload(report)

    @router.post(
        "/api/v1/custom-formats/export",
        operation_id="exportCustomFormats",
        response_model=CustomFormatExportResponse,
        dependencies=[LibraryRead],
    )
    def export_custom_formats(body: FormatExportBody, host: RuntimeDep) -> dict[str, object]:
        """Write stored formats back out as upstream documents.

        A condition this surface has no id for is left out and named, never
        written as a condition with no value: upstream reads that as "matches
        everything", which is the opposite of what the stored condition says.
        """

        try:
            report = export_formats(host.formats, body.surface, body.keys)
        except (LookupError, ValueError) as error:
            raise problem(error) from None
        return _format_export_payload(report)

    @router.get(
        "/api/v1/custom-formats/{key}",
        operation_id="getCustomFormat",
        response_model=CustomFormatResponse,
        dependencies=[LibraryRead],
    )
    def get_format(key: str, host: RuntimeDep) -> dict[str, object]:
        try:
            return custom_format_payload(host.formats.get(key))
        except LookupError as error:
            raise problem(error) from None

    @router.put(
        "/api/v1/custom-formats/{key}",
        operation_id="updateCustomFormat",
        response_model=CustomFormatResponse,
        dependencies=[SettingsManage],
    )
    def update_format(key: str, body: FormatBody, host: RuntimeDep) -> dict[str, object]:
        if body.key not in (None, key):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "format key is immutable")
        try:
            held = host.formats.get(key)
            return custom_format_payload(
                host.formats.replace(_format(body, key, held.media_kinds), distinct_name=True)
            )
        except (LookupError, ValueError) as error:
            raise problem(error) from None

    @router.delete(
        "/api/v1/custom-formats/{key}",
        operation_id="removeCustomFormat",
        response_model=RemovedResponse,
        dependencies=[SettingsManage],
    )
    def remove_format(key: str, host: RuntimeDep) -> dict[str, object]:
        try:
            host.formats.remove(key)
        except LookupError as error:
            raise problem(error) from None
        return {"key": key, "removed": True}

    @router.put(
        "/api/v1/quality-profile-assignments",
        operation_id="assignQualityProfile",
        response_model=QualityAssignmentResponse,
        dependencies=[LibraryManage],
    )
    def assign_profile(body: ProfileAssignmentBody, host: RuntimeDep) -> dict[str, object]:
        """Assign one target's quality profile, or clear it back to the default.

        The answer states both halves: ``assigned`` is what this target was
        told to use and ``effective`` is what it will actually select releases
        with, so a caller that just cleared an assignment can see the default
        it inherited rather than having to ask again.
        """

        target = parse_target(body.target)
        try:
            if body.profile is None:
                host.profiles.unassign(target)
            else:
                host.profiles.assign(target, body.profile)
        except (LookupError, TypeError, ValueError) as error:
            raise problem(error) from None
        return _assignment_payload(host, target)

    @router.get(
        "/api/v1/quality-profile-assignments/{owner}/{key}",
        operation_id="getQualityProfileAssignment",
        response_model=QualityAssignmentResponse,
        dependencies=[LibraryRead],
    )
    def get_assignment(owner: str, key: str, host: RuntimeDep) -> dict[str, object]:
        return _assignment_payload(host, LibraryTarget(owner, key))

    return router

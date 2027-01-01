/**
 * The native read surface as the pages see it.
 *
 * The host answers every native endpoint the client calls with a declared
 * Pydantic model (`src/solarr/api_models.py`), so the generated SDK types name
 * each field and its nullability. What is left for this module is the one
 * translation the wire does not do: snake_case to camelCase, and the host's
 * nested documents flattened to the shape a page renders.
 *
 * Nothing here probes `unknown`, guesses a type or substitutes a default. A
 * field the host stops sending now fails the generated types at build time, or
 * the host's own response validation at run time — at the boundary that
 * changed, rather than as a silently blank cell three components deep.
 */

import type {
  AddedTargetResponse,
  BlockOutcomeResponse,
  BlockReleasesResponse,
  BlocklistEntryResponse,
  BulkEditResponse,
  CalendarRowResponse,
  CalendarWindowResponse,
  CustomFormatResponse,
  DiscoverRequestableResponse,
  DiscoveryFeed,
  ExternalLinkResponse,
  FormatTestResponse,
  HistoryRowResponse,
  InstanceTestResponse,
  ItemFileResponse,
  ItemGroupResponse,
  ItemRowResponse,
  LibraryResolveBatchMatchResponse,
  LibraryResolveBatchResponse,
  LibraryResolveResponse,
  LibraryRowResponse,
  ListedRequestResponse,
  MediaKindResponse,
  MetadataAlternateTitleResponse,
  MetadataIdentifierResponse,
  MetadataRatingResponse,
  OwnRequestResponse,
  RemainingRequestsResponse,
  RequestCandidateResponse,
  RequestDateResponse,
  RequestDefaultsResponse,
  RequestHoldingResponse,
  RequestableCastMemberResponse,
  RequestableCollectionResponse,
  RequestableCrewMemberResponse,
  RequestablePartItemResponse,
  RequestablePartResponse,
  RequestablePersonCreditResponse,
  RequestablePersonResponse,
  RequestableTitleExploreResponse,
  RequestableTitleResponse,
  TargetMetadataResponse,
  WantedRowResponse,
  WantedTitleResponse,
  MetadataCandidateResponse,
  PluginInstanceResponse,
  PluginManifestResponse,
  QualityDefinitionResponse,
  QualitySizeResponse,
  QualityProfileResponse,
  QueueRowResponse,
  RejectedReleaseResponse,
  ReleaseCandidateResponse,
  RemovedAcquisitionResponse,
  RootFolderResponse,
  SearchAnswerResponse,
  SearchOperationResponse,
  SpecificationResponse,
  TargetRowResponse,
  TagResponse,
} from './generated/types.gen'

export type PageEnvelope<TRow> = {
  items: readonly TRow[]
  page: number
  pageSize: number
  pages: number
  total: number
}

export type CleanupScanState = 'queued' | 'running' | 'completed' | 'failed' | 'interrupted'

export type CleanupScan = {
  id: string
  instanceKey: string
  ageDays: number
  state: CleanupScanState
  jobId: number
  created: string
  completed: string | null
  expiresAt: string | null
  userCount: number
  message: string
  rowCount: number
}

export type CleanupCandidate = {
  target: { owner: string; key: string }
  title: string
  preset: 'movies' | 'series' | 'anime' | 'audiobooks'
  status: string
  reason: string
  matchReason: string
  externalId: string | null
  addedAt: string | null
  ageDays: number | null
  sizeBytes: number
  fileCount: number
  excluded: boolean
}

export type CleanupCandidates = {
  scan: CleanupScan
  items: readonly CleanupCandidate[]
  total: number
  offset: number
  limit: number
}

type CleanupScanWire = {
  id: string
  instance_key: string
  age_days: number
  state: CleanupScanState
  job_id: number
  created: string
  completed: string | null
  expires_at: string | null
  user_count: number
  message: string
  row_count: number
}

type CleanupCandidateWire = {
  target: { owner: string; key: string }
  title: string
  preset: 'movies' | 'series' | 'anime' | 'audiobooks'
  status: string
  reason: string
  match_reason: string
  external_id: string | null
  added_at: string | null
  age_days: number | null
  size_bytes: number
  file_count: number
  excluded: boolean
}

export function toCleanupScan(row: CleanupScanWire): CleanupScan {
  return {
    ageDays: row.age_days,
    completed: row.completed,
    created: row.created,
    expiresAt: row.expires_at,
    id: row.id,
    instanceKey: row.instance_key,
    jobId: row.job_id,
    message: row.message,
    rowCount: row.row_count,
    state: row.state,
    userCount: row.user_count,
  }
}

export function toCleanupCandidate(row: CleanupCandidateWire): CleanupCandidate {
  return {
    addedAt: row.added_at,
    ageDays: row.age_days,
    excluded: row.excluded,
    externalId: row.external_id,
    fileCount: row.file_count,
    matchReason: row.match_reason,
    preset: row.preset,
    reason: row.reason,
    sizeBytes: row.size_bytes,
    status: row.status,
    target: row.target,
    title: row.title,
  }
}

export function toCleanupCandidates(page: {
  scan: CleanupScanWire
  items: CleanupCandidateWire[]
  total: number
  offset: number
  limit: number
}): CleanupCandidates {
  return {
    items: page.items.map(toCleanupCandidate),
    limit: page.limit,
    offset: page.offset,
    scan: toCleanupScan(page.scan),
    total: page.total,
  }
}

/** The media type's own presentation word, never a list the client hard-codes. */
export type MediaKind = string

/** How cover art for a media kind is framed. */
export type CoverAspect = 'poster' | 'square'

/** Default Library layout fields declared by a media kind. */
export type DefaultLibraryViews = {
  tableColumns: readonly string[]
  listFacts: readonly string[]
  posterFacts: readonly string[]
}

export type LibraryRow = {
  target: string
  owner: string
  key: string
  kind: MediaKind
  title: string
  year: number | null
  monitored: boolean
  itemCount: number
  fileCount: number
  missingCount: number
  tagIds: readonly number[]
  /**
   * Whether this host can serve cover art for the row. A flag rather than a
   * URL: the browser loads artwork from Solarr's own poster route and is never
   * handed a metadata provider's CDN address (ADR-0038).
   */
  poster: boolean
  /** Bytes of every recorded file. */
  sizeOnDisk: number
  /** The name of the quality profile the title selects releases with. */
  qualityProfile: string
  /** The provider's status word, or null where no provider said. */
  status: string | null
  /** A series' network or a movie's studio. */
  network: string | null
  /** A series' next monitored airing or a movie's release ahead, as `YYYY-MM-DD`. */
  release: string | null
  /** A series' previous monitored airing or a movie's passed release. */
  lastAired: string | null
  rating: number | null
  path: string | null
  /** When the title was added (ISO instant), or null where never stated. */
  added: string | null
  author: string | null
  narrator: string | null
  runtimeMinutes: number | null
}

export type WantedRow = {
  target: string
  owner: string
  key: string
  kind: MediaKind
  title: string
  /** The item's own opaque key, which is what a write addresses. */
  item: string
  /** The module's word for the item: an episode code, or an edition's name. */
  label: string
  /** What it is called beside its label, when the host knows. */
  name: string | null
  profile: string
  /** The host's own reason, shown rather than re-derived in the browser. */
  reason: string
  present: ItemFileRow | null
  dated: string | null
  /** The section it sits in: a run is searched one section at a time. */
  group: ItemGroupRow | null
}

/** One title and how much it still wants. */
export type WantedTitle = {
  target: string
  owner: string
  key: string
  kind: MediaKind
  title: string
  profileName: string
  /** Items with no file at all. */
  missing: number
  /** Items whose file a better one should replace. */
  cutoffUnmet: number
  /** The item itself, where the title wants just one. */
  only: WantedRow | null
}

/** One host-owned automatic search, durable across browser navigation. */
export type SearchOperation = {
  id: string
  target: string
  owner: string
  key: string
  /** The module's names while the title is in the library; null after. */
  title: string | null
  items: readonly string[]
  /** The items as a row names them; empty when the title says it. */
  itemSummary: string
  category: string
  state: string
  phase: SearchOperationResponse['phase']
  created: string
  started: string | null
  ended: string | null
  deadline: string
  cancelRequested: boolean
  message: string
  outcome: SearchOperationResponse['outcome']
  acquisition: string | null
  reused: boolean
  lateAcquisition: string | null
}

export function toSearchOperation(operation: SearchOperationResponse): SearchOperation {
  return {
    acquisition: operation.acquisition,
    cancelRequested: operation.cancel_requested,
    category: operation.category,
    created: operation.created,
    deadline: operation.deadline,
    ended: operation.ended,
    id: operation.id,
    itemSummary: operation.item_summary,
    items: operation.items,
    key: operation.key,
    lateAcquisition: operation.late_acquisition,
    message: operation.message,
    outcome: operation.outcome,
    owner: operation.owner,
    phase: operation.phase,
    reused: operation.reused,
    started: operation.started,
    state: operation.state,
    target: operation.target,
    title: operation.title,
  }
}

export function searchOperationActive(operation: SearchOperation): boolean {
  return operation.state === 'queued' || operation.state === 'running'
}

export type ItemFileRow = {
  path: string
  quality: string
  /** Null where the host recorded a file whose size it was never told. */
  size: number | null
  releaseTitle: string
  /** Every file of the item; two items can name the same one. */
  parts: readonly {
    path: string
    size: number | null
    /** A supplemental file is a companion of the item, not its content. */
    role: 'primary' | 'supplemental'
    /** Not at its path when the host last looked. */
    missing: boolean
  }[]
  /** Some of the item's primary files are missing. */
  incomplete: boolean
}

/**
 * The section one item sits in, as its media type divides the target.
 *
 * `kind` and `number` are the machine-readable half and `label` is the host's
 * own words for the same fact. The client renders a division it knows in the
 * reader's language and falls back to `label` for one it has never seen, the
 * same contract `MediaKind` has: a media type can introduce a division nobody
 * has translated yet without its items vanishing from the page.
 */
export type ItemGroupRow = {
  key: string
  kind: string
  number: number | null
  label: string
  order: number
}

export type ItemRow = {
  key: string
  label: string
  /** What it is called beside its label, when the host knows. */
  name: string | null
  dated: string | null
  /** Null where this item's media type divides its targets into nothing. */
  group: ItemGroupRow | null
  monitored: boolean | null
  wantedReason: string | null
  file: ItemFileRow | null
  /** Not out yet by the host's date, so without a file it is not missing. */
  unreleased: boolean
  acquisitionState: string | null
}

/** One external id, namespaced by the catalogue that issued it. */
export type MetadataIdentifier = {
  namespace: string
  value: string
}

/** A title this work is also known by, and who says so. */
export type MetadataAlternateTitle = {
  title: string
  source: string
}

/** One audience's score, on that audience's own scale. */
export type MetadataRating = {
  source: string
  value: number
  votes: number
}

/**
 * What a provider said about a target, as the host stored it.
 *
 * Null on the target where no provider has answered. Null rather than a
 * document of blanks: "the host was never told" and "the host was told
 * nothing" are different facts, and a page renders them differently — the
 * first has nothing to show, the second has a provider's own empty answer.
 *
 * `refreshed` is when the snapshot was fetched, not when it was read. A rating
 * shown without its age is a number whose age only the host knows.
 */
export type TargetMetadata = {
  overview: string
  genres: readonly string[]
  status: string
  network: string
  studio: string
  certification: string
  runtimeMinutes: number | null
  ratings: readonly MetadataRating[]
  originalTitle: string
  originalLanguage: string
  alternateTitles: readonly MetadataAlternateTitle[]
  identifiers: readonly MetadataIdentifier[]
  /** The provider instance that answered, not the plugin kind. */
  provider: string
  refreshed: string
}

export type TargetDetail = {
  target: string
  owner: string
  key: string
  kind: MediaKind
  title: string
  year: number | null
  monitored: boolean
  path: string | null
  added: string | null
  assignedProfile: string | null
  effectiveProfile: string
  itemCount: number
  fileCount: number
  missingCount: number
  tagIds: readonly number[]
  /** Whether this host can serve cover art for the target (ADR-0038). */
  poster: boolean
  /** Null where no provider has answered for this target. */
  metadata: TargetMetadata | null
  /** The next date it airs or releases, today or later (`release` in the Library). */
  release: string | null
  /** The latest date it did, before today. */
  aired: string | null
  /** Null where the media type holds nothing back from automatic grabs. */
  availability: TargetAvailability | null
  /** Null where the media type has no choice of numbering. */
  numbering: TargetNumbering | null
  /** What the `future` monitoring preset would monitor; null where there is none. */
  futureItems: readonly string[] | null
  items: readonly ItemRow[]
}

/** When automatic acquisition may grab a target's items (ADR-0060). */
export type TargetAvailability = {
  /** One of `stages`, in the host's vocabulary. */
  minimum: string
  /** Today's verdict; a search a person starts is never held back by it. */
  available: boolean
  stages: readonly string[]
  /** False when the provider dates no release at all: it waits on no known date. */
  dated: boolean
}

/** How a target's items are numbered in release and file names (ADR-0098). */
export type TargetNumbering = {
  /** One of `choices`, in the host's vocabulary. */
  current: string
  choices: readonly string[]
  /** What its metadata speaks for, where that is another choice. */
  suggested: string | null
}

export type CalendarRow = {
  date: string
  target: string
  owner: string
  key: string
  kind: MediaKind
  title: string
  label: string
  /** What it is called beside its label, when the host knows. */
  name: string | null
  item: string | null
  monitored: boolean
  hasFile: boolean
  /** Where it stands against the host's date. */
  state: 'notMonitored' | 'present' | 'upcoming' | 'awaiting' | 'missing'
}

export type CalendarWindow = {
  start: string
  end: string
  entries: readonly CalendarRow[]
}

/**
 * Which gate refused a release: the host's stable code to group refusals by
 * and choose a next step from, never derived from the reason's words.
 */
export type RejectionCategory = RejectedReleaseResponse['category']

/** One release the search refused, and the host's own reason for refusing it. */
export type RejectedReleaseRow = {
  title: string
  indexer: string
  reason: string
  category: RejectionCategory
}

export type QueueRow = {
  id: string
  target: string
  owner: string
  key: string
  items: readonly string[]
  /** The items as a row names them; empty when the title says it. */
  itemSummary: string
  state: string
  quality: string | null
  /** The host's own words. Empty where it had nothing to add, never null. */
  message: string
  releaseTitle: string | null
  releaseSize: number | null
  indexer: string | null
  downloadClient: string | null
  /** Library display title joined by the host where available. */
  title: string | null
  /** What a finished download's last import could not read or place; it is retried. */
  importFailures: readonly { file: string; reason: string; unseen: boolean }[]
  /**
   * Why nothing was grabbed, release by release. This is the whole diagnosis
   * of a failed acquisition, so it is carried rather than summarised: "nothing
   * matched" and "four releases matched and every one was refused" are the two
   * answers a person acts on differently.
   */
  rejections: readonly RejectedReleaseRow[]
}

/** A finished download the host could not read or place yet; it keeps trying. */
export function importWaits(row: Pick<QueueRow, 'importFailures' | 'state'>): boolean {
  return row.state === 'grabbed' && row.importFailures.length > 0
}

/**
 * One judged release, as the manual search lists it.
 *
 * `accepted` is the profile's verdict and `grabbable` is the claim's: a release
 * the profile refused is still a person's to choose, while one that never
 * claimed this target is not, because importing it would file the wrong file.
 */
export type ReleaseCandidateRow = {
  /** What a grab names it by. The host issues a new one at each search. */
  id: string
  /** Which release this is from one search to the next, for the row it is drawn in. */
  identity: string
  title: string
  infoUrl: string | null
  size: number | null
  seeders: number | null
  protocol: string
  /** The indexer's configured name; its key once it is removed. */
  indexerName: string
  accepted: boolean
  grabbable: boolean
  reason: string
  quality: string | null
  formatScore: number
  matchedFormats: readonly string[]
  /** The audio languages its name states; empty when it states none. */
  languages: readonly string[]
  /** When the indexer says it was posted, as an ISO time. */
  published: string | null
  /** Which gate refused it; null when accepted. */
  category: string | null
  /** The blocklist entry that refused this release, when one did. */
  blocklistId: string | null
  /** The queue entry already downloading this very release, when one is. */
  acquisition: string | null
}

/**
 * One release a person refused for one title (ADR-0046).
 *
 * `title` and `itemSummary` are the owning module's names, null and empty once
 * the title is gone. The release identity is exactly what the host matches on.
 */
export type BlocklistRow = {
  id: string
  target: string
  owner: string
  key: string
  title: string | null
  items: readonly string[]
  /** The items as a row names them; empty when the title says it. */
  itemSummary: string
  releaseTitle: string
  protocol: string
  /** The indexer's configured name; its key once it is removed. */
  indexerName: string | null
  size: number | null
  quality: string | null
  reason: string
  created: string
  acquisition: string | null
}

/** What blocking one acquisition did, step by step. */
export type BlockOutcome = {
  acquisition: string
  /** The release as the page named it when blocking was asked for. */
  label: string
  entry: BlocklistRow | null
  created: boolean
  /** Set when nothing was blocked and nothing else was tried. */
  error: string | null
  removed: boolean
  deletedData: boolean
  detached: string
  /** What an import given up on may have left in the title's folder. */
  leftBehind: string
  removalError: string | null
  searchOperation: SearchOperation | null
  searchError: string | null
}

export type BlockResult = {
  blocked: number
  failed: number
  outcomes: readonly BlockOutcome[]
}

/** What clearing one queue entry did, including what it could not do. */
export type RemovedAcquisition = {
  acquisition: QueueRow
  deletedData: boolean
  /** The host's reason the download client was not told, when it was not. */
  detached: string
  /** What an import given up on may have left in the title's folder. */
  leftBehind: string
}

export type HistoryRow = {
  position: number
  acquisition: string
  state: string
  /** The host's own words. Empty where it had nothing to add, never null. */
  message: string
  target: string | null
  owner: string | null
  key: string | null
  title: string
  items: readonly string[]
  /** The items as a row names them; empty when the title says it. */
  itemSummary: string
  quality: string | null
  releaseTitle: string | null
  /**
   * When the host wrote the transition down, or null for a row written before
   * it recorded one. Null rather than a stand-in: an unmeasured time is a fact
   * a page can state, and any substitute would read as a measurement.
   */
  recorded: string | null
  /** The download is no longer in Downloads, so it can be neither opened nor blocked. */
  removed: boolean
}

/**
 * One metadata search hit. It has no target: a candidate is something to
 * choose, and only an add turns it into a library fact. `namespace` and `id`
 * are repeated back to the host verbatim, which is what makes the add idempotent.
 */
export type MetadataCandidate = {
  kind: MediaKind
  namespace: string
  id: string
  title: string
  originalTitle: string
  year: number | null
  overview: string
  /** Whether this host can serve cover art for the candidate (ADR-0038). */
  poster: boolean
  /** Who made a recording, which tells two of one book apart; empty where unsaid. */
  authors: readonly string[]
  narrators: readonly string[]
  abridged: boolean | null
  /** The library title it already is, or null for one to add. */
  held: { owner: string; key: string } | null
}

/** A kind this host cannot search right now, and the host's own reason why. */
export type UnavailableKind = {
  kind: MediaKind
  reason: string
  /** The host has no source for the kind at all, as opposed to one that failed. */
  noSource: boolean
}

export type SearchAnswer = {
  term: string
  candidates: readonly MetadataCandidate[]
  unavailable: readonly UnavailableKind[]
}

/** What an add addressed, and whether this request is what created it. */
export type AddedTarget = {
  target: string
  owner: string
  key: string
  kind: MediaKind
  created: boolean
}

/** A root folder is addressed by its path; `name` is an optional label. */
export type RootFolderRow = {
  path: string
  name: string | null
}

export type QualityProfileRow = {
  key: string
  name: string
  domain: string
  /** Quality definition ids, grouped worst to best. */
  groups: readonly (readonly string[])[]
  language: string | null
  formatScores: Readonly<Record<string, number>>
  minFormatScore: number
  cutoff: string | null
  cutoffFormatScore: number
  upgradeAllowed: boolean
  minUpgradeFormatScore: number
}

/** One quality the host ranks releases by. Read-only: the registry is fixed. */
export type QualityDefinitionRow = {
  id: string
  name: string
  domain: string
  source: string
  /** Every resolution this definition covers, as pixel heights. */
  resolutions: readonly number[]
  modifier: string
}

/**
 * One media kind's size limit for one quality, in MB per minute of runtime.
 *
 * `maximum` null (or 0) is unlimited; a minimum of 0 with no maximum is a
 * disabled limit. `configured` is true while a stored row exists, even one
 * equal to the default; `defaultMinimum`/`defaultMaximum` are the captured
 * upstream default a reset returns to.
 */
export type QualitySizeRow = {
  kind: string
  definition: string
  minimum: number
  maximum: number | null
  /** The size releases are ranked towards; null prefers the largest. */
  preferred: number | null
  configured: boolean
  defaultMinimum: number
  defaultMaximum: number | null
  defaultPreferred: number | null
}

export function toQualitySize(row: QualitySizeResponse): QualitySizeRow {
  return {
    configured: row.configured,
    defaultMaximum: row.default_maximum ?? null,
    defaultMinimum: row.default_minimum,
    defaultPreferred: row.default_preferred ?? null,
    definition: row.definition,
    kind: row.kind,
    maximum: row.maximum ?? null,
    minimum: row.minimum,
    preferred: row.preferred ?? null,
  }
}

/** One test inside a custom format, as the host stores and evaluates it. */
export type SpecificationRow = {
  kind: string
  parameters: Readonly<Record<string, string>>
  negate: boolean
  required: boolean
  label: string
}

/** One media kind the host runs, with its domain and acquisition capability. */
export type MediaKindRow = {
  id: string
  presentationKind: string
  qualityDomain: string
  acquisitionEnabled: boolean
  /** Whether the host has the kind switched on; only an optional one can be off. */
  enabled: boolean
  optional: boolean
  coverAspect: CoverAspect
  defaultLibraryViews: DefaultLibraryViews
}

export type CustomFormatRow = {
  key: string
  name: string
  enabled: boolean
  includeWhenRenaming: boolean
  /** The media kinds whose releases it judges. */
  mediaKinds: readonly string[]
  specifications: readonly SpecificationRow[]
}

/** One test's outcome inside a tested format. */
export type SpecificationVerdictRow = SpecificationRow & { matched: boolean }

export type FormatVerdictRow = {
  key: string
  name: string
  enabled: boolean
  matched: boolean
  /** This format's contribution under the tested profile; null when none was. */
  score: number | null
  specifications: readonly SpecificationVerdictRow[]
}

/** The tested title as the parser read it — the facts a specification tests. */
export type TestedRelease = {
  title: string
  year: number | null
  source: string
  resolution: number
  modifier: string
  languages: readonly string[]
  subtitleLanguages: readonly string[]
  releaseGroup: string | null
  edition: string | null
}

/** The language a name that states none was judged in, and the title it came from. */
export type AssumedLanguage = { language: string; title: string }

export type FormatTestResult = {
  title: string
  profile: string | null
  size: number | null
  release: TestedRelease
  assumedLanguage: AssumedLanguage | null
  /** The profile's total; null when the test named no profile. */
  score: number | null
  formats: readonly FormatVerdictRow[]
}

export type PluginManifestRow = {
  pluginId: string
  /** What a person picks the plugin by; `null` when the plugin names none. */
  displayName: string | null
  kind: string
  contractVersion: number
  implementationVersion: string
  configSchemaVersion: number
  capabilities: readonly string[]
  /** What an instance is configured with, as JSON Schema (ADR-0065); `SchemaForm` draws it. */
  configurationSchema: { readonly [keyword: string]: unknown }
}

export type PluginInstanceRow = {
  notificationEvents?: readonly string[] | null
  tagIds: readonly number[]
  key: string
  name: string
  pluginId: string
  /** What the plugin calls itself; `null` when it names nothing or is not installed. */
  pluginDisplayName: string | null
  configSchemaVersion: number
  /** The host's normalized configuration, with declared secrets masked. */
  configuration: Readonly<Record<string, string>>
  enabled: boolean
  provenance: string | null
  status: string
  message: string
}

/** Whether a candidate configuration reached what it configures. */
export type InstanceTestResult = {
  ok: boolean
  message: string
}

export type BulkEditOutcome = {
  target: string
  /** The selected row's title, captured when the edit was asked for. */
  title: string
  applied: boolean
  /** The host's own reason this target was not edited; null when it was. */
  error: string | null
}

export type BulkEditResult = {
  applied: number
  failed: number
  outcomes: readonly BulkEditOutcome[]
}

export type FileRemovalResult = {
  item: string
  path: string
  recordRemoved: boolean
  status: 'preserved' | 'deleted' | 'already_missing' | 'failed'
  error: string | null
}

export type TagRow = { id: number; label: string }

export function toTag(row: TagResponse): TagRow {
  return { id: row.id, label: row.label }
}

export function toLibraryRow(row: LibraryRowResponse): LibraryRow {
  return {
    author: row.author ?? null,
    fileCount: row.file_count,
    itemCount: row.item_count,
    key: row.key,
    kind: row.kind,
    missingCount: row.missing_count,
    monitored: row.monitored,
    narrator: row.narrator ?? null,
    owner: row.owner,
    poster: row.poster,
    runtimeMinutes: row.runtime_minutes ?? null,
    target: row.target,
    title: row.title,
    tagIds: row.tag_ids ?? [],
    year: row.year,
    added: row.details?.added ?? null,
    network: row.network,
    path: row.details?.path ?? null,
    qualityProfile: row.quality_profile,
    rating: row.rating,
    release: row.release,
    lastAired: row.last_aired,
    sizeOnDisk: row.size_on_disk,
    status: row.status,
  }
}

export function toWantedRow(row: WantedRowResponse): WantedRow {
  return {
    dated: row.dated,
    group: row.group === null ? null : toItemGroup(row.group),
    item: row.item,
    key: row.key,
    kind: row.kind,
    label: row.label,
    name: row.name,
    owner: row.owner,
    present: row.present === null ? null : toItemFile(row.present),
    profile: row.profile,
    reason: row.reason,
    target: row.target,
    title: row.title,
  }
}

export function toWantedTitle(row: WantedTitleResponse): WantedTitle {
  return {
    cutoffUnmet: row.cutoff_unmet,
    key: row.key,
    kind: row.kind,
    missing: row.missing,
    only: row.only === null ? null : toWantedRow(row.only),
    owner: row.owner,
    profileName: row.profile_name,
    target: row.target,
    title: row.title,
  }
}

function toItemFile(file: ItemFileResponse): ItemFileRow {
  return {
    path: file.path,
    quality: file.quality,
    releaseTitle: file.release_title,
    size: file.size,
    incomplete: file.incomplete,
    parts: file.parts.map((part) => ({
      missing: part.missing,
      path: part.path,
      role: part.role,
      size: part.size,
    })),
  }
}

function toItemGroup(group: ItemGroupResponse): ItemGroupRow {
  return {
    key: group.key,
    kind: group.kind,
    label: group.label,
    number: group.number,
    order: group.order,
  }
}

function toItemRow(row: ItemRowResponse): ItemRow {
  return {
    // The page shows an item's acquisition as a state, not as a queue row; the
    // rest of the joined acquisition belongs to the queue's own reads.
    acquisitionState: row.acquisition === null ? null : row.acquisition.state,
    dated: row.dated,
    file: row.file === null ? null : toItemFile(row.file),
    group: row.group === null ? null : toItemGroup(row.group),
    key: row.key,
    label: row.label,
    name: row.name,
    monitored: row.monitored,
    unreleased: row.unreleased,
    wantedReason: row.wanted_reason,
  }
}

function toMetadataRating(rating: MetadataRatingResponse): MetadataRating {
  return { source: rating.source, value: rating.value, votes: rating.votes }
}

function toMetadataAlternateTitle(title: MetadataAlternateTitleResponse): MetadataAlternateTitle {
  return { source: title.source, title: title.title }
}

function toMetadataIdentifier(identifier: MetadataIdentifierResponse): MetadataIdentifier {
  return { namespace: identifier.namespace, value: identifier.value }
}

function toTargetMetadata(metadata: TargetMetadataResponse): TargetMetadata {
  return {
    alternateTitles: metadata.alternate_titles.map(toMetadataAlternateTitle),
    certification: metadata.certification,
    genres: metadata.genres,
    identifiers: metadata.identifiers.map(toMetadataIdentifier),
    network: metadata.network,
    originalLanguage: metadata.original_language,
    originalTitle: metadata.original_title,
    overview: metadata.overview,
    provider: metadata.provider,
    ratings: metadata.ratings.map(toMetadataRating),
    refreshed: metadata.refreshed,
    runtimeMinutes: metadata.runtime_minutes,
    status: metadata.status,
    studio: metadata.studio,
  }
}

export function toTargetDetail(row: TargetRowResponse): TargetDetail {
  // An absent details document and a details document holding nothing are the
  // same answer to a page asking where the target lives: it was never told.
  const details = row.details
  return {
    added: details === null ? null : details.added,
    aired: row.aired,
    assignedProfile: row.assigned_profile,
    availability:
      row.availability == null
        ? null
        : {
            available: row.availability.available,
            dated: row.availability.dated,
            minimum: row.availability.minimum,
            stages: row.availability.stages,
          },
    effectiveProfile: row.effective_profile,
    numbering: row.numbering ?? null,
    fileCount: row.file_count,
    futureItems: row.future_items,
    itemCount: row.item_count,
    items: row.items.map(toItemRow),
    key: row.key,
    kind: row.kind,
    // Null where no provider has answered, never a document of blanks.
    metadata: row.metadata === null ? null : toTargetMetadata(row.metadata),
    missingCount: row.missing_count,
    monitored: row.monitored,
    owner: row.owner,
    path: details === null ? null : details.path,
    poster: row.poster,
    release: row.release,
    target: row.target,
    tagIds: row.tag_ids ?? [],
    title: row.title,
    year: row.year,
  }
}

export function toCalendarRow(row: CalendarRowResponse): CalendarRow {
  return {
    date: row.date,
    hasFile: row.has_file,
    item: row.item,
    key: row.key,
    kind: row.kind,
    label: row.label,
    name: row.name,
    monitored: row.monitored,
    owner: row.owner,
    state: row.state === 'not_monitored' ? 'notMonitored' : row.state,
    target: row.target,
    title: row.title,
  }
}

export function toCalendarWindow(window: CalendarWindowResponse): CalendarWindow {
  return {
    end: window.end,
    entries: window.entries.map(toCalendarRow),
    start: window.start,
  }
}

export function toQueueRow(row: QueueRowResponse): QueueRow {
  const release = row.release
  return {
    downloadClient: row.download_client,
    id: row.id,
    importFailures: row.import_failures,
    indexer: row.indexer,
    items: row.items,
    itemSummary: row.item_summary ?? '',
    // `owner` and `key` are the host's own fields. The joined `target` is
    // carried beside them because it is what every query parameter takes, but
    // it is never taken apart here: a separator is not an identity.
    key: row.key,
    message: row.message,
    owner: row.owner,
    quality: row.quality,
    rejections: row.rejections,
    releaseSize: release === null ? null : release.size,
    releaseTitle: release === null ? null : release.title,
    state: row.state,
    target: row.target,
    title: row.title ?? null,
  }
}

/** Every release of one search, told apart by what an indexer says of it. */
export function toReleaseCandidates(
  rows: readonly ReleaseCandidateResponse[],
): ReleaseCandidateRow[] {
  const seen = new Map<string, number>()
  return rows.map((row) => {
    const said = JSON.stringify([
      row.indexer_name,
      row.title,
      row.size,
      row.published,
      row.info_url,
    ])
    // Listed twice over, the two keep their order.
    const nth = seen.get(said) ?? 0
    seen.set(said, nth + 1)
    return { ...toReleaseCandidate(row), identity: `${said}#${nth}` }
  })
}

function toReleaseCandidate(row: ReleaseCandidateResponse): Omit<ReleaseCandidateRow, 'identity'> {
  return {
    accepted: row.accepted,
    acquisition: row.acquisition ?? null,
    formatScore: row.format_score,
    grabbable: row.grabbable,
    id: row.id,
    indexerName: row.indexer_name,
    infoUrl: row.info_url,
    matchedFormats: row.matched_formats,
    protocol: row.protocol,
    quality: row.quality,
    reason: row.reason,
    seeders: row.seeders,
    size: row.size,
    title: row.title,
    blocklistId: row.blocklist_id ?? null,
    category: row.category,
    languages: row.languages,
    published: row.published,
  }
}

export function toBlocklistRow(row: BlocklistEntryResponse): BlocklistRow {
  return {
    acquisition: row.acquisition,
    created: row.created,
    id: row.id,
    indexerName: row.indexer_name,
    itemSummary: row.item_summary,
    items: row.items,
    key: row.key,
    owner: row.owner,
    protocol: row.protocol,
    quality: row.quality,
    reason: row.reason,
    releaseTitle: row.release_title,
    size: row.size,
    target: row.target,
    title: row.title,
  }
}

function toBlockOutcome(row: BlockOutcomeResponse, label: string): BlockOutcome {
  return {
    acquisition: row.acquisition,
    label,
    created: row.created,
    deletedData: row.deleted_data,
    detached: row.detached,
    leftBehind: row.left_behind,
    entry: row.entry === null ? null : toBlocklistRow(row.entry),
    error: row.error,
    removalError: row.removal_error,
    removed: row.removed,
    searchError: row.search_error,
    searchOperation: row.search_operation === null ? null : toSearchOperation(row.search_operation),
  }
}

/** `labelOf` names each answered acquisition from the subjects the page sent. */
export function toBlockResult(
  row: BlockReleasesResponse,
  labelOf: (acquisition: string) => string,
): BlockResult {
  return {
    blocked: row.blocked,
    failed: row.failed,
    outcomes: row.outcomes.map((outcome) => toBlockOutcome(outcome, labelOf(outcome.acquisition))),
  }
}

export function toRemovedAcquisition(row: RemovedAcquisitionResponse): RemovedAcquisition {
  return {
    acquisition: toQueueRow(row.acquisition),
    deletedData: row.deleted_data,
    detached: row.detached,
    leftBehind: row.left_behind,
  }
}

export function toHistoryRow(row: HistoryRowResponse): HistoryRow {
  return {
    acquisition: row.acquisition,
    itemSummary: row.item_summary,
    items: row.items,
    // Null together with the target only for a download removed before the
    // host kept what it was about: a fact rather than a broken link.
    key: row.key,
    message: row.message,
    owner: row.owner,
    position: row.position,
    quality: row.quality,
    recorded: row.recorded,
    releaseTitle: row.release_title,
    removed: row.removed,
    state: row.state,
    target: row.target,
    title: row.title,
  }
}

export function toMetadataCandidate(row: MetadataCandidateResponse): MetadataCandidate {
  return {
    abridged: row.abridged,
    authors: row.authors,
    narrators: row.narrators,
    held: row.held,
    id: row.id,
    kind: row.kind,
    namespace: row.namespace,
    originalTitle: row.original_title,
    overview: row.overview,
    poster: row.poster,
    title: row.title,
    year: row.year,
  }
}

export function toSearchAnswer(row: SearchAnswerResponse): SearchAnswer {
  return {
    candidates: row.candidates.map(toMetadataCandidate),
    term: row.term,
    unavailable: row.unavailable.map((entry) => ({
      kind: entry.kind,
      noSource: entry.no_source,
      reason: entry.reason,
    })),
  }
}

export function toAddedTarget(row: AddedTargetResponse): AddedTarget {
  return {
    created: row.created,
    key: row.key,
    kind: row.kind,
    owner: row.owner,
    target: row.target,
  }
}

export function toRootFolder(row: RootFolderResponse): RootFolderRow {
  return { name: row.name, path: row.path }
}

export function toQualityProfile(row: QualityProfileResponse): QualityProfileRow {
  // A profile with no name is still choosable by the key the host stores it
  // under, which is what the add request carries.
  return {
    cutoff: row.cutoff,
    cutoffFormatScore: row.cutoff_format_score,
    domain: row.domain,
    formatScores: { ...row.format_scores },
    groups: row.groups.map((group) => [...group]),
    key: row.key,
    language: row.language,
    minFormatScore: row.min_format_score,
    minUpgradeFormatScore: row.min_upgrade_format_score,
    name: row.name.length > 0 ? row.name : row.key,
    upgradeAllowed: row.upgrade_allowed,
  }
}

export function toQualityDefinition(row: QualityDefinitionResponse): QualityDefinitionRow {
  return {
    domain: row.domain,
    id: row.id,
    modifier: row.modifier,
    name: row.name,
    resolutions: [...row.resolutions],
    source: row.source,
  }
}

function toSpecification(row: SpecificationResponse): SpecificationRow {
  return {
    kind: row.kind,
    label: row.label,
    negate: row.negate,
    parameters: { ...row.parameters },
    required: row.required,
  }
}

export function toMediaKind(row: MediaKindResponse): MediaKindRow {
  return {
    acquisitionEnabled: row.acquisition_enabled,
    coverAspect: row.cover_aspect,
    defaultLibraryViews: {
      listFacts: row.default_library_views.list_facts,
      posterFacts: row.default_library_views.poster_facts,
      tableColumns: row.default_library_views.table_columns,
    },
    enabled: row.enabled,
    id: row.id,
    optional: row.optional,
    presentationKind: row.presentation_kind,
    qualityDomain: row.quality_domain,
  }
}

export function toCustomFormat(row: CustomFormatResponse): CustomFormatRow {
  return {
    enabled: row.enabled,
    includeWhenRenaming: row.include_when_renaming,
    key: row.key,
    mediaKinds: row.media_kinds,
    name: row.name.length > 0 ? row.name : row.key,
    specifications: row.specifications.map(toSpecification),
  }
}

export function toFormatTest(row: FormatTestResponse): FormatTestResult {
  return {
    assumedLanguage:
      row.assumed_language === null
        ? null
        : { language: row.assumed_language.language, title: row.assumed_language.title },
    formats: row.formats.map((verdict) => ({
      enabled: verdict.enabled,
      key: verdict.key,
      matched: verdict.matched,
      name: verdict.name,
      score: verdict.score,
      specifications: verdict.specifications.map((entry) => ({
        ...toSpecification(entry),
        matched: entry.matched,
      })),
    })),
    profile: row.profile,
    release: {
      edition: row.release.edition,
      languages: [...row.release.languages],
      modifier: row.release.modifier,
      releaseGroup: row.release.release_group,
      resolution: row.release.resolution,
      source: row.release.source,
      subtitleLanguages: [...row.release.subtitle_languages],
      title: row.release.title,
      year: row.release.year,
    },
    score: row.score,
    size: row.size,
    title: row.title,
  }
}

export function toPluginManifest(row: PluginManifestResponse): PluginManifestRow {
  return {
    capabilities: [...row.capabilities],
    configSchemaVersion: row.config_schema_version,
    configurationSchema: row.configuration_schema,
    contractVersion: row.contract_version,
    displayName: row.display_name ?? null,
    implementationVersion: row.implementation_version,
    kind: row.kind,
    pluginId: row.plugin_id,
  }
}

export function toPluginInstance(row: PluginInstanceResponse): PluginInstanceRow {
  return {
    notificationEvents: row.notification_events ?? null,
    configSchemaVersion: row.config_schema_version,
    configuration: { ...row.configuration },
    enabled: row.enabled,
    key: row.key,
    message: row.message,
    name: row.name.length > 0 ? row.name : row.key,
    pluginDisplayName: row.plugin_display_name ?? null,
    pluginId: row.plugin_id,
    provenance: row.provenance,
    status: row.status,
    tagIds: row.tag_ids ?? [],
  }
}

export function toInstanceTest(row: InstanceTestResponse): InstanceTestResult {
  return { message: row.message, ok: row.ok }
}

/**
 * `titleOf` names each answered target from the selection the page sent; the
 * host answers only for targets it was asked about.
 */
export function toBulkEditResult(
  row: BulkEditResponse,
  titleOf: (target: string) => string,
): BulkEditResult {
  return {
    applied: row.applied,
    failed: row.failed,
    outcomes: row.outcomes.map((outcome) => ({
      applied: outcome.applied,
      error: outcome.error,
      target: outcome.target,
      title: titleOf(outcome.target),
    })),
  }
}

/**
 * The wire shape of the host's one paging envelope, stated structurally so a
 * single mapper serves every paged read: the host declares one generic model,
 * and the generated types render it once per row type.
 */
type PagedResponse<TRow> = {
  items: TRow[]
  page: number
  page_size: number
  pages: number
  total: number
}

/**
 * The one paging envelope the host answers every paged read with. The totals
 * are the host's, so a page control never has to guess how much it is paging
 * through — which is what keeps rendering bounded on a large library.
 */
export function toPage<TRow, TOut>(
  page: PagedResponse<TRow>,
  row: (value: TRow) => TOut,
): PageEnvelope<TOut> {
  return {
    items: page.items.map(row),
    page: page.page,
    pageSize: page.page_size,
    pages: page.pages,
    total: page.total,
  }
}

export type RequestStatus = OwnRequestResponse['status']

/** How much of a requestable title or season is already in the library. */
export type RequestHolding = {
  status: RequestHoldingResponse['status']
  soFar: boolean
  files: number
  items: number
}

/** One title or season requested by the signed-in Requester. */
export type OwnRequest = {
  id: number
  kind: MediaKind
  namespace: string
  value: string
  title: string
  year: number | null
  part: string | null
  partLabel: string | null
  requestedAt: string
  status: RequestStatus
  soFar: boolean
  files: number
  items: number
  expected: string | null
  /** Transfer progress (0..1) while downloading, when observed; null otherwise. */
  progress: number | null
  /** Blank once the title was removed. */
  overview: string
  hasPoster: boolean
  coverAspect: CoverAspect
}

/** One search result on the Requester's Requests page. */
export type RequestCandidate = {
  kind: MediaKind
  namespace: string
  value: string
  title: string
  year: number | null
  originalTitle: string
  overview: string
  authors: readonly string[]
  narrators: readonly string[]
  abridged: boolean | null
  rating: number | null
  hasPoster: boolean
  hasBackdrop: boolean
  coverAspect: CoverAspect
  holding: RequestHolding | null
  /** Where the reader's active requests for the title stand, if it has any. */
  requestStatus: RequestStatus | null
}

export type { DiscoveryFeed }

/** One page of a discovery feed, with the media types it could not answer for. */
export type DiscoverResult = {
  items: readonly RequestCandidate[]
  hasMore: boolean
  unsupportedKinds: readonly string[]
  unavailableKinds: readonly string[]
}

/** One item of a requestable part (e.g. an episode of a season). */
export type RequestablePartItem = {
  code: string
  hasImage: boolean
  number: number
  title: string
  airDate: string | null
  runtimeMinutes: number | null
  overview: string
}

/** One requestable part (e.g. a TV season) on a Requester's title page. */
export type RequestablePart = {
  key: string
  kind: string
  number: number | null
  label: string
  holding: RequestHolding | null
}

/** A title as a Requester sees it, built from metadata, availability and own requests. */
export type RequestableTitle = {
  kind: MediaKind
  namespace: string
  value: string
  title: string
  year: number | null
  overview: string
  genres: readonly string[]
  runtimeMinutes: number | null
  rating: number | null
  authors: readonly string[]
  narrators: readonly string[]
  hasPoster: boolean
  hasBackdrop: boolean
  coverAspect: CoverAspect
  /** False for a title that can be looked at but not yet asked for. */
  requestable: boolean
  /** A YouTube video key. */
  trailerId: string | null
  certification: string | null
  status: string | null
  network: string | null
  studio: string | null
  publisher: string | null
  abridged: boolean | null
  ratingVotes: number | null
  collectionTitle: string | null
  /** Its place in the collection, in the source's words. */
  collectionPosition: string | null
  theatricalRelease: string | null
  digitalRelease: string | null
  physicalRelease: string | null
  parts: readonly RequestablePart[] | null
  requests: readonly OwnRequest[]
  holding: RequestHolding | null
}

/** How many requests remain this week for one allowed media type. */
export type RemainingRequests = {
  kind: MediaKind
  setUp: boolean
  canRequest: boolean
  weeklyLimit: number | null
  left: number | null
  coverAspect: CoverAspect
}

/** One dated entry on the Requester's calendar. */
export type RequestDate = {
  kind: MediaKind
  namespace: string
  value: string
  title: string
  year: number | null
  part: string | null
  partLabel: string | null
  date: string
  label: string | null
  available: boolean
}

/** One request as an administrator sees it, with requester and library target. */
export type ListedRequest = OwnRequest & {
  username: string
  owner: string | null
  key: string | null
}

/** Host-wide root folder and quality profile defaults for one requestable media type. */
export type RequestDefaultsRow = {
  kind: MediaKind
  rootFolderKey: string | null
  profileKey: string | null
  setUp: boolean
  /** What a new Requester starts with for this media type. */
  newRequester: { allowed: boolean; weeklyLimit: number | null }
  /** Pairs of their own for some sorts of title; null takes the media type's. */
  variants: readonly {
    variant: string
    rootFolderKey: string | null
    profileKey: string | null
  }[]
}

export function toRequestHolding(holding: RequestHoldingResponse | null): RequestHolding | null {
  if (holding === null) return null
  return {
    files: holding.files,
    items: holding.items,
    soFar: holding.so_far,
    status: holding.status,
  }
}

export function toOwnRequest(row: OwnRequestResponse): OwnRequest {
  return {
    coverAspect: row.cover_aspect ?? 'poster',
    expected: row.expected,
    files: row.files,
    hasPoster: row.has_poster,
    id: row.id,
    items: row.items,
    kind: row.kind,
    namespace: row.namespace,
    overview: row.overview,
    part: row.part,
    partLabel: row.part_label,
    progress: row.progress ?? null,
    requestedAt: row.requested_at,
    soFar: row.so_far,
    status: row.status,
    title: row.title,
    value: row.value,
    year: row.year,
  }
}

export function toRequestCandidate(row: RequestCandidateResponse): RequestCandidate {
  return {
    abridged: row.abridged,
    authors: row.authors,
    coverAspect: row.cover_aspect ?? 'poster',
    hasBackdrop: row.has_backdrop,
    hasPoster: row.has_poster,
    holding: toRequestHolding(row.holding),
    kind: row.kind,
    namespace: row.namespace,
    narrators: row.narrators,
    originalTitle: row.original_title,
    overview: row.overview,
    rating: row.rating,
    requestStatus: row.request_status,
    title: row.title,
    value: row.value,
    year: row.year,
  }
}

export function toDiscoverResult(body: DiscoverRequestableResponse): DiscoverResult {
  return {
    hasMore: body.has_more,
    items: body.items.map(toRequestCandidate),
    unavailableKinds: body.unavailable_kinds,
    unsupportedKinds: body.unsupported_kinds,
  }
}

export function toRequestablePartItem(row: RequestablePartItemResponse): RequestablePartItem {
  return {
    airDate: row.air_date,
    code: row.code,
    hasImage: row.has_image,
    number: row.number,
    overview: row.overview,
    runtimeMinutes: row.runtime_minutes,
    title: row.title,
  }
}

export function toRequestablePart(row: RequestablePartResponse): RequestablePart {
  return {
    holding: toRequestHolding(row.holding),
    key: row.key,
    kind: row.kind,
    label: row.label,
    number: row.number,
  }
}

export function toRequestableTitle(row: RequestableTitleResponse): RequestableTitle {
  return {
    abridged: row.abridged,
    authors: row.authors,
    certification: row.certification,
    collectionPosition: row.collection_position,
    collectionTitle: row.collection_title,
    coverAspect: row.cover_aspect ?? 'poster',
    digitalRelease: row.digital_release,
    genres: row.genres,
    hasBackdrop: row.has_backdrop,
    hasPoster: row.has_poster,
    holding: toRequestHolding(row.holding),
    kind: row.kind,
    namespace: row.namespace,
    narrators: row.narrators,
    network: row.network,
    overview: row.overview,
    parts: row.parts === null ? null : row.parts.map(toRequestablePart),
    physicalRelease: row.physical_release,
    publisher: row.publisher,
    rating: row.rating,
    ratingVotes: row.rating_votes,
    requestable: row.requestable,
    requests: row.requests.map(toOwnRequest),
    runtimeMinutes: row.runtime_minutes,
    status: row.status,
    studio: row.studio,
    theatricalRelease: row.theatrical_release,
    title: row.title,
    trailerId: row.trailer_id,
    value: row.value,
    year: row.year,
  }
}

export type ExternalLink = {
  kind: string
  url: string
}

export type RequestableCastMember = {
  namespace: string | null
  value: string | null
  name: string
  character: string
  episodeCount: number | null
  hasImage: boolean
}

export type RequestableCrewMember = {
  namespace: string | null
  value: string | null
  name: string
  role: string
  hasImage: boolean
}

export type RequestableCollection = {
  title: string
  overview: string
  items: readonly RequestCandidate[]
}

export type RequestableTitleExplore = {
  cast: readonly RequestableCastMember[]
  crew: readonly RequestableCrewMember[]
  collection: RequestableCollection | null
  recommendations: readonly RequestCandidate[]
  similar: readonly RequestCandidate[]
  tagline: string
  budget: number | null
  revenue: number | null
  originalTitle: string
  originalLanguage: string
  originalCountry: string
  externalLinks: readonly ExternalLink[]
}

export type RequestablePersonCredit = {
  title: RequestCandidate
  department: 'cast' | 'crew'
  role: string
  popularity: number | null
}

export type RequestablePerson = {
  namespace: string
  value: string
  name: string
  biography: string
  knownFor: string
  birthday: string | null
  deathday: string | null
  placeOfBirth: string
  hasImage: boolean
  externalLinks: readonly ExternalLink[]
  credits: readonly RequestablePersonCredit[]
}

export function toExternalLink(row: ExternalLinkResponse): ExternalLink {
  return { kind: row.kind, url: row.url }
}

export function toRequestableCastMember(row: RequestableCastMemberResponse): RequestableCastMember {
  return {
    character: row.character,
    episodeCount: row.episode_count,
    hasImage: row.has_image,
    name: row.name,
    namespace: row.namespace,
    value: row.value,
  }
}

export function toRequestableCrewMember(row: RequestableCrewMemberResponse): RequestableCrewMember {
  return {
    hasImage: row.has_image,
    name: row.name,
    namespace: row.namespace,
    role: row.role,
    value: row.value,
  }
}

export function toRequestableCollection(row: RequestableCollectionResponse): RequestableCollection {
  return {
    items: row.items.map(toRequestCandidate),
    overview: row.overview,
    title: row.title,
  }
}

export function toRequestableTitleExplore(
  row: RequestableTitleExploreResponse,
): RequestableTitleExplore {
  return {
    budget: row.budget,
    cast: row.cast.map(toRequestableCastMember),
    collection: row.collection === null ? null : toRequestableCollection(row.collection),
    crew: row.crew.map(toRequestableCrewMember),
    externalLinks: row.external_links.map(toExternalLink),
    originalCountry: row.original_country,
    originalLanguage: row.original_language,
    originalTitle: row.original_title,
    recommendations: row.recommendations.map(toRequestCandidate),
    revenue: row.revenue,
    similar: row.similar.map(toRequestCandidate),
    tagline: row.tagline,
  }
}

export function toRequestablePersonCredit(
  row: RequestablePersonCreditResponse,
): RequestablePersonCredit {
  return {
    department: row.department,
    popularity: row.popularity,
    role: row.role,
    title: toRequestCandidate(row.title),
  }
}

export function toRequestablePerson(row: RequestablePersonResponse): RequestablePerson {
  return {
    biography: row.biography,
    birthday: row.birthday,
    credits: row.credits.map(toRequestablePersonCredit),
    deathday: row.deathday,
    externalLinks: row.external_links.map(toExternalLink),
    hasImage: row.has_image,
    knownFor: row.known_for,
    name: row.name,
    namespace: row.namespace,
    placeOfBirth: row.place_of_birth,
    value: row.value,
  }
}

export function toRemainingRequests(row: RemainingRequestsResponse): RemainingRequests {
  return {
    canRequest: row.can_request ?? true,
    coverAspect: row.cover_aspect ?? 'poster',
    kind: row.kind,
    left: row.left,
    setUp: row.set_up,
    weeklyLimit: row.weekly_limit,
  }
}

export function toRequestDate(row: RequestDateResponse): RequestDate {
  return {
    available: row.available,
    date: row.date,
    kind: row.kind,
    label: row.label,
    namespace: row.namespace,
    part: row.part,
    partLabel: row.part_label,
    title: row.title,
    value: row.value,
    year: row.year,
  }
}

export function toListedRequest(row: ListedRequestResponse): ListedRequest {
  return {
    ...toOwnRequest(row),
    key: row.key,
    owner: row.owner,
    username: row.username,
  }
}

export function toRequestDefaults(row: RequestDefaultsResponse): RequestDefaultsRow {
  return {
    kind: row.kind,
    newRequester: {
      allowed: row.new_requester.allowed,
      weeklyLimit: row.new_requester.weekly_limit,
    },
    profileKey: row.profile_key,
    rootFolderKey: row.root_folder_key,
    setUp: row.set_up,
    variants: row.variants.map((one) => ({
      profileKey: one.profile_key,
      rootFolderKey: one.root_folder_key,
      variant: one.variant,
    })),
  }
}

export type OperatorTargetStatus = LibraryResolveBatchMatchResponse['status']

export type UnavailableReason = NonNullable<LibraryResolveResponse['unavailable_reason']>

/** One unambiguous local library match and its live operator status. */
export type OperatorTarget = {
  kind: MediaKind
  namespace: string
  value: string
  target: string
  status: OperatorTargetStatus
  soFar: boolean
  files: number
  items: number
}

/** Operator identity resolution for one external identifier. */
export type LibraryResolve = {
  target: string | null
  native: MetadataIdentifier | null
  addable: boolean
  unavailableReason: UnavailableReason | null
  refusedParts: readonly string[]
}

/** One external identifier sent to the bounded local batch resolver. */
export type LibraryResolveBatchEntry = {
  kind: string
  namespace: string
  value: string
}

export function toLibraryResolve(row: LibraryResolveResponse): LibraryResolve {
  return {
    addable: row.addable,
    native:
      row.native === null ? null : { namespace: row.native.namespace, value: row.native.value },
    refusedParts: [...row.refused_parts],
    target: row.target,
    unavailableReason: row.unavailable_reason,
  }
}

export function toOperatorTarget(row: LibraryResolveBatchMatchResponse): OperatorTarget {
  return {
    files: row.files,
    items: row.items,
    kind: row.kind,
    namespace: row.namespace,
    soFar: row.so_far,
    status: row.status,
    target: row.target,
    value: row.value,
  }
}

export function toLibraryResolveBatch(row: LibraryResolveBatchResponse): readonly OperatorTarget[] {
  return row.matches.map(toOperatorTarget)
}

import { codedRefusal, HostError } from '../../api/host-error'
import type {
  OperatorTarget,
  OperatorTargetStatus,
  OwnRequest,
  RemainingRequests,
  RequestHolding,
  RequestStatus,
  UnavailableReason,
} from '../../api/reads'
import type { MessageKey } from '../../i18n/catalog'
import { kindLabel } from '../../i18n/host-words'
import { type Translate, useI18n, useTranslate } from '../../i18n/i18n-context'
import { StatusLabel, StatusPill, type StatusTone } from '../../ui'

const switchKeys: Readonly<Record<string, MessageKey>> = {
  audiobook: 'requests.kind.switch.audiobook',
  movie: 'requests.kind.switch.movie',
  series: 'requests.kind.switch.series',
}

const wordKeys: Readonly<Record<string, MessageKey>> = {
  audiobook: 'requests.kind.word.audiobook',
  movie: 'requests.kind.word.movie',
  series: 'requests.kind.word.series',
}

const searchPlaceholderKeys: Readonly<Record<string, MessageKey>> = {
  audiobook: 'requests.search.placeholder.audiobook',
  movie: 'requests.search.placeholder.movie',
  series: 'requests.search.placeholder.series',
}

const remainingKeys: Readonly<Record<string, MessageKey>> = {
  audiobook: 'requests.remaining.audiobook',
  movie: 'requests.remaining.movie',
  series: 'requests.remaining.series',
}

/** What the media-type choice reads: one type, or every one of them. */
export function kindChoiceLabel(t: Translate, kind: string): string {
  return kind === 'all' ? t('requests.kind.all') : requestKindSwitchLabel(t, kind)
}

/** Label for a media type in the Requester's switch ("Movies", "TV", "Audiobooks"). */
export function requestKindSwitchLabel(t: Translate, kind: string): string {
  const key = switchKeys[kind]
  return key === undefined ? kindLabel(t, kind) : t(key)
}

/** Search placeholder naming the active media type ("Search movies…", etc.). */
export function requestKindSearchPlaceholder(t: Translate, kind: string): string {
  const key = searchPlaceholderKeys[kind]
  return t(key ?? 'requests.search.placeholder')
}

/** Leading word in "{kind} requests are not set up yet. Ask your admin.". */
export function requestKindWord(t: Translate, kind: string): string {
  const key = wordKeys[kind]
  return key === undefined ? kindLabel(t, kind) : t(key)
}

/** Fixed sentence when a media type has no root folder or profile configured. */
export function notSetUpMessage(t: Translate, kind: string): string {
  return t('requests.notSetUp', { kind: requestKindWord(t, kind) })
}

/** Fixed sentence when one media type is not enabled for this Requester. */
export function kindNotAllowedMessage(t: Translate, kind: string): string {
  return t('requests.kindNotAllowed', { kind: requestKindWord(t, kind) })
}

/** How many requests remain this week for one allowed media type, or null when unlimited. */
export function remainingLabel(t: Translate, remaining: RemainingRequests): string | null {
  if (remaining.weeklyLimit === null || remaining.left === null) {
    return null
  }
  const key = remainingKeys[remaining.kind] ?? 'requests.remaining.other'
  return t(key, { left: remaining.left, limit: remaining.weeklyLimit })
}

/** Whether a holding is complete and therefore cannot be requested. */
export function isCompleteHolding(holding: RequestHolding | null): boolean {
  return holding !== null && holding.status === 'available' && !holding.soFar
}

const statusTone: Readonly<Record<RequestStatus, StatusTone>> = {
  available: 'ok',
  downloading: 'active',
  not_found_yet: 'idle',
  not_out_yet: 'idle',
  on_hold: 'attention',
  partly_available: 'attention',
  removed: 'idle',
  searching: 'active',
}

/**
 * Status of one requested movie, audiobook or TV season, always in words and
 * never by colour alone. A season adds its episode count beside the status.
 */
export function RequestStatusLabel({
  request,
}: Readonly<{
  request: Pick<
    OwnRequest,
    'expected' | 'files' | 'items' | 'part' | 'progress' | 'soFar' | 'status'
  >
}>) {
  const { formatDateTime, t } = useI18n()
  return (
    <StatusAndCount
      count={request.part !== null && request.items > 0 ? request : null}
      isPulsing={request.status === 'downloading' || request.status === 'searching'}
      label={statusText(t, formatDateTime, request)}
      progress={request.status === 'downloading' ? request.progress : null}
      tone={statusTone[request.status]}
    />
  )
}

/** A status in words, optional download progress, and how many of a season's episodes have a file. */
function StatusAndCount({
  count,
  isPulsing = false,
  label,
  progress = null,
  tone,
}: Readonly<{
  count: Readonly<{ files: number; items: number }> | null
  isPulsing?: boolean
  label: string
  progress?: number | null
  tone: StatusTone
}>) {
  const { formatNumber, t } = useI18n()
  return (
    <span className="inline-flex flex-wrap items-center gap-x-2 gap-y-0.5">
      <StatusLabel isPulsing={isPulsing} tone={tone}>
        {label}
      </StatusLabel>
      {progress === null ? null : (
        <span className="inline-flex items-center gap-1.5">
          <span
            aria-label={label}
            aria-valuemax={100}
            aria-valuemin={0}
            aria-valuenow={Math.round(progress * 100)}
            className="relative block h-1.5 w-16 overflow-hidden rounded-full bg-border/60"
            role="progressbar"
          >
            <span
              className="block h-full rounded-full bg-status-active transition-[width] duration-300 ease-standard"
              style={{ width: `${Math.round(progress * 100)}%` }}
            />
          </span>
          <span className="tabular-nums text-body-sm text-fg-secondary">
            {formatNumber(progress, { style: 'percent', maximumFractionDigits: 0 })}
          </span>
        </span>
      )}
      {count === null ? null : (
        <span className="tabular-nums text-body-sm text-fg-secondary">
          {t('requests.status.episodes', { files: count.files, items: count.items })}
        </span>
      )}
    </span>
  )
}

function statusText(
  t: Translate,
  formatDateTime: ReturnType<typeof useI18n>['formatDateTime'],
  request: Pick<OwnRequest, 'expected' | 'soFar' | 'status'>,
): string {
  switch (request.status) {
    case 'available':
      return t(request.soFar ? 'requests.status.availableSoFar' : 'requests.status.available')
    case 'on_hold':
      return t('requests.status.onHold')
    case 'downloading':
      return t('requests.status.downloading')
    case 'searching':
      return t('requests.status.searching')
    case 'partly_available':
      return t('requests.status.partlyAvailable')
    case 'not_out_yet': {
      if (request.expected === null) return t('requests.status.notOutYet')
      const date = formatDateTime(new Date(`${request.expected}T00:00:00`), {
        dateStyle: 'long',
      })
      return t('requests.status.notOutYetDated', { date })
    }
    case 'not_found_yet':
      return t('requests.status.notFoundYet')
    case 'removed':
      return t('requests.status.removed')
  }
}

/**
 * Availability mark for a title or season that the library already holds.
 * Null renders nothing: titles without files are not marked.
 */
export function HoldingMark({
  holding,
  showEpisodeCount = false,
}: Readonly<{
  holding: RequestHolding | null
  showEpisodeCount?: boolean | undefined
}>) {
  const { formatDateTime, t } = useI18n()
  if (holding === null) return null
  const showCount = showEpisodeCount && holding.status === 'partly_available' && holding.items > 0
  return (
    <StatusAndCount
      count={showCount ? holding : null}
      label={statusText(t, formatDateTime, { ...holding, expected: null })}
      tone={holding.status === 'available' ? 'ok' : 'attention'}
    />
  )
}

// First match wins, as the host rolls up the requests on a search result.
const rollUpOrder: readonly RequestStatus[] = [
  'downloading',
  'searching',
  'on_hold',
  'partly_available',
  'not_found_yet',
  'not_out_yet',
  'available',
]

/** Where several requests for one title stand, taken together. */
export function rollUpRequests(
  requests: readonly Pick<OwnRequest, 'status'>[],
): RequestStatus | null {
  return rollUpOrder.find((status) => requests.some((row) => row.status === status)) ?? null
}

/**
 * The one mark a title carries in the feed. Only the title's own holding makes
 * it available: one season that arrived does not. Work under way is said before
 * what is partly here, and a title with nothing to say has no mark.
 */
export function TitleStateBadge({
  holding,
  operatorTarget,
  requestStatus,
}: Readonly<{
  holding: RequestHolding | null
  operatorTarget?: OperatorTarget | undefined
  requestStatus: RequestStatus | null
}>) {
  const t = useTranslate()
  if (operatorTarget !== undefined) {
    return <OperatorTargetStatusBadge soFar={operatorTarget.soFar} status={operatorTarget.status} />
  }
  const state = titleState(holding, requestStatus)
  if (state === null) return null
  const [key, tone] = state
  return (
    <StatusPill isPulsing={tone === 'active'} tone={tone}>
      {t(key)}
    </StatusPill>
  )
}

function titleState(
  holding: RequestHolding | null,
  requestStatus: RequestStatus | null,
): readonly [MessageKey, StatusTone] | null {
  if (holding?.status === 'available') {
    return [holding.soFar ? 'requests.status.availableSoFar' : 'requests.status.available', 'ok']
  }
  if (requestStatus === 'downloading') return ['requests.status.downloading', 'active']
  if (requestStatus === 'searching') return ['requests.status.searching', 'active']
  if (requestStatus === 'on_hold') return ['requests.status.onHoldShort', 'attention']
  if (holding !== null || requestStatus === 'partly_available') {
    return ['requests.status.partlyAvailable', 'attention']
  }
  if (requestStatus === 'not_found_yet' || requestStatus === 'not_out_yet') {
    return ['requests.status.requested', 'idle']
  }
  return null
}

const operatorStatusMeta: Readonly<
  Record<OperatorTargetStatus, { key: MessageKey; tone: StatusTone }>
> = {
  available: { key: 'requests.status.available', tone: 'ok' },
  downloading: { key: 'requests.status.downloading', tone: 'active' },
  monitored: { key: 'requests.operator.status.monitored', tone: 'idle' },
  partly_available: { key: 'requests.status.partlyAvailable', tone: 'attention' },
  removing: { key: 'requests.operator.status.removing', tone: 'attention' },
  searching: { key: 'requests.status.searching', tone: 'active' },
  unmonitored: { key: 'requests.operator.status.unmonitored', tone: 'idle' },
}

/** Reconciled live library status pill for operators and viewers across all 7 states. */
export function OperatorTargetStatusBadge({
  soFar = false,
  status,
}: Readonly<{
  soFar?: boolean | undefined
  status: OperatorTargetStatus
}>) {
  const t = useTranslate()
  const meta = operatorStatusMeta[status]
  const key = status === 'available' && soFar ? 'requests.status.availableSoFar' : meta.key
  return (
    <StatusPill isPulsing={meta.tone === 'active'} tone={meta.tone}>
      {t(key)}
    </StatusPill>
  )
}

/** Splits a resolved `owner/key` target string into route params, or returns null. */
export function parseOperatorTarget(target: string | null): { owner: string; key: string } | null {
  if (target === null) return null
  const slash = target.indexOf('/')
  if (slash <= 0 || slash >= target.length - 1) return null
  return { key: target.slice(slash + 1), owner: target.slice(0, slash) }
}

const unavailableReasonKeys: Readonly<Record<UnavailableReason, MessageKey>> = {
  ambiguous: 'requests.operator.unavailable.ambiguous',
  kind_off: 'requests.operator.unavailable.kindOff',
  refused: 'requests.operator.unavailable.refused',
  removing: 'requests.operator.unavailable.removing',
  unbridged: 'requests.operator.unavailable.unbridged',
}

/** Short non-destructive sentence explaining why an operator cannot add this title. */
export function unavailableReasonMessage(t: Translate, reason: UnavailableReason): string {
  return t(unavailableReasonKeys[reason])
}

/** Whether the host has no such title. */
export function isNotFound(error: unknown): boolean {
  return error instanceof HostError && error.status === 404
}

/** What a Requester reads when one title did not load. */
export function titleLoadFailure(t: Translate, error: unknown): string | undefined {
  return isNotFound(error) ? t('requests.title.notFound') : loadFailure(t, error)
}

/** Whether a host error indicates the metadata source is unavailable (503). */
export function isSourceUnavailable(error: Error | null): boolean {
  if (error === null) return false
  return (
    codedRefusal(error, 'source_unavailable') !== null ||
    (error instanceof HostError && error.status === 503)
  )
}

/**
 * What a Requester reads when a page's own read failed: the source by name, and
 * otherwise only that it did not load. Never the host's words.
 */
export function loadFailure(t: Translate, error: unknown): string | undefined {
  return isSourceUnavailable(error as Error | null) ? t('requests.sourceUnavailable') : undefined
}

/**
 * Fixed localized sentence for every refusal code a Requester can receive.
 * Never exposes raw provider or host internal error text.
 */
export function refusalMessage(t: Translate, kind: string, error: Error): string {
  if (isSourceUnavailable(error)) return t('requests.sourceUnavailable')
  if (codedRefusal(error, 'already_available') !== null) {
    return t('requests.refusal.alreadyAvailable')
  }
  if (codedRefusal(error, 'not_set_up') !== null) {
    return notSetUpMessage(t, kind)
  }
  const limit = codedRefusal(error, 'limit_reached')
  if (limit !== null) {
    const left = typeof limit['left'] === 'number' ? limit['left'] : null
    if (left === 0) return t('requests.refusal.limitReachedNoneLeft')
    if (left !== null) return t('requests.refusal.limitReachedWithLeft', { left })
    return t('requests.refusal.limitReached')
  }
  // `not_requestable`, `kind_not_allowed`, and any unexpected failure share the one sentence.
  return t('requests.refusal.generic')
}

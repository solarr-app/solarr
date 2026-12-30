import { codedRefusal, HostError } from '../../api/host-error'
import type { OwnRequest, RemainingRequests, RequestHolding, RequestStatus } from '../../api/reads'
import type { MessageKey } from '../../i18n/catalog'
import { kindLabel } from '../../i18n/host-words'
import { type Translate, useI18n, useTranslate } from '../../i18n/i18n-context'
import { StatusLabel, type StatusTone } from '../../ui'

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

const remainingKeys: Readonly<Record<string, MessageKey>> = {
  audiobook: 'requests.remaining.audiobook',
  movie: 'requests.remaining.movie',
  series: 'requests.remaining.series',
}

/** Label for a media type in the Requester's switch ("Movies", "TV", "Audiobooks"). */
export function requestKindSwitchLabel(t: Translate, kind: string): string {
  const key = switchKeys[kind]
  return key === undefined ? kindLabel(t, kind) : t(key)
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

/** How many requests remain this week for one allowed media type. */
export function remainingLabel(t: Translate, remaining: RemainingRequests): string {
  if (remaining.weeklyLimit === null || remaining.left === null) {
    return t('requests.remaining.unlimited')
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
  request: Pick<OwnRequest, 'expected' | 'files' | 'items' | 'part' | 'soFar' | 'status'>
}>) {
  const { formatDateTime, t } = useI18n()
  return (
    <StatusAndCount
      count={request.part !== null && request.items > 0 ? request : null}
      isPulsing={request.status === 'downloading' || request.status === 'searching'}
      label={statusText(t, formatDateTime, request)}
      tone={statusTone[request.status]}
    />
  )
}

/** A status in words, and how many of a season's episodes have a file. */
function StatusAndCount({
  count,
  isPulsing = false,
  label,
  tone,
}: Readonly<{
  count: Readonly<{ files: number; items: number }> | null
  isPulsing?: boolean
  label: string
  tone: StatusTone
}>) {
  const t = useTranslate()
  return (
    <span className="inline-flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
      <StatusLabel isPulsing={isPulsing} tone={tone}>
        {label}
      </StatusLabel>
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

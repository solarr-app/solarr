import { useQuery } from '@tanstack/react-query'
import { useRef, useState, type ReactNode } from 'react'

import { useStartSearchOperation, useStartSearchOperations } from '../api/mutations'
import { searchOperationsQuery } from '../api/queries'
import {
  searchOperationActive,
  type MetadataIdentifier,
  type TargetDetail,
  type TargetMetadata,
} from '../api/reads'
import { kindLabel, sourceName } from '../i18n/host-words'
import { useI18n, useTranslate } from '../i18n/i18n-context'
import { Button, Disclosure, Fact, FactLine, Icon, MenuButton, useHeldRowFocus } from '../ui'
import { ReleaseSearchDialog } from './release-candidates'
import { SceneNumbers } from './scene-numbers'
import { SeriesAliases } from './series-aliases'
import { useAcquisition } from './media-kinds'
import { itemName } from './subject'
import { operationOverlaps } from './search-operation-status'
import {
  soleItem,
  TargetRefreshResult,
  TargetRemoval,
  useTitleRefresh,
  type TitleRef,
} from './target-actions'
import { ItemState, sizeOnDisk } from './target-items'
import { searchParts } from './target-parts'
import { OrganizationState, TargetOrganization } from './target-organization'
import { WriteState } from './write-state'

/**
 * What a person opens the page to do: search it, by either route.
 *
 * A title that is one item searches that item. One with several searches its
 * monitored ones and says so; choosing a release by hand stays with the items
 * it is for, because no release covers a whole series.
 */
export function TitleSearch({ detail }: Readonly<{ detail: TargetDetail }>) {
  const t = useTranslate()
  const [isPicking, setPicking] = useState(false)
  const sole = soleItem(detail)
  const one = useStartSearchOperation()
  const parts = useStartSearchOperations()
  const operations = useQuery(searchOperationsQuery([detail.target]))
  const known = operations.data ?? []
  const running = known.filter(searchOperationActive).length
  const statusUnavailable = !operations.isFetchedAfterMount || operations.isError
  const searchable = searchParts(detail, known)
  const search = sole === undefined ? parts : one
  const acquires = useAcquisition()
  if (!acquires(detail.owner)) return null
  return (
    <>
      {sole === undefined ? (
        <>
          <p aria-live="polite" className="text-body-sm text-fg-secondary empty:absolute">
            {running === 0 ? '' : t('target.search.running', { count: running })}
          </p>
          <Button
            isDisabled={!detail.monitored || searchable.length === 0 || statusUnavailable}
            isPending={parts.isPending}
            onPress={() =>
              parts.mutate({ key: detail.key, owner: detail.owner, parts: searchable })
            }
            variant="primary"
          >
            {t('target.group.search.short')}
          </Button>
        </>
      ) : (
        <>
          <Button
            isDisabled={
              statusUnavailable ||
              known.some((operation) => operationOverlaps(operation, detail.target, [sole.key]))
            }
            isPending={one.isPending}
            onPress={() => one.mutate({ items: [sole.key], key: detail.key, owner: detail.owner })}
            variant="primary"
          >
            {t('target.search')}
          </Button>
          <Button onPress={() => setPicking(true)} variant="secondary">
            {t('target.manualSearch')}
          </Button>
          <ReleaseSearchDialog
            detail={detail}
            isOpen={isPicking}
            items={[sole.key]}
            onOpenChange={setPicking}
            subject={detail.title}
          />
        </>
      )}
      {/* The button itself reads as pending. */}
      {search.error === null ? null : (
        <WriteState
          error={search.error}
          failedTitle={t('target.search.failed')}
          floating
          isPending={false}
          onDismiss={() => search.reset()}
          subject={t('target.search.subject')}
        />
      )}
    </>
  )
}

/**
 * The rare things a title can be put through, behind one ⋯ menu.
 *
 * They were the loudest controls on the page and the least pressed. An
 * organization that still needs someone stays a visible button beside the
 * menu, so trouble is found without opening anything.
 */
export function TitleMenu({ detail }: Readonly<{ detail: TitleRef }>) {
  const t = useTranslate()
  const [open, setOpen] = useState<'organize' | 'remove' | null>(null)
  const refresh = useTitleRefresh(detail)
  // The state button goes once its organization settles, often while the review
  // it opened is still up; focus then returns to the menu, not to the page.
  const region = useRef<HTMLDivElement>(null)
  const heldFocus = useHeldRowFocus(region)
  return (
    <div className="flex flex-wrap items-center gap-2" ref={region} {...heldFocus}>
      <OrganizationState
        itemKey={detail.key}
        onOpen={() => setOpen('organize')}
        owner={detail.owner}
      />
      <MenuButton
        actions={[
          {
            icon: 'folder',
            id: 'organize',
            label: t('organization.title'),
            onAction: () => setOpen('organize'),
          },
          {
            icon: 'retry',
            id: 'refresh',
            isDisabled: refresh.isPending,
            label: t('target.refresh'),
            onAction: refresh.start,
          },
          {
            icon: 'remove',
            id: 'remove',
            label: t('target.remove'),
            onAction: () => setOpen('remove'),
            tone: 'critical',
          },
        ]}
        label={t('row.more.label', { subject: detail.title })}
        tooltip={t('row.more')}
        trigger={<Icon className="size-5" filled name="more" />}
      />
      <TargetOrganization
        isOpen={open === 'organize'}
        itemKey={detail.key}
        key={`${detail.owner}/${detail.key}`}
        onOpenChange={(next) => setOpen(next ? 'organize' : null)}
        owner={detail.owner}
      />
      <TargetRemoval
        detail={detail}
        isOpen={open === 'remove'}
        onOpenChange={(next) => setOpen(next ? 'remove' : null)}
      />
      <TargetRefreshResult refresh={refresh} />
    </div>
  )
}

/** What the title is: the facts a person tells it apart by, in one line. */
export function TitleFacts({ detail }: Readonly<{ detail: TargetDetail }>) {
  const t = useTranslate()
  const { formatNumber } = useI18n()
  const metadata = detail.metadata
  // No score is ever zero: a provider with no votes yet answers one.
  const rating = metadata?.ratings.find((one) => one.value > 0)
  const imdb = metadata?.identifiers.map(identifierUrl).find((url) => url !== null)
  // A provider's blank is its own blank, and a zero runtime is one too.
  const facts: readonly ReactNode[] = [
    kindLabel(t, detail.kind),
    ...(metadata === null
      ? []
      : [
          metadata.network === '' ? metadata.studio : metadata.network,
          metadata.status,
          metadata.runtimeMinutes === null || metadata.runtimeMinutes <= 0
            ? ''
            : t('target.metadata.runtimeValue', { count: metadata.runtimeMinutes }),
          metadata.certification,
          metadata.genres.join(t('target.metadata.separator')),
          rating === undefined
            ? ''
            : t('target.fact.rating', {
                source: sourceName(rating.source),
                value: formatNumber(rating.value),
              }),
        ]),
  ]
  return (
    <FactLine className="text-body">
      {facts.map((fact, index) =>
        // The order is fixed, so the position is the fact's identity.
        fact === '' ? null : <Fact key={index}>{fact}</Fact>,
      )}
      {imdb === undefined ? null : (
        <Fact>
          <a
            className="text-accent underline"
            href={imdb}
            rel="noreferrer noopener"
            target="_blank"
          >
            IMDb
          </a>
        </Fact>
      )}
    </FactLine>
  )
}

/**
 * How the title stands: what is here, what is not, and when there is more.
 *
 * A title with exactly one item is that item, so it has a state and no counts.
 */
export function TitleState({ detail }: Readonly<{ detail: TargetDetail }>) {
  const t = useTranslate()
  const { formatFileSize } = useI18n()
  const sole = soleItem(detail)
  const size = sizeOnDisk(detail.items)
  const downloading = detail.items.filter((item) => item.acquisitionState === 'grabbed').length
  return (
    <FactLine className="text-body">
      {sole !== undefined ? (
        <>
          {sole.label.toLowerCase() === detail.title.toLowerCase() ? null : (
            <Fact className="text-fg">{itemName(sole)}</Fact>
          )}
          <Fact className="font-medium text-fg">
            <ItemState detail={detail} row={sole} />
          </Fact>
        </>
      ) : (
        <>
          <Fact className="font-medium text-fg">
            {t('library.filesPresent', { present: detail.fileCount, total: detail.itemCount })}
          </Fact>
          {detail.missingCount === 0 ? null : (
            <Fact className="font-medium text-status-attention">
              {t('library.missingCount', { count: detail.missingCount })}
            </Fact>
          )}
          {size === null ? null : <Fact>{formatFileSize(size)}</Fact>}
          {downloading === 0 ? null : (
            <Fact>{t('target.group.downloading', { count: downloading })}</Fact>
          )}
          {detail.monitored ? null : <Fact>{t('library.notMonitored')}</Fact>}
        </>
      )}
      <TitleDate detail={detail} />
    </FactLine>
  )
}

/** When it next airs or releases, or last did, naming the item the host dated. */
function TitleDate({ detail }: Readonly<{ detail: TargetDetail }>) {
  const t = useTranslate()
  const { formatDateTime } = useI18n()
  const on = detail.release ?? detail.aired
  if (on === null) return null
  const date = formatDateTime(new Date(`${on}T00:00:00`), { dateStyle: 'medium' })
  const ahead = detail.release !== null
  const dated = detail.items.filter((one) => one.dated === on && one.monitored !== false)
  // Of several on one day, the first is next and the last is latest.
  const item = dated.at(ahead ? 0 : -1)
  return (
    <Fact>
      {item === undefined
        ? t(ahead ? 'target.fact.releases' : 'target.fact.released', { date })
        : t(ahead ? 'target.fact.next' : 'target.fact.latest', { date, item: item.label })}
    </Fact>
  )
}

/**
 * Where the title lives and what else the host was told about it: looked up now
 * and then, so folded away from what a person comes to the page for.
 */
export function TitleDetails({ detail }: Readonly<{ detail: TargetDetail }>) {
  const t = useTranslate()
  const { formatDateTime } = useI18n()
  return (
    <Disclosure label={t('target.metadata.details')}>
      <div className="grid gap-3">
        <dl className="flex min-w-0 flex-wrap gap-2">
          <Chip label={t('target.path')} value={detail.path ?? t('target.pathUnknown')} />
          <Chip
            label={t('target.added')}
            value={
              detail.added === null
                ? t('target.pathUnknown')
                : formatDateTime(new Date(detail.added), {
                    dateStyle: 'medium',
                    timeStyle: 'short',
                  })
            }
          />
          {detail.metadata === null ? null : <MetadataChips metadata={detail.metadata} />}
        </dl>
        {detail.metadata === null ? null : <MetadataSources metadata={detail.metadata} />}
        {/* The series routes address the TV module's own titles. */}
        {detail.owner === 'tv' ? <SeriesAliases seriesKey={detail.key} /> : null}
        {detail.owner === 'tv' ? (
          <SceneNumbers items={detail.items} key={detail.key} seriesKey={detail.key} />
        ) : null}
      </div>
    </Disclosure>
  )
}

/**
 * One fact, drawn as a chip.
 *
 * The value is not truncated: a chip wraps and the row reflows, which is what
 * keeps a long path readable on a phone instead of ending in an ellipsis that
 * hides the part that differs.
 */
function Chip({ label, value }: Readonly<{ label: string; value: string }>) {
  return (
    <div className="flex min-w-0 items-baseline gap-1.5 rounded-sm border border-border/70 bg-surface-sunken/70 px-2.5 py-1">
      <dt className="text-label text-fg-secondary">{label}</dt>
      <dd className="min-w-0 text-body-sm wrap-anywhere text-fg">{value}</dd>
    </div>
  )
}

/**
 * Provider facts the title line has no room for.
 *
 * Each is omitted when the provider's own value is blank, and none is ever
 * substituted with a placeholder: "this provider returned no original title"
 * and "nobody asked a provider" are different facts, and the second one is the
 * whole document being null.
 */
function MetadataChips({ metadata }: Readonly<{ metadata: TargetMetadata }>) {
  const t = useTranslate()
  const { formatNumber } = useI18n()
  return (
    <>
      {metadata.network === '' || metadata.studio === '' ? null : (
        <Chip label={t('target.metadata.studio')} value={metadata.studio} />
      )}
      {metadata.originalTitle === '' ? null : (
        <Chip label={t('target.metadata.originalTitle')} value={metadata.originalTitle} />
      )}
      {metadata.originalLanguage === '' ? null : (
        <Chip label={t('target.metadata.originalLanguage')} value={metadata.originalLanguage} />
      )}
      {metadata.ratings
        .filter((rating) => rating.value > 0)
        .map((rating) => (
          <Chip
            key={rating.source}
            label={sourceName(rating.source)}
            // Zero votes is a provider that publishes none, not an unpopular title.
            value={
              rating.votes <= 0
                ? formatNumber(rating.value)
                : t('target.metadata.rating', {
                    value: formatNumber(rating.value),
                    votes: formatNumber(rating.votes),
                  })
            }
          />
        ))}
    </>
  )
}

/**
 * Ids, and how old the snapshot is.
 *
 * `refreshed` is rendered rather than tucked away because the whole document is
 * a snapshot: a rating with no date on it is a number whose age only the host
 * knows, and a person deciding whether to re-fetch has no other signal.
 */
function MetadataSources({ metadata }: Readonly<{ metadata: TargetMetadata }>) {
  const t = useTranslate()
  const { formatDateTime } = useI18n()
  return (
    <div className="grid gap-2">
      {metadata.identifiers.length === 0 ? null : (
        <div className="grid gap-0.5">
          <p className="text-label text-fg-secondary">{t('target.metadata.identifiers')}</p>
          <ul className="flex flex-wrap gap-x-3 gap-y-0.5 p-0 text-body-sm">
            {metadata.identifiers.map((identifier) => (
              <li key={`${identifier.namespace}/${identifier.value}`}>
                <ExternalIdentifier identifier={identifier} />
              </li>
            ))}
          </ul>
        </div>
      )}
      <p className="text-body-sm text-fg-muted">
        {t('target.metadata.provenance', {
          provider: metadata.provider,
          refreshed: formatDateTime(new Date(metadata.refreshed), {
            dateStyle: 'medium',
            timeStyle: 'short',
          }),
        })}
      </p>
    </div>
  )
}

/**
 * A stored identifier, linked only where the namespace alone names a page.
 *
 * IMDb is the one that does: every work, film or series, lives at
 * `/title/{tt…}/`. TMDB and TheTVDB both split their catalogues by media type —
 * `/movie/{id}` against `/tv/{id}` — so a link to either could only be built by
 * asking what kind of target this is, which core code does not do (ADR-0036),
 * and guessing wrong sends a person to a stranger's film. Those render as the
 * text they are, which is still the value someone can paste.
 */
function ExternalIdentifier({ identifier }: Readonly<{ identifier: MetadataIdentifier }>) {
  const t = useTranslate()
  const label = t('target.metadata.identifier', {
    namespace: identifier.namespace,
    value: identifier.value,
  })
  const href = identifierUrl(identifier)
  if (href === null) return <span className="text-fg-secondary">{label}</span>
  return (
    <a
      className="text-accent underline"
      href={href}
      rel="noreferrer noopener"
      target="_blank"
      title={t('target.metadata.identifierLink', { namespace: identifier.namespace })}
    >
      {label}
    </a>
  )
}

/** The one namespace whose URL needs nothing this page would have to guess. */
function identifierUrl(identifier: MetadataIdentifier): string | null {
  if (identifier.namespace !== 'imdb') return null
  return `https://www.imdb.com/title/${encodeURIComponent(identifier.value)}/`
}

import type { ReactNode } from 'react'

import type { RequestableTitle } from '../../api/reads'
import type { MessageKey } from '../../i18n/catalog'
import { useI18n } from '../../i18n/i18n-context'
import { localIsoDate } from '../../routing/search'
import type { TitleOrigin } from '../../routing/state'
import { Badge, Panel } from '../../ui'
import { RequestPersonLink, runtimeLabel } from './request-cells'

/** When a title comes out in each way it does, as far as the source knows. */
export function ReleaseDates({ title }: Readonly<{ title: RequestableTitle }>) {
  const { formatDateTime, t } = useI18n()
  const known: readonly (readonly [MessageKey, string | null])[] = [
    ['requests.release.theatrical', title.theatricalRelease],
    ['requests.release.digital', title.digitalRelease],
    ['requests.release.physical', title.physicalRelease],
  ]
  const releases = known.flatMap(([label, date]) => (date === null ? [] : [{ date, label }]))
  if (releases.length === 0) return null
  const today = localIsoDate(new Date())
  return (
    <Panel isFlat title={t('requests.release.title')}>
      <ol className="flex list-none flex-col p-0 sm:flex-row">
        {releases.map(({ date, label }) => {
          const isAhead = date > today
          return (
            <li
              // The line runs down on a phone and across from there on.
              className="relative min-w-0 flex-1 border-s-2 border-border-strong ps-4 pb-4 last:pb-0 sm:border-s-0 sm:border-t-2 sm:ps-0 sm:pe-4 sm:pt-4 sm:pb-0"
              key={label}
            >
              <span
                aria-hidden="true"
                className={[
                  'absolute -start-[7px] top-1 size-3 rounded-full border-2 sm:start-0 sm:-top-[7px]',
                  isAhead ? 'border-border-control bg-surface-raised' : 'border-accent bg-accent',
                ].join(' ')}
              />
              <p className="text-body-sm text-fg-muted">{t(label)}</p>
              <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-body font-semibold tabular-nums text-fg">
                {formatDateTime(new Date(`${date}T00:00:00`), { dateStyle: 'medium' })}
                {isAhead ? <Badge>{t('requests.release.upcoming')}</Badge> : null}
              </p>
            </li>
          )
        })}
      </ol>
    </Panel>
  )
}

/** Whether a title is one recording among others: somebody reads it, publishes it or cut it. */
export function hasEdition(title: RequestableTitle): boolean {
  return title.narrators.length > 0 || title.publisher !== null || title.abridged !== null
}

/** What tells this recording apart: who reads it, whether it is cut, how long it runs. */
export function EditionDetails({
  narratorLinks,
  title,
}: Readonly<{
  narratorLinks?: ReadonlyMap<string, Readonly<{ namespace: string; value: string }>> | undefined
  title: RequestableTitle
}>) {
  const { formatList, t } = useI18n()
  if (!hasEdition(title)) return null
  const { abridged, collectionPosition: position, collectionTitle, narrators, publisher } = title
  const origin: TitleOrigin = {
    kind: title.kind,
    namespace: title.namespace,
    title: title.title,
    value: title.value,
  }
  const series =
    collectionTitle === null || position === null
      ? collectionTitle
      : t('requests.edition.position', { position, title: collectionTitle })
  const narratorNode: ReactNode =
    narrators.length === 0
      ? null
      : narratorLinks === undefined || narratorLinks.size === 0
        ? formatList(narrators)
        : narrators.map((name, index) => {
            const person = narratorLinks.get(name)
            return (
              <span key={`${name}:${index}`}>
                {index > 0 ? ', ' : null}
                {person === undefined ? (
                  name
                ) : (
                  <RequestPersonLink
                    className="text-accent underline decoration-border-strong underline-offset-2 hover:decoration-accent"
                    fromTitle={origin}
                    person={person}
                  >
                    {name}
                  </RequestPersonLink>
                )}
              </span>
            )
          })
  const rows: readonly (readonly [MessageKey, ReactNode])[] = [
    ['requests.edition.narrators', narratorNode],
    ['requests.edition.series', series],
    ['requests.edition.length', runtimeLabel(t, title.runtimeMinutes)],
    [
      'requests.edition.recording',
      abridged === null ? null : t(abridged ? 'add.abridged' : 'add.unabridged'),
    ],
    ['requests.edition.publisher', publisher],
  ]
  return (
    <Panel isFlat title={t('requests.edition.title')}>
      <dl className="grid grid-cols-1 gap-x-6 gap-y-4 min-[24rem]:grid-cols-2 lg:grid-cols-3">
        {rows.map(([label, value]) =>
          value === null ? null : (
            <div className="min-w-0" key={label}>
              <dt className="text-body-sm text-fg-muted">{t(label)}</dt>
              <dd className="text-body font-medium break-words tabular-nums text-fg">{value}</dd>
            </div>
          ),
        )}
      </dl>
    </Panel>
  )
}

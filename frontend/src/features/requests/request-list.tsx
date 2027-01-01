import { type ReactNode, useRef, useState } from 'react'

import type { OwnRequest } from '../../api/reads'
import { narrowDataQuery, useMediaQuery } from '../../design/use-media-query'
import { kindLabel } from '../../i18n/host-words'
import { useI18n } from '../../i18n/i18n-context'
import { ErrorState, Fact, FactLine, Poster } from '../../ui'
import { titleWithYear } from '../subject'
import { RemoveRequestAction } from './remove-request-action'
import { RequestStatusLabel } from './request-status'

export type RequestListProps<TRow extends OwnRequest> = {
  /** What the list is, for a reader who arrives on it by landmark. */
  caption: string
  /** Who asked, where the list holds more than one person's. */
  personOf?: ((row: TRow) => string) | undefined
  posterUrl: (row: TRow) => string
  /** The link that opens a title. Its area is the whole row's, by `className`. */
  renderLink: (row: TRow, className: string, title: string) => ReactNode
  /** Optional secondary link rendered above the stretched row link. */
  renderSecondaryLink?: ((row: TRow) => ReactNode) | undefined
  rows: readonly TRow[]
  testId?: string | undefined
}

/**
 * Requests as rows with the art, the words of what was asked for, and a remove
 * action sitting above the row's stretched link.
 */
export function RequestList<TRow extends OwnRequest>({
  caption,
  personOf,
  posterUrl,
  renderLink,
  renderSecondaryLink,
  rows,
  testId,
}: Readonly<RequestListProps<TRow>>) {
  const { formatDateTime, t } = useI18n()
  const isNarrow = useMediaQuery(narrowDataQuery)
  const listRef = useRef<HTMLUListElement>(null)
  const [removeError, setRemoveError] = useState<string | null>(null)

  const restoreFocusAfter = (removedIndex: number) => {
    requestAnimationFrame(() => {
      const items = listRef.current?.querySelectorAll<HTMLLIElement>(':scope > li')
      if (!items || items.length === 0) return
      const nextItem = items[Math.min(removedIndex, items.length - 1)]
      nextItem?.querySelector<HTMLElement>('a, button')?.focus()
    })
  }

  return (
    <div className="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-3">
      {removeError === null ? null : (
        <ErrorState description={removeError} title={t('requests.remove.failed')} />
      )}
      <ul
        aria-label={caption}
        // To the edges of a phone's screen, as a title's episodes are.
        className="-mx-3 list-none divide-y divide-border border-y border-border p-0 sm:-mx-4 md:mx-0"
        data-testid={testId}
        ref={listRef}
      >
        {rows.map((row, index) => {
          const title = titleWithYear(row.title, row.year)
          const person = personOf?.(row)
          return (
            <li
              className="relative isolate flex items-start gap-3 px-3 py-3 transition-colors ease-standard duration-[var(--solarr-duration-fast)] hover:bg-surface-sunken/60 sm:gap-4 sm:px-4 md:px-2"
              data-row-key={row.id}
              key={row.id}
            >
              {/* The title is in words beside it. */}
              <span aria-hidden="true" className="w-14 shrink-0 sm:w-16">
                <Poster
                  alt={row.title}
                  aspect={row.coverAspect}
                  size="fill"
                  src={row.hasPoster ? posterUrl(row) : null}
                />
              </span>
              <div className="grid min-w-0 flex-1 gap-1">
                <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-0.5">
                  <h3 className="min-w-0 text-body font-medium text-fg wrap-anywhere">
                    {renderLink(
                      row,
                      'after:absolute after:inset-0 after:z-[1] hover:text-accent focus-visible:outline-none focus-visible:after:outline-2 focus-visible:after:-outline-offset-2 focus-visible:after:outline-focus',
                      title,
                    )}
                    {row.partLabel === null ? null : (
                      <span className="font-normal text-fg-secondary">{` · ${row.partLabel}`}</span>
                    )}
                  </h3>
                  <div className="flex shrink-0 items-center gap-1">
                    <RequestStatusLabel request={row} />
                    {isNarrow ? null : (
                      <div className="relative z-[2] -my-1.5 -me-1.5 empty:hidden">
                        <RemoveRequestAction
                          onError={setRemoveError}
                          onRemoved={() => {
                            setRemoveError(null)
                            restoreFocusAfter(index)
                          }}
                          person={person}
                          request={row}
                          shape="icon"
                        />
                      </div>
                    )}
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                  <FactLine className="text-body-sm text-fg-muted">
                    <Fact>{kindLabel(t, row.kind)}</Fact>
                    {person === undefined ? null : (
                      <Fact>{t('requests.list.by', { name: person })}</Fact>
                    )}
                    <Fact>
                      <span className="sr-only">{t('requests.list.column.requested')} </span>
                      {formatDateTime(new Date(row.requestedAt), {
                        dateStyle: 'medium',
                        relative: true,
                      })}
                    </Fact>
                  </FactLine>
                  {renderSecondaryLink === undefined ? null : (
                    <span className="relative z-[2] inline-flex empty:hidden">
                      {renderSecondaryLink(row)}
                    </span>
                  )}
                </div>
                {row.overview === '' ? null : (
                  <p className="line-clamp-2 max-w-prose text-body-sm text-pretty text-fg-secondary">
                    {row.overview}
                  </p>
                )}
              </div>
              {isNarrow ? (
                <div className="relative z-[2] -mt-1 -me-1.5 shrink-0 empty:hidden">
                  <RemoveRequestAction
                    asMenu
                    onError={setRemoveError}
                    onRemoved={() => {
                      setRemoveError(null)
                      restoreFocusAfter(index)
                    }}
                    person={person}
                    request={row}
                  />
                </div>
              ) : null}
            </li>
          )
        })}
      </ul>
    </div>
  )
}

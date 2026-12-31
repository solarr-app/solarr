import { useQuery } from '@tanstack/react-query'
import { useEffect, useId, useRef, useState } from 'react'

import {
  seriesAliasesQuery,
  useSaveSeriesAliases,
  type HeldSeriesAlias,
  type SeriesAlias,
} from '../api/series-aliases'
import { useI18n, useTranslate, type Translate } from '../i18n/i18n-context'
import { usePermission } from '../shell/permissions'
import { Button, Disclosure, TextField, useHeldRowFocus } from '../ui'
import { ReadState } from './read-state'
import { WriteState } from './write-state'

/**
 * A series' alternative titles, each optionally naming one of its seasons.
 *
 * Fansub and scene releases often name a later season of an anime by its own
 * title (`Anime Title Second Arc - 05`). A title tied to a season is how such a
 * release reaches that season's episodes; without one it is read as the whole
 * series. The list is saved whole, as the host replaces it whole.
 */
export function SeriesAliases({ seriesKey }: Readonly<{ seriesKey: string }>) {
  const t = useTranslate()
  const query = useQuery(seriesAliasesQuery(seriesKey))
  const held = query.data
  return (
    <Disclosure
      {...(held === undefined
        ? {}
        : { hint: t('target.aliases.count', { count: held.aliases.length }) })}
      isFlat
      label={t('target.aliases')}
    >
      <ReadState
        data={held}
        error={query.error}
        isPending={query.isPending}
        onRetry={() => void query.refetch()}
        subject={t('target.aliases.pending')}
      >
        {({ aliases, removed }) => (
          <AliasEditor aliases={aliases} removed={removed} seriesKey={seriesKey} />
        )}
      </ReadState>
    </Disclosure>
  )
}

/**
 * One row as typed: the season stays text until it is saved. `held` is the
 * saved alias the row started from, whose host-side facts apply only while
 * the row still states it.
 */
type Draft = {
  id: string
  title: string
  season: string
  sceneSeason: string
  held?: HeldSeriesAlias
}

/** The titles and seasons of a list, which is all an edit can change. */
function titlesOf(aliases: readonly SeriesAlias[]): string {
  return JSON.stringify(aliases.map((alias) => [alias.title, alias.season, alias.sceneSeason]))
}

/** Rows for a held list; `round` keeps their ids apart from an earlier seeding's. */
function seed(aliases: readonly HeldSeriesAlias[], round: number): readonly Draft[] {
  return aliases.map((alias, index) => ({
    held: alias,
    id: `${round}:${index}`,
    sceneSeason: alias.sceneSeason === null ? '' : String(alias.sceneSeason),
    season: alias.season === null ? '' : String(alias.season),
    title: alias.title,
  }))
}

function seasonOf(text: string): number | null | undefined {
  const value = text.trim()
  if (value === '') return null
  return /^\d+$/.test(value) ? Number(value) : undefined
}

/** The release season as typed; undefined when wrong, or with no season to stand for. */
function sceneSeasonOf(draft: Draft): number | null | undefined {
  const value = seasonOf(draft.sceneSeason)
  return typeof value === 'number' && seasonOf(draft.season) === null ? undefined : value
}

/** The notice for a saved season title another series also binds, if any. */
function SharedNotice({ alias }: Readonly<{ alias: HeldSeriesAlias | undefined }>) {
  const { formatList, formatNumber, t } = useI18n()
  if (alias === undefined || alias.sharedWith.length === 0) return null
  const titles = alias.sharedWith.map((holder) => holder.title)
  // Same-titled series are named with their year, as the add page names a
  // candidate, so the notice never reads "The Office and The Office".
  const names = alias.sharedWith.map((holder) =>
    holder.year === null || titles.filter((title) => title === holder.title).length < 2
      ? holder.title
      : `${holder.title} (${formatNumber(holder.year, { useGrouping: false })})`,
  )
  return (
    <p className="w-full text-body-sm text-status-attention sm:col-span-4">
      {t('target.aliases.shared', { series: formatList(names) })}
    </p>
  )
}

function seasonLabel(t: Translate, season: number | null): string {
  return season === null
    ? t('target.aliases.season.all')
    : t('target.aliases.season.numbered', { number: season })
}

/** How the host compares titles, near enough to hide one a row already states. */
function sameTitle(left: string, right: string): boolean {
  return left.trim().toLowerCase() === right.trim().toLowerCase()
}

/** Removed titles, each with every season it stood for. */
function byTitle(removed: readonly SeriesAlias[]): readonly (readonly SeriesAlias[])[] {
  const groups = new Map<string, SeriesAlias[]>()
  for (const alias of removed) {
    const key = alias.title.trim().toLowerCase()
    groups.set(key, [...(groups.get(key) ?? []), alias])
  }
  return [...groups.values()]
}

function AliasEditor({
  aliases,
  removed,
  seriesKey,
}: Readonly<{
  aliases: readonly HeldSeriesAlias[]
  removed: readonly SeriesAlias[]
  seriesKey: string
}>) {
  const t = useTranslate()
  const canManage = usePermission('library.manage')
  const save = useSaveSeriesAliases()
  const nextId = useRef(0)
  // Removing a row unmounts the focused Remove button; focus moves to the
  // next row, or to Add a title once none is left, rather than to the page.
  const region = useRef<HTMLDivElement>(null)
  const rowFocus = useHeldRowFocus(region)
  const [seeded, setSeeded] = useState({ aliases, round: 0 })
  const [drafts, setDrafts] = useState(() => seed(aliases, 0))
  // A restored title's row takes focus from its Restore button, which goes.
  // Declared after useHeldRowFocus on purpose: its effect, run first, lands
  // focus on the region's first control, and this one then moves it on.
  const restored = useRef<string | null>(null)
  const removedHeading = useId()
  useEffect(() => {
    const id = restored.current
    if (id === null) return
    restored.current = null
    region.current?.querySelector<HTMLInputElement>(`[data-row-key="${id}"] input`)?.focus()
  })
  if (seeded.aliases !== aliases) {
    if (titlesOf(seeded.aliases) === titlesOf(aliases)) {
      // Only what other series bind moved (a refetch): the rows being edited
      // stay, each saved one taking its fresh facts.
      const fresh = new Map(aliases.map((alias) => [titlesOf([alias]), alias]))
      setSeeded({ aliases, round: seeded.round })
      setDrafts(
        drafts.map((draft) =>
          draft.held === undefined
            ? draft
            : { ...draft, held: fresh.get(titlesOf([draft.held])) ?? draft.held },
        ),
      )
    } else {
      // The held titles changed (this editor's save, or another's): start
      // again from them in place. Remounting instead would unmount the
      // focused Save button, dropping focus and leaving its pending
      // announcement naming an element that is gone.
      const round = seeded.round + 1
      setSeeded({ aliases, round })
      setDrafts(seed(aliases, round))
    }
  }

  if (!canManage) {
    return aliases.length === 0 ? (
      <p className="text-body-sm text-fg-muted">{t('target.aliases.empty')}</p>
    ) : (
      <ul className="grid list-none gap-1 p-0 text-body-sm text-fg">
        {aliases.map((alias) => (
          <li className="flex flex-wrap gap-x-2" key={titlesOf([alias])}>
            <span>{alias.title}</span>
            <span className="text-fg-secondary">{seasonLabel(t, alias.season)}</span>
            {alias.sceneSeason === null ? null : (
              <span className="text-fg-secondary">
                {t('target.aliases.sceneSeason.numbered', { number: alias.sceneSeason })}
              </span>
            )}
            <SharedNotice alias={alias} />
          </li>
        ))}
      </ul>
    )
  }

  // A row left without a title states nothing, so it is not sent.
  const stated = drafts.filter((draft) => draft.title.trim() !== '')
  const seasons = stated.map((draft) => seasonOf(draft.season))
  const sceneSeasons = stated.map(sceneSeasonOf)
  const invalid = [...seasons, ...sceneSeasons].includes(undefined)
  const next: SeriesAlias[] = stated.map((draft, index) => ({
    sceneSeason: sceneSeasons[index] ?? null,
    season: seasons[index] ?? null,
    title: draft.title,
  }))
  const unchanged = titlesOf(next) === titlesOf(aliases)

  function edit(id: string, change: Partial<Omit<Draft, 'id'>>): void {
    setDrafts(drafts.map((draft) => (draft.id === id ? { ...draft, ...change } : draft)))
  }

  /** Adds a row for each alias, or a blank one, and returns the first one's id. */
  function add(added: readonly SeriesAlias[] = []): string {
    const blank: SeriesAlias = { sceneSeason: null, season: null, title: '' }
    const first = nextId.current
    const rows = (added.length === 0 ? [blank] : added).map((alias, index) => ({
      id: `new:${first + index}`,
      sceneSeason: alias.sceneSeason === null ? '' : String(alias.sceneSeason),
      season: alias.season === null ? '' : String(alias.season),
      title: alias.title,
    }))
    nextId.current = first + rows.length
    setDrafts([...drafts, ...rows])
    return `new:${first}`
  }

  // A removed title a row states again is on its way back: not offered twice.
  const restorable = byTitle(removed).filter(
    ([first]) => !drafts.some((draft) => sameTitle(draft.title, first?.title ?? '')),
  )

  return (
    <div className="grid gap-3" ref={region} {...rowFocus}>
      <p className="max-w-prose text-body-sm text-fg-muted">{t('target.aliases.hint')}</p>
      {drafts.length === 0 ? (
        <p className="text-body-sm text-fg-muted">{t('target.aliases.empty')}</p>
      ) : (
        <ul className="grid list-none gap-3 p-0" data-testid="series-aliases">
          {drafts.map((draft, index) => (
            <li
              className="grid items-start gap-2 sm:grid-cols-[minmax(0,1fr)_8rem_8rem_auto]"
              data-row-key={draft.id}
              key={draft.id}
            >
              <TextField
                isDisabled={save.isPending}
                label={t('target.aliases.title')}
                onChange={(title) => edit(draft.id, { title })}
                value={draft.title}
              />
              <TextField
                errorMessage={t('target.aliases.season.invalid')}
                inputMode="numeric"
                isDisabled={save.isPending}
                isInvalid={seasonOf(draft.season) === undefined}
                label={t('target.aliases.season')}
                onChange={(season) => edit(draft.id, { season })}
                placeholder={t('target.aliases.season.all')}
                value={draft.season}
              />
              <TextField
                errorMessage={t('target.aliases.sceneSeason.invalid')}
                inputMode="numeric"
                isDisabled={save.isPending}
                isInvalid={sceneSeasonOf(draft) === undefined}
                label={t('target.aliases.sceneSeason')}
                onChange={(sceneSeason) => edit(draft.id, { sceneSeason })}
                placeholder={t('target.aliases.sceneSeason.same')}
                value={draft.sceneSeason}
              />
              <Button
                aria-label={t('target.aliases.remove.named', { number: index + 1 })}
                className="sm:mt-6"
                isDisabled={save.isPending}
                onPress={() => setDrafts(drafts.filter((other) => other.id !== draft.id))}
                variant="ghost"
              >
                {t('target.aliases.remove')}
              </Button>
              <SharedNotice
                alias={
                  draft.held !== undefined &&
                  draft.title === draft.held.title &&
                  seasonOf(draft.season) === draft.held.season &&
                  sceneSeasonOf(draft) === draft.held.sceneSeason
                    ? draft.held
                    : undefined
                }
              />
            </li>
          ))}
        </ul>
      )}
      <div className="flex flex-wrap gap-2">
        <Button isDisabled={save.isPending} onPress={() => add()} variant="ghost">
          {t('target.aliases.add')}
        </Button>
        <Button
          isDisabled={unchanged || invalid}
          isPending={save.isPending}
          onPress={() => save.mutate({ aliases: next, key: seriesKey })}
          variant="secondary"
        >
          {t('target.aliases.save')}
        </Button>
      </div>
      {restorable.length > 0 && (
        <section aria-labelledby={removedHeading} className="grid gap-2">
          <h4 className="text-body-sm font-medium text-fg" id={removedHeading}>
            {t('target.aliases.removed')}
          </h4>
          <p className="max-w-prose text-body-sm text-fg-muted">
            {t('target.aliases.removed.hint')}
          </p>
          <ul className="grid list-none gap-1 p-0">
            {restorable.map((entries) => {
              const title = entries[0]?.title ?? ''
              return (
                <li className="flex flex-wrap items-center gap-x-2" key={title}>
                  <span className="text-body-sm text-fg">{title}</span>
                  {entries
                    .filter((alias) => alias.season !== null)
                    .map((alias) => (
                      <span className="text-body-sm text-fg-secondary" key={titlesOf([alias])}>
                        {seasonLabel(t, alias.season)}
                      </span>
                    ))}
                  <Button
                    aria-label={t('target.aliases.restore.named', { title })}
                    isDisabled={save.isPending}
                    onPress={() => {
                      restored.current = add(entries)
                    }}
                    variant="ghost"
                  >
                    {t('target.aliases.restore')}
                  </Button>
                </li>
              )
            })}
          </ul>
        </section>
      )}
      <WriteState
        error={save.error}
        failedTitle={t('target.aliases.failed')}
        isPending={save.isPending}
        onDismiss={() => save.reset()}
        subject={t('target.aliases.subject')}
      />
    </div>
  )
}

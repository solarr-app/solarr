import { useQuery } from '@tanstack/react-query'
import { useRef, useState } from 'react'

import type { ItemRow } from '../api/reads'
import {
  sceneNumbersQuery,
  useSaveSceneNumbers,
  type SceneNumber,
  type SceneNumberSource,
} from '../api/scene-numbers'
import { useI18n, useTranslate, type Translate } from '../i18n/i18n-context'
import { usePermission } from '../shell/permissions'
import { Button, Disclosure, Select, TextField, useHeldRowFocus } from '../ui'
import { ReadState } from './read-state'
import { WriteState } from './write-state'

/**
 * How release names number a series' episodes where they differ from TVDB
 * (ADR-0077, ADR-0080).
 *
 * Fansub and scene groups often split one long TVDB season in two or number
 * a double episode once. An episode given its scene numbers is matched by
 * them before its TVDB numbers, and searched by them. TheXEM fills these on
 * add and refresh; editing a row turns that row into a manual override while
 * untouched TheXEM rows stay refreshable.
 *
 * A series with no numbering entered shows nothing: few series need it, and
 * the right numbers are not something this page can tell a person. Once shown
 * it stays for the visit, so saving an emptied list does not take the editor
 * and its focus away.
 */
export function SceneNumbers({
  items,
  seriesKey,
}: Readonly<{ items: readonly ItemRow[]; seriesKey: string }>) {
  const t = useTranslate()
  const query = useQuery(sceneNumbersQuery(seriesKey))
  const held = query.data
  const [shown, setShown] = useState(false)
  if (!shown && held !== undefined && held.length > 0) setShown(true)
  // A failed read cannot say there is no numbering, so it is still reported.
  if (!shown && !(held === undefined && query.isError)) return null
  return (
    <Disclosure
      {...(held === undefined ? {} : { hint: disclosureHint(t, held) })}
      isFlat
      label={t('target.scene')}
    >
      <ReadState
        data={held}
        error={query.error}
        isPending={query.isPending}
        onRetry={() => void query.refetch()}
        subject={t('target.scene.pending')}
      >
        {(entries) => <SceneEditor entries={entries} items={items} seriesKey={seriesKey} />}
      </ReadState>
    </Disclosure>
  )
}

function disclosureHint(t: Translate, entries: readonly SceneNumber[]): string {
  const count = t('target.scene.count', { count: entries.length })
  const summary = sourceSummary(t, entries)
  return summary === null ? count : `${count} · ${summary}`
}

function sourceSummary(t: Translate, entries: readonly SceneNumber[]): string | null {
  if (entries.length === 0) return null
  const hasXem = entries.some((entry) => entry.source === 'thexem')
  const hasManual = entries.some((entry) => entry.source === 'manual')
  if (hasXem && hasManual) return t('target.scene.source.mixed')
  if (hasXem) return t('target.scene.source.thexem')
  return t('target.scene.source.manual')
}

function rowSourceLabel(t: Translate, source: SceneNumberSource, unverified: boolean): string {
  if (source === 'thexem') {
    return unverified
      ? t('target.scene.rowSource.thexemEstimated')
      : t('target.scene.rowSource.thexem')
  }
  return t('target.scene.rowSource.manual')
}

/** One row as typed: the numbers stay text until they are saved. */
type Draft = {
  id: string
  episode: string
  season: string
  number: string
  absolute: string
  source: SceneNumberSource
  unverified: boolean
}

type Parsed = { entry: SceneNumber | null; problem: Problem | null }
type Problem = 'number' | 'pair' | 'repeated'

function text(value: number | null): string {
  return value === null ? '' : String(value)
}

/** A whole number, null for an empty field, undefined for anything else. */
function wholeOf(value: string): number | null | undefined {
  const trimmed = value.trim()
  if (trimmed === '') return null
  return /^\d+$/.test(trimmed) ? Number(trimmed) : undefined
}

function seed(entries: readonly SceneNumber[], round: number): readonly Draft[] {
  return entries.map((entry, index) => ({
    absolute: text(entry.absolute),
    episode: entry.episode,
    id: `${round}:${index}`,
    number: text(entry.number),
    season: text(entry.season),
    source: entry.source,
    unverified: entry.unverified,
  }))
}

/** What a row states, or why it cannot be saved; a row with no number states nothing. */
function parse(draft: Draft): Parsed {
  const season = wholeOf(draft.season)
  const number = wholeOf(draft.number)
  const absolute = wholeOf(draft.absolute)
  if (season === undefined || number === undefined || absolute === undefined) {
    return { entry: null, problem: 'number' }
  }
  if ((season === null) !== (number === null)) return { entry: null, problem: 'pair' }
  if (season === null && absolute === null) return { entry: null, problem: null }
  return {
    entry: {
      absolute,
      episode: draft.episode,
      number,
      season,
      source: draft.source,
      unverified: draft.source === 'thexem' ? draft.unverified : false,
    },
    problem: null,
  }
}

function same(left: readonly SceneNumber[], right: readonly SceneNumber[]): boolean {
  return JSON.stringify(left) === JSON.stringify(right)
}

function problemText(t: Translate, problem: Problem): string {
  switch (problem) {
    case 'number':
      return t('target.scene.invalid.number')
    case 'pair':
      return t('target.scene.invalid.pair')
    case 'repeated':
      return t('target.scene.invalid.repeated')
  }
}

function SceneEditor({
  entries,
  items,
  seriesKey,
}: Readonly<{ entries: readonly SceneNumber[]; items: readonly ItemRow[]; seriesKey: string }>) {
  const t = useTranslate()
  const { formatList } = useI18n()
  const canManage = usePermission('library.manage')
  const save = useSaveSceneNumbers()
  const nextId = useRef(0)
  // Removing a row unmounts the focused Remove button; focus moves to the
  // next row, or to Add an episode once none is left, rather than to the page.
  const region = useRef<HTMLDivElement>(null)
  const rowFocus = useHeldRowFocus(region)
  const [seeded, setSeeded] = useState({ entries, round: 0 })
  const [drafts, setDrafts] = useState(() => seed(entries, 0))
  if (seeded.entries !== entries) {
    // A refetch with the same numbering keeps the rows being edited; a
    // changed list (this editor's save, or another's) starts again from it.
    const round = same(seeded.entries, entries) ? seeded.round : seeded.round + 1
    setSeeded({ entries, round })
    if (round !== seeded.round) setDrafts(seed(entries, round))
  }

  const labels = new Map(items.map((item) => [item.key, item.label]))
  const label = (episode: string) => labels.get(episode) ?? episode
  const provenance = sourceSummary(t, entries)

  function described(entry: SceneNumber): string {
    const parts: string[] = []
    if (entry.season !== null && entry.number !== null) {
      parts.push(t('target.scene.read.pair', { number: entry.number, season: entry.season }))
    }
    if (entry.absolute !== null) {
      parts.push(t('target.scene.read.absolute', { number: entry.absolute }))
    }
    return formatList(parts)
  }

  if (!canManage) {
    return entries.length === 0 ? (
      <p className="text-body-sm text-fg-muted">{t('target.scene.empty')}</p>
    ) : (
      <div className="grid gap-2">
        {provenance === null ? null : <p className="text-body-sm text-fg-muted">{provenance}</p>}
        <ul className="grid list-none gap-1 p-0 text-body-sm text-fg">
          {entries.map((entry) => (
            <li className="flex flex-wrap gap-x-2" key={entry.episode}>
              <span>{label(entry.episode)}</span>
              <span className="text-fg-secondary">{described(entry)}</span>
              <span className="text-fg-muted">
                {rowSourceLabel(t, entry.source, entry.unverified)}
              </span>
            </li>
          ))}
        </ul>
      </div>
    )
  }

  const parsed = drafts.map(parse)
  const counted = new Map<string, number>()
  for (const [index, draft] of drafts.entries()) {
    if (parsed[index]?.entry !== null) {
      counted.set(draft.episode, (counted.get(draft.episode) ?? 0) + 1)
    }
  }
  const problems = parsed.map(
    (row, index): Problem | null =>
      row.problem ??
      (row.entry !== null && (counted.get(drafts[index]?.episode ?? '') ?? 0) > 1
        ? 'repeated'
        : null),
  )
  const invalid = problems.some((problem) => problem !== null)
  const next = parsed.flatMap((row) => (row.entry === null ? [] : [row.entry]))
  const order = new Map(items.map((item, index) => [item.key, index]))
  const byEpisode = (left: SceneNumber, right: SceneNumber) =>
    (order.get(left.episode) ?? 0) - (order.get(right.episode) ?? 0)
  const unchanged = same([...next].sort(byEpisode), [...entries].sort(byEpisode))
  const options = items.map((item) => ({ id: item.key, label: item.label }))
  const unused = items.find((item) => !drafts.some((draft) => draft.episode === item.key))

  const heldByEpisode = new Map(entries.map((entry) => [entry.episode, entry]))

  function edit(
    id: string,
    change: Partial<Pick<Draft, 'episode' | 'season' | 'number' | 'absolute'>>,
  ): void {
    setDrafts(
      drafts.map((draft) => {
        if (draft.id !== id) return draft
        const updated = { ...draft, ...change }
        const held = heldByEpisode.get(updated.episode)
        const matchesHeld =
          held !== undefined &&
          updated.season.trim() === text(held.season) &&
          updated.number.trim() === text(held.number) &&
          updated.absolute.trim() === text(held.absolute)
        return {
          ...updated,
          source: matchesHeld ? held.source : 'manual',
          unverified: matchesHeld ? held.unverified : false,
        }
      }),
    )
  }

  return (
    <div className="grid gap-3" ref={region} {...rowFocus}>
      <p className="max-w-prose text-body-sm text-fg-muted">{t('target.scene.hint')}</p>
      {provenance === null ? null : (
        <p className="text-body-sm text-fg-secondary" data-testid="scene-numbers-source">
          {provenance}
        </p>
      )}
      {drafts.length === 0 ? (
        <p className="text-body-sm text-fg-muted">{t('target.scene.empty')}</p>
      ) : (
        <ul className="grid list-none gap-3 p-0" data-testid="scene-numbers">
          {drafts.map((draft, index) => {
            const problem = problems[index] ?? null
            return (
              <li
                className="grid items-start gap-2 sm:grid-cols-[minmax(0,1fr)_6rem_6rem_6rem_auto_auto]"
                data-row-key={draft.id}
                key={draft.id}
              >
                <Select
                  errorMessage={problem === 'repeated' ? problemText(t, problem) : undefined}
                  isDisabled={save.isPending}
                  label={t('target.scene.episode')}
                  onChange={(episode) => edit(draft.id, { episode })}
                  options={options}
                  value={draft.episode}
                />
                <TextField
                  errorMessage={problem === null ? undefined : problemText(t, problem)}
                  inputMode="numeric"
                  isDisabled={save.isPending}
                  isInvalid={problem === 'number' || problem === 'pair'}
                  label={t('target.scene.season')}
                  onChange={(season) => edit(draft.id, { season })}
                  value={draft.season}
                />
                <TextField
                  inputMode="numeric"
                  isDisabled={save.isPending}
                  isInvalid={problem === 'number' || problem === 'pair'}
                  label={t('target.scene.number')}
                  onChange={(number) => edit(draft.id, { number })}
                  value={draft.number}
                />
                <TextField
                  inputMode="numeric"
                  isDisabled={save.isPending}
                  isInvalid={problem === 'number'}
                  label={t('target.scene.absolute')}
                  onChange={(absolute) => edit(draft.id, { absolute })}
                  value={draft.absolute}
                />
                <span className="whitespace-nowrap text-body-sm text-fg-muted sm:mt-7">
                  {rowSourceLabel(t, draft.source, draft.unverified)}
                </span>
                <Button
                  aria-label={t('target.scene.remove.named', { episode: label(draft.episode) })}
                  className="sm:mt-6"
                  isDisabled={save.isPending}
                  onPress={() => setDrafts(drafts.filter((other) => other.id !== draft.id))}
                  variant="ghost"
                >
                  {t('target.scene.remove')}
                </Button>
              </li>
            )
          })}
        </ul>
      )}
      <div className="flex flex-wrap gap-2">
        <Button
          isDisabled={save.isPending || unused === undefined}
          onPress={() => {
            if (unused === undefined) return
            setDrafts([
              ...drafts,
              {
                absolute: '',
                episode: unused.key,
                id: `new:${nextId.current}`,
                number: '',
                season: '',
                source: 'manual',
                unverified: false,
              },
            ])
            nextId.current += 1
          }}
          variant="ghost"
        >
          {t('target.scene.add')}
        </Button>
        <Button
          isDisabled={unchanged || invalid}
          isPending={save.isPending}
          onPress={() => save.mutate({ key: seriesKey, sceneNumbers: next })}
          variant="secondary"
        >
          {t('target.scene.save')}
        </Button>
      </div>
      <WriteState
        error={save.error}
        failedTitle={t('target.scene.failed')}
        isPending={save.isPending}
        onDismiss={() => save.reset()}
        subject={t('target.scene.subject')}
      />
    </div>
  )
}

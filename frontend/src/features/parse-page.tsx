import { useQuery } from '@tanstack/react-query'
import { Fragment, useEffect, useId, useRef, useState, type ReactNode } from 'react'

import type {
  InterpretationResponse,
  ResolutionResponse,
  ResolvedClaimResponse,
} from '../api/generated/types.gen'
import { useResolve, type ResolveMode } from '../api/mutations'
import { libraryQuery, SEARCH_RESULT_LIMIT } from '../api/queries'
import { WriteState } from './write-state'
import { kindLabel, languageLabel } from '../i18n/host-words'
import { useI18n, useTranslate, type Translate } from '../i18n/i18n-context'
import {
  Badge,
  Button,
  ComboBox,
  EmptyState,
  Panel,
  RadioGroup,
  TextField,
  type ComboBoxOption,
  useHeldRowFocus,
} from '../ui'
import { titleWithYear } from './subject'

/** How long the target search waits after a keystroke before asking the host. */
const SCOPE_DEBOUNCE_MS = 200

type NumberFormat = (value: number, options?: Intl.NumberFormatOptions) => string

/**
 * What this host reads out of a name, and what that reading claims.
 *
 * Every automatic decision Solarr makes about a download starts here: the same
 * resolution that decides where a finished file belongs is what this page
 * shows, unmodified. Upstream offers a parse tool that stops at the parse —
 * title, quality, episode numbers — and leaves the operator to guess why a
 * release that looks correct never landed on the series they expected. The
 * parse is the easy half. The half worth showing is the claim: which stored
 * target answered to that reading, and which of its items.
 *
 * So the answer is written as three distinguishable outcomes rather than one
 * table that empties out. Nothing parsed is a dead end. Something parsed and
 * claimed nothing is a library question, not a parsing question. Something
 * parsed and claimed a target names the target and its items. Collapsing the
 * middle case into the first is the specific failure this page exists to avoid.
 *
 * The reading is rendered field by field with no interpretation of its own: the
 * host's words for source and modifier are the host's, and the fields a reader
 * is most likely to misread — a subtitle tag that is a tag and not a yes/no, a
 * pack part where zero means "whole" — are stated in words instead of shown raw.
 */
export function ParsePage() {
  const t = useTranslate()
  const resolve = useResolve()
  const [mode, setMode] = useState<ResolveMode>('name')
  const [input, setInput] = useState('')
  const [targets, setTargets] = useState<readonly string[]>([])
  const answer = resolve.data
  const ready = input.trim().length > 0

  return (
    <Panel description={t('parse.description')} title={t('parse.title')}>
      <form
        className="grid gap-3"
        data-testid="parse-form"
        onSubmit={(event) => {
          event.preventDefault()
          // The field stays focusable while the host answers; Enter
          // again must not ask twice.
          if (resolve.isPending || !ready) return
          resolve.mutate({ input: input.trim(), mode, targets })
        }}
      >
        <RadioGroup
          className="max-w-max"
          isPending={resolve.isPending}
          label={t('parse.mode')}
          onChange={(next) => {
            setMode(next)
            setInput('')
            // An answer to the other mode's question is not this one's.
            resolve.reset()
          }}
          options={[
            { label: t('parse.mode.name'), value: 'name' },
            { label: t('parse.mode.path'), value: 'path' },
          ]}
          value={mode}
        />
        <TextField
          // Keyed by mode and cleared with it: the label and the hint change,
          // and a field that kept its text would leave a path sitting under
          // "Release title".
          description={t(mode === 'path' ? 'parse.input.path.hint' : 'parse.input.name.hint')}
          isReadOnly={resolve.isPending}
          key={mode}
          label={t(mode === 'path' ? 'parse.input.path' : 'parse.input.name')}
          onChange={setInput}
          value={input}
        />
        <TargetScope isDisabled={resolve.isPending} onChange={setTargets} targets={targets} />
        <div>
          <Button isDisabled={!ready} isPending={resolve.isPending} type="submit" variant="primary">
            {t(resolve.isPending ? 'parse.submitting' : 'parse.submit')}
          </Button>
        </div>
        <WriteState
          error={resolve.error}
          failedTitle={t('parse.failed')}
          isPending={resolve.isPending}
          onDismiss={() => resolve.reset()}
          outcome={answer === undefined ? null : <Resolution answer={answer} />}
          subject={t('parse.subject')}
        />
      </form>
    </Panel>
  )
}

/**
 * Which targets the question is narrowed to.
 *
 * Empty is the useful default and says so: "what does my whole library make of
 * this" is the question an operator actually has. Narrowing exists for the
 * opposite case — a release the operator believes belongs to one target and
 * which is not landing there — so each chosen target is listed with its own
 * remove control rather than hidden inside a multi-select summary.
 */
function TargetScope({
  isDisabled,
  onChange,
  targets,
}: Readonly<{
  isDisabled: boolean
  onChange: (targets: readonly string[]) => void
  targets: readonly string[]
}>) {
  const t = useTranslate()
  const [text, setText] = useState('')
  const [term, setTerm] = useState('')
  // Each chosen target's title as the search offered it: the list names what
  // was chosen, with the host's key beside it for the diagnosis.
  const [titles, setTitles] = useState<ReadonlyMap<string, string>>(new Map())
  const listId = useId()
  // Removing a chosen target takes its Remove with it; focus moves to
  // the next one, else the previous, else the search field.
  const region = useRef<HTMLDivElement>(null)
  const held = useHeldRowFocus(region)

  // The typed text and the asked question are two values on purpose: the input
  // stays immediate while the host is asked once the typing settles.
  useEffect(() => {
    const timer = setTimeout(() => setTerm(text.trim()), SCOPE_DEBOUNCE_MS)
    return () => clearTimeout(timer)
  }, [text])

  const search = useQuery({
    ...libraryQuery({ pageSize: SEARCH_RESULT_LIMIT, query: term }),
    enabled: term.length > 0,
  })
  const rows = term.length === 0 ? [] : (search.data?.items ?? [])
  const options: readonly ComboBoxOption<string>[] = rows
    .filter((row) => !targets.includes(row.target))
    .map((row) => ({
      description: kindLabel(t, row.kind),
      id: row.target,
      label: titleWithYear(row.title, row.year),
    }))

  const summary = () => {
    if (term.length === 0) return undefined
    if (search.isError) return t('parse.scope.failed')
    if (search.isPending) return t('parse.scope.pending')
    return t('parse.scope.results', { count: options.length })
  }

  const empty = () => {
    if (search.isError) return t('parse.scope.failed')
    if (term.length > 0 && search.isPending) return t('parse.scope.pending')
    return t('parse.scope.empty')
  }

  return (
    <div className="grid gap-2" ref={region} {...held}>
      <ComboBox
        className="max-w-96"
        data-testid="parse-scope"
        description={t('parse.scope.hint')}
        emptyLabel={empty()}
        inputValue={text}
        isDisabled={isDisabled}
        label={t('parse.scope')}
        onInputChange={setText}
        onSelect={(target) => {
          const chosen = options.find((option) => option.id === target)
          if (chosen !== undefined) setTitles(new Map(titles).set(target, chosen.label))
          setText('')
          setTerm('')
          if (!targets.includes(target)) onChange([...targets, target])
        }}
        options={options}
        placeholder={t('parse.scope.placeholder')}
        resultSummary={summary()}
      />
      {targets.length === 0 ? (
        <p className="text-body-sm text-fg-muted">{t('parse.scope.none')}</p>
      ) : (
        <>
          <p className="text-label text-fg-secondary" id={listId}>
            {t('parse.scope.chosen')}
          </p>
          <ul
            aria-labelledby={listId}
            className="flex list-none flex-wrap gap-2 p-0"
            data-testid="parse-scope-chosen"
          >
            {targets.map((target) => {
              const title = titles.get(target) ?? t('queue.unknownTitle')
              return (
                <li
                  className="flex flex-wrap items-center gap-x-2 gap-y-1"
                  data-row-key={target}
                  key={target}
                >
                  <span className="text-body-sm text-fg">{title}</span>
                  <span
                    className="min-w-0 break-all font-mono text-body-sm text-fg-muted"
                    data-identifiers="allowed"
                  >
                    {target}
                  </span>
                  <Button
                    isDisabled={isDisabled}
                    onPress={() => onChange(targets.filter((chosen) => chosen !== target))}
                    variant="ghost"
                  >
                    {t('parse.scope.remove', { title })}
                  </Button>
                </li>
              )
            })}
          </ul>
        </>
      )}
    </div>
  )
}

/**
 * The host's answer, in the order it is worth reading.
 *
 * The claim comes before the parse. A reader who came here because a download
 * went to the wrong place has one question, and it is not "what resolution did
 * you read"; the readings are underneath, as the evidence for the claim rather
 * than as the headline.
 */
function Resolution({ answer }: Readonly<{ answer: ResolutionResponse }>) {
  const t = useTranslate()
  const parsed = answer.neutral_interpretations.length > 0 || answer.claims.length > 0
  return (
    <div className="grid gap-4" data-testid="parse-answer">
      <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-0.5 text-body-sm">
        <dt className="text-fg-muted">{t('parse.answer.input')}</dt>
        <dd className="min-w-0 break-all font-mono text-fg">{answer.input}</dd>
        <dt className="text-fg-muted">{t('parse.answer.mode')}</dt>
        <dd className="min-w-0 text-fg">
          {t(answer.mode === 'path' ? 'parse.answer.mode.path' : 'parse.answer.mode.name')}
        </dd>
      </dl>
      {parsed ? <Claims claims={answer.claims} /> : <Unparsed />}
      {parsed ? <Readings readings={answer.neutral_interpretations} /> : null}
    </div>
  )
}

/**
 * Nothing was read at all.
 *
 * Stated as its own outcome, because the remedy is different: there is no
 * library to go and check, only the text itself.
 */
function Unparsed() {
  const t = useTranslate()
  return (
    <div data-testid="parse-unparsed">
      <EmptyState description={t('parse.unparsed.description')} title={t('parse.unparsed.title')} />
    </div>
  )
}

/** Which stored targets answered to the reading, and with which items. */
function Claims({ claims }: Readonly<{ claims: readonly ResolvedClaimResponse[] }>) {
  const t = useTranslate()
  const headingId = useId()
  if (claims.length === 0) {
    return (
      <div data-testid="parse-unclaimed">
        <EmptyState
          description={t('parse.claims.none.description')}
          title={t('parse.claims.none.title')}
        />
      </div>
    )
  }
  return (
    <section aria-labelledby={headingId} className="grid gap-2" data-testid="parse-claims">
      <div className="grid gap-0.5">
        <h3 className="text-title text-fg" id={headingId}>
          {t('parse.claims.title')}
        </h3>
        <p className="text-body-sm text-fg-muted">
          {t('parse.claims.count', { count: claims.length })}
        </p>
      </div>
      <ul className="grid list-none gap-3 p-0">
        {claims.map((claim) => (
          <li
            className="grid gap-2 rounded-sm border border-border bg-surface-raised p-panel"
            data-testid={`parse-claim-${claim.target}`}
            key={claim.target}
          >
            {/* A diagnostic page: the host's keys stay beside the titles they
                name, because matching a download to a key is the question
                here. */}
            <dl
              className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-0.5 text-body-sm"
              data-identifiers="allowed"
            >
              <dt className="text-fg-muted">{t('parse.claim.target')}</dt>
              <dd className="grid min-w-0 gap-0.5 text-fg">
                <span>{claim.title}</span>
                <span className="break-all font-mono text-fg-muted">{claim.target}</span>
              </dd>
              <dt className="text-fg-muted">{t('parse.claim.items')}</dt>
              <dd className="min-w-0 text-fg">
                {claim.items.length === 0 ? (
                  t('parse.claim.items.none')
                ) : (
                  <ul className="grid list-none gap-0.5 p-0">
                    {claim.items.map((item, index) => (
                      <li className="grid gap-0.5" key={item}>
                        <span>{claim.item_labels[index] ?? item}</span>
                        <span className="break-all font-mono text-fg-muted">{item}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </dd>
            </dl>
            <Reading heading={t('parse.claim.reading')} reading={claim.interpretation} />
          </li>
        ))}
      </ul>
    </section>
  )
}

/** Every reading the host considered, ranked as it ranks them. */
function Readings({ readings }: Readonly<{ readings: readonly InterpretationResponse[] }>) {
  const t = useTranslate()
  const headingId = useId()
  if (readings.length === 0) return null
  return (
    <section aria-labelledby={headingId} className="grid gap-2" data-testid="parse-readings">
      <div className="grid gap-0.5">
        <h3 className="text-title text-fg" id={headingId}>
          {t('parse.readings.title')}
        </h3>
        <p className="text-body-sm text-fg-muted">
          {t('parse.readings.count', { count: readings.length })}
        </p>
      </div>
      <ul className="grid list-none gap-3 p-0">
        {readings.map((reading, index) => (
          <li
            className="grid gap-2 rounded-sm bg-surface-sunken p-panel"
            key={`${reading.release_title}-${String(index)}`}
          >
            <Reading heading={t('parse.reading.nth', { index: index + 1 })} reading={reading} />
          </li>
        ))}
      </ul>
    </section>
  )
}

/** One reading, field by field, with the host's own values carried through. */
function Reading({
  heading,
  reading,
}: Readonly<{ heading: string; reading: InterpretationResponse }>) {
  const t = useTranslate()
  const { formatNumber } = useI18n()
  const headingId = useId()
  const identity = identityFacts(t, reading, formatNumber)
  const quality = qualityFacts(t, reading, formatNumber)
  const numbering =
    reading.episodes === null ? null : episodeFacts(t, reading.episodes, formatNumber)
  const empty = [...identity, ...quality, ...(numbering ?? [])].filter(
    ([, value]) => value === null,
  )
  return (
    <div aria-labelledby={headingId} className="grid gap-2" role="group">
      <p className="text-label text-fg-secondary" id={headingId}>
        {heading}
      </p>
      <Facts rows={identity} />
      <p className="text-body-sm font-semibold text-fg">{t('parse.quality.title')}</p>
      <Facts rows={quality} />
      <p className="text-body-sm font-semibold text-fg">{t('parse.episodes.title')}</p>
      {/*
        Presence, not media kind: the host returns numbering when it read some
        and null when it did not, and a page that decided for itself which
        readings deserve an episode block would be branching on kind (ADR-0036).
      */}
      {numbering === null ? (
        <p className="text-body-sm text-fg-muted">{t('parse.episodes.none')}</p>
      ) : (
        <Facts rows={numbering} />
      )}
      {/* What the reading did not find is kept, but out of the way of what it did. */}
      {empty.length === 0 ? null : (
        <details className="group text-body-sm">
          <summary className="cursor-default rounded-sm py-1 text-fg-secondary marker:text-fg-muted">
            {t('parse.empty.toggle', { count: empty.length })}
          </summary>
          <dl className="mt-1 grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-0.5">
            {empty.map(([label]) => (
              <Fragment key={label}>
                <dt className="text-fg-muted">{label}</dt>
                <dd className="text-fg-muted">{t('common.none')}</dd>
              </Fragment>
            ))}
          </dl>
        </details>
      )}
    </div>
  )
}

/**
 * A label/value list, laid out so the values line up down the page. A `null`
 * value is a field the reading left empty; those are listed apart, collapsed.
 */
function Facts({ rows }: Readonly<{ rows: readonly (readonly [string, ReactNode | null])[] }>) {
  return (
    <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-0.5 text-body-sm">
      {rows
        .filter(([, value]) => value !== null)
        .map(([label, value]) => (
          <Fragment key={label}>
            <dt className="text-fg-muted">{label}</dt>
            <dd className="min-w-0 break-all text-fg">{value}</dd>
          </Fragment>
        ))}
    </dl>
  )
}

function identityFacts(
  t: Translate,
  reading: InterpretationResponse,
  formatNumber: NumberFormat,
): readonly (readonly [string, ReactNode | null])[] {
  return [
    [t('parse.field.releaseTitle'), reading.release_title],
    [t('parse.field.title'), reading.title],
    [t('parse.field.titleWithoutYear'), reading.title_without_year],
    [t('parse.field.normalizedTitle'), reading.normalized_title],
    [t('parse.field.allTitles'), list(reading.all_titles)],
    [t('parse.field.year'), year(reading.year, formatNumber)],
    [t('parse.field.languages'), list(reading.languages.map(languageLabel))],
    [t('parse.field.releaseGroup'), text(reading.release_group)],
    [t('parse.field.edition'), text(reading.edition)],
    [t('parse.field.releaseHash'), text(reading.release_hash)],
    [t('parse.field.tmdbId'), year(reading.tmdb_id, formatNumber)],
    [t('parse.field.imdbId'), text(reading.imdb_id)],
    // The tag itself, never a yes/no: "KORSUB" and "no hardcoded subtitles"
    // are the two answers, and a boolean would throw away the first one.
    [t('parse.field.hardcodedSubs'), text(reading.hardcoded_subs)],
    [t('parse.field.subtitleLanguages'), list(reading.subtitle_languages.map(languageLabel))],
  ]
}

function qualityFacts(
  t: Translate,
  reading: InterpretationResponse,
  formatNumber: NumberFormat,
): readonly (readonly [string, ReactNode | null])[] {
  const quality = reading.quality
  return [
    [t('parse.field.source'), quality.source],
    [t('parse.field.sourceDetection'), text(quality.source_detection)],
    [t('parse.field.resolution'), formatNumber(quality.resolution, { useGrouping: false })],
    [t('parse.field.resolutionDetection'), text(quality.resolution_detection)],
    [t('parse.field.modifier'), text(quality.modifier)],
    // Version 1, real 0 is every first release: a value, but one that says
    // nothing, so it is left out rather than filed as empty.
    ...(quality.revision.version === 1 && quality.revision.real === 0
      ? []
      : [
          [
            t('parse.field.revision'),
            t('parse.revision', { real: quality.revision.real, version: quality.revision.version }),
          ] as const,
        ]),
    [t('parse.field.flags'), flags([[quality.revision.is_repack, t('parse.flag.repack')]])],
  ]
}

function episodeFacts(
  t: Translate,
  episodes: NonNullable<InterpretationResponse['episodes']>,
  formatNumber: NumberFormat,
): readonly (readonly [string, ReactNode | null])[] {
  return [
    [t('parse.field.seasons'), numbers(episodes.seasons, formatNumber)],
    [t('parse.field.numbers'), numbers(episodes.numbers, formatNumber)],
    [t('parse.field.absoluteNumbers'), numbers(episodes.absolute_numbers, formatNumber)],
    [
      t('parse.field.specialAbsoluteNumbers'),
      numbers(episodes.special_absolute_numbers, formatNumber),
    ],
    [t('parse.field.airDate'), text(episodes.air_date)],
    // Zero is a value here, not a gap: it says the release is the whole pack.
    [t('parse.field.seasonPart'), part(t, episodes.season_part, formatNumber)],
    [t('parse.field.dailyPart'), part(t, episodes.daily_part, formatNumber)],
    [
      t('parse.field.flags'),
      flags([
        [episodes.is_full_season, t('parse.flag.fullSeason')],
        [episodes.is_mini_series, t('parse.flag.miniSeries')],
        [episodes.is_season_title, t('parse.flag.seasonTitle')],
        [episodes.is_season_extra, t('parse.flag.seasonExtra')],
        [episodes.is_special, t('parse.flag.special')],
        [episodes.is_split_episode, t('parse.flag.splitEpisode')],
      ]),
    ],
  ]
}

// Empty is `null`, never a "None" string: Facts files empty fields apart.
function text(value: string | null): string | null {
  return value === null || value.length === 0 ? null : value
}

function list(values: readonly string[]): string | null {
  return values.length === 0 ? null : values.join(', ')
}

function numbers(values: readonly number[], formatNumber: NumberFormat): string | null {
  if (values.length === 0) return null
  return values.map((value) => formatNumber(value, { useGrouping: false })).join(', ')
}

function year(value: number | null, formatNumber: NumberFormat): string | null {
  return value === null ? null : formatNumber(value, { useGrouping: false })
}

/** Zero means the release is not a partial pack, so it is said in words. */
function part(t: Translate, value: number, formatNumber: NumberFormat): string {
  return value === 0 ? t('parse.part.whole') : formatNumber(value, { useGrouping: false })
}

/** The flags that fired, as pills. Colour is never the only signal: each pill
 * carries the flag's own name, and none at all reads as "none". */
function flags(entries: readonly (readonly [boolean, string])[]): ReactNode {
  const set = entries.filter(([on]) => on).map(([, label]) => label)
  if (set.length === 0) return null
  return (
    <span className="flex flex-wrap gap-1">
      {set.map((label) => (
        <Badge key={label} tone="ok">
          {label}
        </Badge>
      ))}
    </span>
  )
}

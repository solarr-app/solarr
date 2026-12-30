import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { useEffect, useRef, useState, type ReactNode } from 'react'

import { candidatePosterUrl } from '../api/artwork'
import { useAddTarget, useStartSearchOperations } from '../api/mutations'
import {
  lastAddedQuery,
  mediaKindsQuery,
  metadataSearchQuery,
  providerInstancesQuery,
  qualityProfilesQuery,
  rootFoldersQuery,
  targetQuery,
  type AddChoices,
  type LastAdded,
} from '../api/queries'
import type {
  AddedTarget,
  MetadataCandidate,
  QualityProfileRow,
  RootFolderRow,
  SearchAnswer,
} from '../api/reads'
import { KindFilter } from './filters'
import { ReadState } from './read-state'
import {
  episodeChoiceLabel,
  episodeChoices,
  kindLabel,
  kindPlural,
  movieStages,
  numberingLabel,
  profileNeededLabel,
  seriesNumberings,
  sourceName,
  stageLabel,
} from '../i18n/host-words'
import { type Translate, useI18n, useTranslate } from '../i18n/i18n-context'
import { useFailureMessage, usePermission } from '../shell/permissions'
import { profilesFor, useShownSearch } from './media-kinds'
import { RoleRefusal } from './role-refusal'
import { rootFolderLabel, titleWithYear } from './subject'
import { usePageViews, useRememberPage } from '../routing/remembered'
import { librarySearchDefaults, type AddSearch } from '../routing/state'
import { missingParts } from './target-parts'
import {
  Badge,
  Button,
  Checkbox,
  EmptyState,
  ErrorState,
  Fact,
  FactLine,
  ModalDialog,
  ModalFooter,
  Panel,
  PendingState,
  Poster,
  RadioGroup,
  Select,
  TextField,
  type SelectOption,
} from '../ui'

export type AddPageProps = {
  search: AddSearch
  onSearch: (next: Partial<AddSearch>) => void
}

/**
 * Unified metadata search and add.
 *
 * One question, both media kinds: the host answers a term with films and series
 * interleaved, and the media kind is a facet of a result rather than a choice
 * made before searching. Choosing a result opens the one form an add needs over
 * the results, filled in with what that kind was last added with, and what
 * happened is said on the result's own row: neither is ever below a list the
 * person would have to scroll past.
 */
export function AddPage({ onSearch, search: asked }: AddPageProps) {
  const search = useShownSearch(asked)
  const t = useTranslate()
  const canManage = usePermission('library.manage')
  // An editor adds titles but cannot fix the settings a search depends on.
  const canConfigure = usePermission('settings.manage')
  const term = search.query ?? ''
  const query = useQuery({
    ...metadataSearchQuery({ kind: search.kind, query: term }),
    enabled: term.length > 0,
  })
  const [chosen, setChosen] = useState<MetadataCandidate | null>(null)
  const [outcomes, setOutcomes] = useState<Readonly<Record<string, AddOutcome>>>({})
  const [focusTarget, setFocusTarget] = useState<{ key: string; question: string } | null>(null)
  const settle = (candidate: MetadataCandidate, outcome: AddOutcome) =>
    setOutcomes((known) => ({ ...known, [candidateKey(candidate)]: outcome }))
  const searchAdded = useSearchAdded()
  const add = useAddTarget()
  // The dialog keeps its name while it closes.
  const [named, setNamed] = useState(chosen)
  if (chosen !== null && chosen !== named) setNamed(chosen)
  const metadataProviders = useQuery(providerInstancesQuery('metadata-provider'))
  // Only a confirmed empty list counts; while the read is pending or failed the
  // search stays available and reports its own failure.
  const metadataMissing =
    metadataProviders.data !== undefined &&
    !metadataProviders.data.some((instance) => instance.enabled)

  // A new question invalidates the previous choice and stale add outcomes/focus:
  // otherwise returning to an added title would steal focus back to its link.
  const question = `${term}\0${search.kind ?? ''}`
  const [seenQuestion, setSeenQuestion] = useState(question)
  if (question !== seenQuestion) {
    setSeenQuestion(question)
    setChosen(null)
    setOutcomes({})
    setFocusTarget(null)
  }

  // Adding is the whole page, and a library write (ADR-0054).
  if (!canManage) return <RoleRefusal title={t('add.title')} />
  return (
    <div className="grid gap-4">
      <Panel description={t('add.description')} title={t('add.title')}>
        {metadataMissing ? (
          // Known before anyone types: say what is missing instead of letting
          // a search fail. Real failures keep their error treatment below.
          <EmptyState
            action={
              canConfigure ? (
                <Link className="text-accent underline" to="/settings/metadata-sources">
                  {t('add.setup.action')}
                </Link>
              ) : undefined
            }
            description={t('add.setup.description')}
            title={t('add.setup.title')}
          />
        ) : (
          <>
            <AddSearchForm
              kind={search.kind}
              onKind={(kind) => onSearch({ kind })}
              onSearch={(next) => onSearch({ query: next })}
              value={search.query}
            />
            {term.length === 0 ? (
              <EmptyState description={t('add.prompt.description')} title={t('add.prompt')} />
            ) : (
              <ReadState
                data={query.data}
                error={query.error}
                isPending={query.isPending}
                onRetry={() => void query.refetch()}
                subject={t('add.pending')}
              >
                {(answer) => (
                  <AddResults
                    answer={answer}
                    filtered={search.kind !== undefined}
                    focusKey={focusTarget?.question === question ? focusTarget.key : null}
                    onChoose={(candidate) => {
                      add.reset()
                      setChosen(candidate)
                    }}
                    onFocused={() => setFocusTarget(null)}
                    outcomes={outcomes}
                    term={term}
                  />
                )}
              </ReadState>
            )}
          </>
        )}
      </Panel>
      <ModalDialog
        isOpen={chosen !== null}
        onOpenChange={(open) => {
          // Its answer is said here: a refusal would otherwise go unseen.
          if (!open && !add.isPending) setChosen(null)
        }}
        title={t('add.confirm', {
          title: named === null ? '' : titleWithYear(named.title, named.year),
        })}
      >
        {chosen === null ? null : (
          <AddForm
            add={add}
            candidate={chosen}
            onAdded={(added, search) => {
              setChosen((current) => (current === chosen ? null : current))
              setFocusTarget({ key: candidateKey(chosen), question })
              if (!added.created || !search) {
                settle(chosen, { kind: added.created ? 'added' : 'already' })
                return
              }
              settle(chosen, { kind: 'starting' })
              void searchAdded(added).then((outcome) => settle(chosen, outcome))
            }}
            onCancel={() => setChosen(null)}
          />
        )}
      </ModalDialog>
    </div>
  )
}

/** What became of one result's add, said on its row. */
type AddOutcome =
  | { kind: 'added' | 'already' | 'starting' | 'searching' | 'nothing' }
  | { kind: 'searchFailed'; error: unknown }

function candidateKey(candidate: MetadataCandidate): string {
  return `${candidate.kind}:${candidate.namespace}:${candidate.id}`
}

/**
 * Search for what a new title lacks, one search per season as its own page
 * does. It runs from the page rather than the dialog, which has closed by then.
 */
export function useSearchAdded(): (added: AddedTarget) => Promise<AddOutcome> {
  const queryClient = useQueryClient()
  const start = useStartSearchOperations()
  return async ({ key, owner }) => {
    try {
      const parts = missingParts(await queryClient.fetchQuery(targetQuery(owner, key)))
      if (parts.length === 0) return { kind: 'nothing' }
      await start.mutateAsync({ key, owner, parts })
      return { kind: 'searching' }
    } catch (error) {
      return { error, kind: 'searchFailed' }
    }
  }
}

/**
 * The term is committed on submit rather than typed into the URL.
 *
 * A metadata search leaves this host and reaches a provider, so a request per
 * keystroke would be both a navigation the back button cannot undo and traffic
 * an operator never asked for.
 */
export function AddSearchForm({
  kind,
  onKind,
  onSearch,
  value,
}: Readonly<{
  kind: string | undefined
  onKind: (kind: string | undefined) => void
  onSearch: (query: string | undefined) => void
  value: string | undefined
}>) {
  const t = useTranslate()
  const [draft, setDraft] = useState(value ?? '')
  const [seen, setSeen] = useState(value ?? '')
  if ((value ?? '') !== seen) {
    setSeen(value ?? '')
    setDraft(value ?? '')
  }
  return (
    <form
      aria-label={t('add.form.label')}
      className="grid items-start gap-3 sm:grid-cols-[minmax(0,32rem)_max-content]"
      onSubmit={(event) => {
        event.preventDefault()
        const trimmed = draft.trim()
        onSearch(trimmed.length > 0 ? trimmed : undefined)
      }}
    >
      {/* The submit joins the field it submits, like the Library search. */}
      <TextField
        action={
          <Button type="submit" variant="primary">
            {t('add.search.submit')}
          </Button>
        }
        className="min-w-0"
        description={t('add.search.hint')}
        label={t('add.search')}
        onChange={setDraft}
        type="search"
        value={draft}
        variant="search"
      />
      <KindFilter onChange={onKind} value={kind} />
    </form>
  )
}

export function AddResults({
  answer,
  filtered,
  focusKey = null,
  onChoose,
  onFocused,
  outcomes = {},
  staysHere = false,
  term,
}: Readonly<{
  answer: SearchAnswer
  /** One kind was asked for by name. */
  filtered: boolean
  focusKey?: string | null
  onChoose: (candidate: MetadataCandidate) => void
  onFocused?: (() => void) | undefined
  outcomes?: Readonly<Record<string, AddOutcome>>
  /** In a step of other work, where a link to a held title would lose it. */
  staysHere?: boolean
  term: string
}>) {
  const { formatList, t } = useI18n()
  const canConfigure = usePermission('settings.manage')
  const hostKinds = useQuery(mediaKindsQuery()).data
  // A kind this host has no source for is one quiet line, unless it was asked
  // for or nothing at all could be searched: then it is why there is no answer.
  const someSearched =
    answer.candidates.length > 0 || (hostKinds?.length ?? 0) > answer.unavailable.length
  const quiet =
    !filtered && someSearched ? answer.unavailable.filter((entry) => entry.noSource) : []
  // One message per distinct reason, naming the kinds it applies to: the same
  // reason arriving once per media kind is one problem, not two.
  const failures = new Map<string, string[]>()
  for (const entry of answer.unavailable) {
    if (quiet.includes(entry)) continue
    failures.set(entry.reason, [...(failures.get(entry.reason) ?? []), kindLabel(t, entry.kind)])
  }
  // Nothing could be asked, so nothing could match. Reporting a search miss
  // beside a configuration failure puts the wrong one in front of a person --
  // and the wrong one is the one they act on.
  const nothingAnswered = failures.size > 0 && answer.candidates.length === 0
  return (
    <>
      {failures.size === 0 ? null : (
        <div className="grid gap-2" role="status">
          {[...failures].map(([reason, kinds]) => (
            <ErrorState
              description={reason}
              key={reason}
              title={t('add.unavailable', { kind: kinds.join(', ') })}
            />
          ))}
          {canConfigure ? (
            <p className="text-body-sm">
              <Link className="text-accent underline" to="/settings/metadata-sources">
                {t('add.unavailable.fix')}
              </Link>
            </p>
          ) : null}
        </div>
      )}
      {quiet.length === 0 ? null : (
        <p className="text-body-sm text-fg-muted" role="status">
          {t('add.noSource', {
            kinds: formatList(quiet.map((entry) => kindPlural(t, entry.kind))),
          })}
          {canConfigure ? (
            <>
              {' '}
              <Link className="text-accent underline" to="/settings/metadata-sources">
                {t('add.noSource.add')}
              </Link>
            </>
          ) : null}
        </p>
      )}
      {nothingAnswered ? null : answer.candidates.length === 0 ? (
        <EmptyState
          description={t('add.noResults.description')}
          title={t('add.noResults', { term })}
        />
      ) : (
        <>
          <p aria-live="polite" className="tabular-nums text-body-sm text-fg-muted">
            {t('add.resultCount', { count: answer.candidates.length })}
          </p>
          <ul className="grid list-none gap-0 p-0" data-testid="add-candidates">
            {answer.candidates.map((candidate) => {
              const key = candidateKey(candidate)
              return (
                <Candidate
                  candidate={candidate}
                  isLinked={!staysHere}
                  key={key}
                  onChoose={onChoose}
                  onFocused={onFocused}
                  outcome={outcomes[key]}
                  shouldFocus={focusKey === key}
                />
              )
            })}
          </ul>
        </>
      )}
    </>
  )
}

function Candidate({
  candidate,
  isLinked,
  onChoose,
  onFocused,
  outcome,
  shouldFocus,
}: Readonly<{
  candidate: MetadataCandidate
  isLinked: boolean
  onChoose: (candidate: MetadataCandidate) => void
  onFocused?: (() => void) | undefined
  outcome: AddOutcome | undefined
  shouldFocus: boolean
}>) {
  const t = useTranslate()
  const title = titleWithYear(candidate.title, candidate.year)
  // An add takes the button that had the focus with it — once, for that add only.
  const opened = useRef<HTMLAnchorElement>(null)
  const focusNow = candidate.held !== null && shouldFocus
  useEffect(() => {
    if (focusNow) {
      opened.current?.focus()
      onFocused?.()
    }
  }, [focusNow, onFocused])
  return (
    <li className="grid min-w-0 grid-cols-[auto_minmax(0,1fr)] items-start gap-3 border-b border-border py-row sm:grid-cols-[auto_minmax(0,1fr)_auto]">
      <Poster
        alt={candidate.title}
        src={candidate.poster ? candidatePosterUrl(candidate.namespace, candidate.id) : null}
        size="sm"
      />
      <div className="grid min-w-0 gap-1 sm:self-baseline">
        <div className="flex flex-wrap items-baseline gap-2">
          <span className="text-title text-fg">{title}</span>
          <Badge>{kindLabel(t, candidate.kind)}</Badge>
          <CandidateExternalLink candidate={candidate} />
          {candidate.held === null ? null : <Badge tone="ok">{t('add.owned')}</Badge>}
        </div>
        <CandidateCredits candidate={candidate} />
        {candidate.overview.length === 0 ? null : (
          <p className="text-body-sm text-fg-secondary">{candidate.overview}</p>
        )}
        {/* Always there, so what fills it is announced. */}
        <div className="empty:absolute" role="status">
          {outcome === undefined ? null : <Outcome outcome={outcome} />}
        </div>
      </div>
      <div className="col-start-2 sm:-my-1.5 sm:col-start-3 sm:row-start-1 sm:self-baseline">
        {candidate.held === null ? (
          <Button
            // The accessible name carries the title, so a screen-reader user moving
            // between rows never hears twenty identical "Add" buttons.
            aria-label={t('add.choose.label', { title })}
            className="w-full sm:w-auto"
            onPress={() => onChoose(candidate)}
            variant="secondary"
          >
            {t('add.choose')}
          </Button>
        ) : !isLinked ? null : (
          <Link
            aria-label={t('add.open.label', { title })}
            ref={opened}
            className="inline-flex min-h-control items-center text-body text-accent underline"
            params={candidate.held}
            search={librarySearchDefaults}
            to="/library/$owner/$key"
          >
            {t('add.open')}
          </Link>
        )}
      </div>
    </li>
  )
}

/** Who wrote and read a recording, and whether it is cut, where the source says. */
export function CandidateCredits({
  candidate,
}: Readonly<{
  candidate: Pick<MetadataCandidate, 'abridged' | 'authors' | 'narrators'>
}>) {
  const { formatList, t } = useI18n()
  const { abridged, authors, narrators } = candidate
  if (authors.length === 0 && narrators.length === 0 && abridged === null) return null
  return (
    <FactLine className="text-body-sm">
      {authors.length === 0 ? null : <Fact>{formatList(authors)}</Fact>}
      {narrators.length === 0 ? null : (
        <Fact>{t('add.narrators', { names: formatList(narrators) })}</Fact>
      )}
      {abridged === null ? null : <Fact>{t(abridged ? 'add.abridged' : 'add.unabridged')}</Fact>}
    </FactLine>
  )
}

/** External catalogue page for a lookup candidate, so a person can check it before adding. */
export function candidateExternalLink(
  candidate: Pick<MetadataCandidate, 'id' | 'kind' | 'namespace'>,
): { href: string; label: string } | null {
  const id = encodeURIComponent(candidate.id)
  const namespace = candidate.namespace.toLowerCase()
  const label = sourceName(namespace)
  switch (namespace) {
    case 'audible': {
      // The id names its marketplace, `co.uk:B002V1OF70`; each is its own site.
      const [region = '', asin = ''] = candidate.id.split(':')
      if (asin === '' || !/^[a-z]+(\.[a-z]+)?$/.test(region)) return null
      return { href: `https://www.audible.${region}/pd/${encodeURIComponent(asin)}`, label }
    }
    case 'imdb':
      return { href: `https://www.imdb.com/title/${id}/`, label }
    case 'tmdb':
      return {
        href: `https://www.themoviedb.org/${candidate.kind === 'movie' ? 'movie' : 'tv'}/${id}`,
        label,
      }
    case 'tvdb':
      return {
        href: `https://thetvdb.com/dereferrer/${candidate.kind === 'movie' ? 'movie' : 'series'}/${id}`,
        label,
      }
    case 'tvmaze':
      return { href: `https://www.tvmaze.com/shows/${id}`, label }
    default:
      return null
  }
}

export function CandidateExternalLink({
  candidate,
}: Readonly<{ candidate: Pick<MetadataCandidate, 'id' | 'kind' | 'namespace'> }>) {
  const link = candidateExternalLink(candidate)
  if (link === null) return null
  return (
    <a
      className="inline-flex items-center gap-0.5 text-label font-medium text-fg-secondary underline decoration-border-strong underline-offset-2 transition-colors hover:text-accent hover:decoration-accent"
      href={link.href}
      rel="noreferrer noopener"
      target="_blank"
    >
      {link.label}
      <span aria-hidden="true">↗</span>
    </a>
  )
}

function Outcome({ outcome }: Readonly<{ outcome: AddOutcome }>): ReactNode {
  const t = useTranslate()
  const failure = useFailureMessage()
  if (outcome.kind === 'searchFailed') {
    return (
      <p className="text-body-sm text-status-attention">
        {t('add.outcome.searchFailed', {
          reason: failure(outcome.error, t('state.error.title')),
        })}
      </p>
    )
  }
  return <p className="text-body-sm text-fg">{t(`add.outcome.${outcome.kind}`)}</p>
}

type AddFormProps = {
  /** Held by the page, so its answer outlives the form. */
  add: ReturnType<typeof useAddTarget>
  candidate: MetadataCandidate
  /** What the host answered, and whether a search was asked for. */
  onAdded: (added: AddedTarget, search: boolean) => void
  onCancel: () => void
  /** Leaves out *Search now*, where what is missing is not to be searched for. */
  withoutSearch?: boolean
}

/** The add, once the host has said where a title can go. */
export function AddForm(props: Readonly<AddFormProps>) {
  const t = useTranslate()
  const canConfigure = usePermission('settings.manage')
  const { kind } = props.candidate
  const folders = useQuery(rootFoldersQuery())
  const profiles = useQuery(qualityProfilesQuery())
  // Which profiles grade this kind, and whether anything searches for it.
  const kinds = useQuery(mediaKindsQuery())
  const remembered = usePageViews().add.kinds[kind]
  // Only a suggestion: an add does not wait for it longer than it takes to
  // fail, nor ask when the reader's own last choice is known.
  const lastAdded = useQuery({ ...lastAddedQuery(kind), enabled: remembered === undefined })
  const suggesting = remembered === undefined && lastAdded.isPending
  return (
    <ReadState
      data={
        folders.data === undefined ||
        profiles.data === undefined ||
        kinds.data === undefined ||
        suggesting
          ? undefined
          : { folders: folders.data, kinds: kinds.data, profiles: profiles.data }
      }
      error={folders.error ?? profiles.error ?? kinds.error}
      isPending={folders.isPending || profiles.isPending || kinds.isPending || suggesting}
      onRetry={() => {
        void folders.refetch()
        void profiles.refetch()
        void kinds.refetch()
      }}
      subject={t('add.destinations.pending')}
    >
      {({ folders: rootFolders, kinds: hostKinds, profiles: allProfiles }) => {
        const host = hostKinds.find((one) => one.presentationKind === kind)
        const qualityProfiles = profilesFor(allProfiles, host?.qualityDomain)
        return rootFolders.length === 0 || qualityProfiles.length === 0 ? (
          <EmptyState
            action={
              canConfigure ? (
                <>
                  {rootFolders.length === 0 ? (
                    <Link className="text-accent underline" to="/settings/media-management">
                      {t('add.unconfigured.rootFolder')}
                    </Link>
                  ) : null}
                  {qualityProfiles.length === 0 ? (
                    <Link className="text-accent underline" to="/settings/profiles">
                      {t('add.unconfigured.profile')}
                    </Link>
                  ) : null}
                </>
              ) : undefined
            }
            description={
              rootFolders.length > 0
                ? profileNeededLabel(t, kind)
                : t(
                    qualityProfiles.length > 0
                      ? 'add.unconfigured.description.rootFolder'
                      : 'add.unconfigured.description',
                  )
            }
            title={t('add.unconfigured')}
          />
        ) : (
          <AddFields
            {...props}
            folders={rootFolders}
            initial={startingChoices(remembered, lastAdded.data, rootFolders, qualityProfiles)}
            profiles={qualityProfiles}
            withoutSearch={props.withoutSearch === true || host?.acquisitionEnabled === false}
          />
        )
      }}
    </ReadState>
  )
}

/** A form's values: every one stated, unlike what an account may remember. */
type Choices = {
  rootFolder: string
  profile: string
  monitor: string
  minimumAvailability: string
  /** One of the host's words, or `suggested` to leave it to the metadata. */
  numbering: string
  search: boolean
}

/**
 * What the form opens with: the reader's last choices for this kind, where they
 * still exist, then where the title of that kind added last is filed.
 */
function startingChoices(
  remembered: AddChoices | undefined,
  lastAdded: LastAdded | null | undefined,
  folders: readonly RootFolderRow[],
  profiles: readonly QualityProfileRow[],
): Choices {
  const folder =
    folders.find((one) => one.path === remembered?.rootFolder) ??
    folders.find((one) => one.path === lastAdded?.rootFolder) ??
    folders[0]
  const profile =
    profiles.find((one) => one.key === remembered?.profile) ??
    profiles.find((one) => one.name === lastAdded?.profileName) ??
    profiles[0]
  return {
    // Radarr's default for a new movie; a series has no such stage (ADR-0060).
    minimumAvailability:
      movieStages.find((stage) => stage === remembered?.minimumAvailability) ?? 'released',
    // About this one title, unlike the rest, so never remembered.
    numbering: SUGGESTED,
    monitor: remembered?.monitor === 'none' ? 'none' : offered(remembered?.monitor),
    profile: profile?.key ?? '',
    rootFolder: folder?.path ?? '',
    search: remembered?.search ?? false,
  }
}

/** Leave the numbering out of the add: the host reads it off the metadata (ADR-0098). */
const SUGGESTED = 'suggested'

/** A choice this client offers; a newer host may have remembered one it does not. */
function offered(monitor: string | null | undefined): string {
  return episodeChoices.find((choice) => choice === monitor) ?? 'all'
}

function AddFields({
  add,
  candidate,
  folders,
  initial,
  onAdded,
  onCancel,
  profiles,
  withoutSearch = false,
}: Readonly<
  AddFormProps & {
    folders: readonly RootFolderRow[]
    initial: Choices
    profiles: readonly QualityProfileRow[]
  }
>) {
  const t = useTranslate()
  const failure = useFailureMessage()
  const remember = useRememberPage('add')
  const [choices, setChoices] = useState(initial)
  const choose = (change: Partial<Choices>) => setChoices((held) => ({ ...held, ...change }))
  const isMovie = candidate.kind === 'movie'
  const isSeries = candidate.kind === 'series'
  const monitored = choices.monitor !== 'none'

  return (
    <form
      className="grid gap-4"
      onSubmit={(event) => {
        event.preventDefault()
        // Add stays focusable while it is out.
        if (add.isPending) return
        // The promise rather than a callback: leaving the form by the address
        // bar drops a callback, and with it the search that was asked for.
        void add
          .mutateAsync({
            candidate,
            monitored,
            profile: choices.profile,
            rootFolder: choices.rootFolder,
            ...(isMovie ? { minimumAvailability: choices.minimumAvailability } : {}),
            ...(isSeries && monitored ? { monitor: choices.monitor } : {}),
            ...(isSeries && choices.numbering !== SUGGESTED
              ? { numbering: choices.numbering }
              : {}),
          })
          .then(
            (added) => {
              const { minimumAvailability, numbering: _oneTitles, ...shared } = choices
              remember(
                {
                  kinds: {
                    [candidate.kind]: {
                      ...shared,
                      minimumAvailability: isMovie ? minimumAvailability : null,
                    },
                  },
                },
                ['kinds'],
              )
              onAdded(added, !withoutSearch && monitored && choices.search)
            },
            // The form shows the refusal from the mutation itself.
            () => undefined,
          )
      }}
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <Select
          isPending={add.isPending}
          label={t('add.rootFolder')}
          onChange={(rootFolder) => choose({ rootFolder })}
          options={folderOptions(t, folders)}
          value={choices.rootFolder}
        />
        <Select
          isPending={add.isPending}
          label={t('add.profile')}
          onChange={(profile) => choose({ profile })}
          options={profileOptions(profiles)}
          value={choices.profile}
        />
        {isSeries ? (
          <Select
            description={t('add.monitor.hint')}
            isPending={add.isPending}
            label={t('add.monitored')}
            onChange={(monitor) => choose({ monitor })}
            options={[
              ...episodeChoices.map((choice) => ({
                id: choice as string,
                label: episodeChoiceLabel(t, choice),
              })),
              { id: 'none', label: t('add.monitor.none') },
            ]}
            value={choices.monitor}
          />
        ) : (
          <RadioGroup
            isPending={add.isPending}
            label={t('add.monitored')}
            onChange={(value) => choose({ monitor: value === 'yes' ? 'all' : 'none' })}
            options={[
              { label: t('add.monitored.yes'), value: 'yes' },
              { label: t('add.monitored.no'), value: 'no' },
            ]}
            value={monitored ? 'yes' : 'no'}
          />
        )}
        {isMovie ? (
          <Select
            isPending={add.isPending}
            label={t('add.minimumAvailability')}
            onChange={(minimumAvailability) => choose({ minimumAvailability })}
            options={movieStages.map((stage) => ({
              id: stage as string,
              label: stageLabel(t, stage),
            }))}
            value={choices.minimumAvailability}
          />
        ) : null}
        {isSeries ? (
          <Select
            description={choices.numbering === SUGGESTED ? t('add.numbering.hint') : undefined}
            isPending={add.isPending}
            label={t('add.numbering')}
            onChange={(numbering) => choose({ numbering })}
            options={[
              { id: SUGGESTED, label: t('add.numbering.suggested') },
              ...seriesNumberings.map((numbering) => ({
                id: numbering,
                label: numberingLabel(t, numbering),
              })),
            ]}
            value={choices.numbering}
          />
        ) : null}
      </div>
      {monitored && !withoutSearch ? (
        <Checkbox
          isSelected={choices.search}
          label={t(isSeries ? 'add.search.now.series' : 'add.search.now')}
          onChange={(search) => choose({ search })}
        />
      ) : null}
      <ModalFooter
        status={
          add.isPending ? (
            <PendingState subject={t('add.submitting.subject')} />
          ) : add.error === null ? null : (
            <ErrorState
              description={failure(add.error, t('add.failed'))}
              onRetry={() => add.reset()}
              retryLabel={t('add.dismiss')}
              title={t('add.failed')}
            />
          )
        }
      >
        <Button isPending={add.isPending} type="submit" variant="primary">
          {t(add.isPending ? 'add.submitting' : 'add.submit')}
        </Button>
        <Button isDisabled={add.isPending} onPress={onCancel} variant="ghost">
          {t('add.cancel')}
        </Button>
      </ModalFooter>
    </form>
  )
}

function folderOptions(t: Translate, folders: readonly RootFolderRow[]): SelectOption<string>[] {
  return folders.map((folder) => ({ id: folder.path, label: rootFolderLabel(t, folder) }))
}

function profileOptions(profiles: readonly QualityProfileRow[]): SelectOption<string>[] {
  return profiles.map((profile) => ({ id: profile.key, label: profile.name }))
}

import { useQuery } from '@tanstack/react-query'
import { useEffect, useLayoutEffect, useRef, useState } from 'react'

import { mediaKindsQuery } from '../api/queries'
import type {
  CustomFormatRow,
  MediaKindRow,
  QualityDefinitionRow,
  QualityProfileRow,
} from '../api/reads'
import { useRemoveQualityProfile, useSaveQualityProfile } from '../api/mutations'
import { useShownDefinitions, useShownFormats, useShownProfiles } from './media-kinds'
import { profileStarts, startTerms } from './profile-starts'
import { ReadState } from './read-state'
import { comparableName } from './subject'
import { WriteState } from './write-state'
import { domainProfilesTitle, qualityDomainLabel } from '../i18n/host-words'
import { useTranslate, type Translate } from '../i18n/i18n-context'
import { usePermission } from '../shell/permissions'
import {
  Button,
  Checkbox,
  type Column,
  ConfirmAction,
  DataTable,
  Disclosure,
  EmptyState,
  Fact,
  FactLine,
  Icon,
  MenuButton,
  type MenuAction,
  ModalDialog,
  ModalFooter,
  ReorderItem,
  ReorderList,
  RowActions,
  Select,
  type SelectOption,
  TextField,
  useHeldRowFocus,
} from '../ui'
import { SettingsListSection } from './settings-layout'

/**
 * The profiles releases are graded against, and the fixed vocabulary they are
 * built from.
 *
 * Both live on one page because a profile is unreadable without the definition
 * list beside it: "webdl-1080p" is a host word, and a person deciding whether
 * to accept it needs to see what this host means by it.
 */
export function ProfilesPage() {
  const t = useTranslate()
  const profiles = useShownProfiles()
  const definitions = useShownDefinitions()
  const formats = useShownFormats()
  // Which quality domain each media kind, and so each custom format, is graded in.
  const kinds = useQuery(mediaKindsQuery())
  const canManage = usePermission('settings.manage')
  // `null` is "no editor open". Otherwise `profile` is the row being replaced
  // — `null` for a create — and `source` is the row a clone copies its terms
  // from. One piece of state, so a create cannot be open behind an edit.
  const [editing, setEditing] = useState<Editing | null>(null)
  const region = useRef<HTMLDivElement>(null)
  const held = useHeldRowFocus(region)

  const loaded =
    profiles.data === undefined ||
    definitions.data === undefined ||
    formats.data === undefined ||
    kinds.data === undefined
      ? undefined
      : {
          definitions: definitions.data,
          formats: formats.data,
          hiddenFormats: formats.hiddenKeys,
          kinds: kinds.data,
          profiles: profiles.data,
        }
  const domains = loaded === undefined ? [] : domainsOf(loaded.definitions)
  const isGrouped = domains.length > 1

  return (
    <div className="grid min-w-0 gap-6">
      <div className="contents" ref={region} {...held}>
        {isGrouped && loaded !== undefined ? (
          <>
            <p className="max-w-prose text-body-sm text-pretty text-fg-muted">
              {t('profiles.description')}
            </p>
            <Profiles {...loaded} canManage={canManage} editing={editing} onEdit={setEditing} />
          </>
        ) : (
          <SettingsListSection
            actions={
              canManage && loaded !== undefined ? (
                <Button
                  onPress={() => setEditing({ profile: null, source: null, start: null })}
                  variant="primary"
                >
                  {t('profiles.add')}
                </Button>
              ) : undefined
            }
            description={t('profiles.description')}
            title={t('profiles.title')}
            titleHidden
          >
            <ReadState
              data={loaded}
              error={profiles.error ?? definitions.error ?? formats.error ?? kinds.error}
              isPending={
                profiles.isPending || definitions.isPending || formats.isPending || kinds.isPending
              }
              onRetry={() => {
                void profiles.refetch()
                void definitions.refetch()
                void formats.refetch()
                void kinds.refetch()
              }}
              subject={t('profiles.pending')}
            >
              {(ready) => (
                <Profiles {...ready} canManage={canManage} editing={editing} onEdit={setEditing} />
              )}
            </ReadState>
          </SettingsListSection>
        )}
      </div>
      <Disclosure
        hint={t('profiles.definitions.description')}
        label={t('profiles.definitions.title')}
      >
        <ReadState
          data={definitions.data}
          error={definitions.error}
          isPending={definitions.isPending}
          onRetry={() => void definitions.refetch()}
          subject={t('profiles.definitions.pending')}
        >
          {(rows) => (
            <div className="grid gap-4">
              {domainsOf(rows).map((domain) => (
                <Definitions
                  caption={
                    domainsOf(rows).length > 1
                      ? t('profiles.definitions.caption.domain', {
                          domain: qualityDomainLabel(t, domain),
                        })
                      : t('profiles.definitions.caption')
                  }
                  definitions={definitionsForDomain(rows, domain)}
                  key={domain}
                />
              ))}
            </div>
          )}
        </ReadState>
      </Disclosure>
    </div>
  )
}

type Loaded = {
  profiles: readonly QualityProfileRow[]
  definitions: readonly QualityDefinitionRow[]
  formats: readonly CustomFormatRow[]
  /** Keys of the formats not shown, whose stored scores are not counted. */
  hiddenFormats: ReadonlySet<string>
  kinds: readonly MediaKindRow[]
}

/** The quality domains the host has definitions for, in its order. */
function domainsOf(definitions: readonly QualityDefinitionRow[]): readonly string[] {
  return [...new Set(definitions.map((definition) => definition.domain))]
}

/** The formats that judge releases of any media kind graded in the domain. */
function formatsForDomain(
  formats: readonly CustomFormatRow[],
  kinds: readonly MediaKindRow[],
  domain: string,
): readonly CustomFormatRow[] {
  const graded = new Set(
    kinds.filter((kind) => kind.qualityDomain === domain).map((kind) => kind.id),
  )
  return formats.filter((format) => format.mediaKinds.some((kind) => graded.has(kind)))
}

function definitionsForDomain(
  definitions: readonly QualityDefinitionRow[],
  domain: string,
): readonly QualityDefinitionRow[] {
  return definitions.filter((definition) => definition.domain === domain)
}

function profilesForDomain(
  profiles: readonly QualityProfileRow[],
  domain: string,
): readonly QualityProfileRow[] {
  return profiles.filter((profile) => profile.domain === domain)
}

function Profiles({
  canManage,
  definitions,
  editing,
  formats,
  hiddenFormats,
  kinds,
  onEdit: setEditing,
  profiles,
}: Readonly<
  Loaded & {
    canManage: boolean
    editing: Editing | null
    onEdit: (editing: Editing | null) => void
  }
>) {
  const t = useTranslate()
  const remove = useRemoveQualityProfile()
  // The removed profile's name, kept for the receipt after the list forgets it.
  const [removedName, setRemovedName] = useState('')
  // Choosing a starting point again resets the form as much as another one does.
  const [starts, setStarts] = useState(0)
  const domains = domainsOf(definitions)
  const firstDomain = domains[0] ?? ''
  const activeDomain =
    editing?.profile?.domain ??
    editing?.source?.domain ??
    editing?.start?.domain ??
    editing?.domain ??
    firstDomain

  const renderProfilesList = (
    rows: readonly QualityProfileRow[],
    domain: string,
    listLabel: string,
  ) =>
    rows.length === 0 ? (
      <EmptyState
        action={
          canManage ? (
            <StartingPoints
              definitions={definitionsForDomain(definitions, domain)}
              domain={domain}
              onChoose={(start) => setEditing({ profile: null, source: null, start })}
            />
          ) : undefined
        }
        description={t('profiles.empty.description')}
        title={t('profiles.empty')}
      />
    ) : (
      <ul
        aria-label={listLabel}
        className="grid list-none gap-3 p-0 md:grid-cols-2 2xl:grid-cols-3"
      >
        {rows.map((row) => (
          <ProfileCard
            hiddenFormats={hiddenFormats}
            actions={
              canManage ? (
                <ProfileActions
                  isRemoving={remove.isPending && remove.variables === row.key}
                  onClone={() => setEditing({ profile: null, source: row, start: null })}
                  onEdit={() => setEditing({ profile: row, source: null, start: null })}
                  onRemove={() => {
                    setRemovedName(row.name)
                    remove.mutate(row.key)
                  }}
                  row={row}
                />
              ) : null
            }
            definitions={definitionsForDomain(definitions, row.domain)}
            // Each card sits inside its domain's panel when multiple domains are shown.
            domain={null}
            key={row.key}
            row={row}
          />
        ))}
      </ul>
    )

  return (
    <>
      {domains.length > 1
        ? domains.map((domain) => {
            const title = domainProfilesTitle(t, domain)
            return (
              <SettingsListSection
                actions={
                  canManage ? (
                    <Button
                      aria-label={t('profiles.add.domain', {
                        domain: qualityDomainLabel(t, domain),
                      })}
                      onPress={() =>
                        setEditing({ domain, profile: null, source: null, start: null })
                      }
                      variant="primary"
                    >
                      {t('profiles.add')}
                    </Button>
                  ) : undefined
                }
                key={domain}
                title={title}
              >
                {renderProfilesList(profilesForDomain(profiles, domain), domain, title)}
              </SettingsListSection>
            )
          })
        : renderProfilesList(profiles, firstDomain, t('profiles.caption'))}
      <WriteState
        error={remove.error}
        about={removedName}
        failedTitle={t('profiles.remove.failed')}
        floating
        isPending={remove.isPending}
        onDismiss={() => remove.reset()}
        outcome={
          remove.data === undefined ? null : <p>{t('profiles.removed', { name: removedName })}</p>
        }
        subject={t('profiles.remove.subject')}
      />
      {editing === null ? null : (
        <ModalDialog
          description={t('profiles.description')}
          isOpen
          onOpenChange={(open) => {
            if (!open) setEditing(null)
          }}
          size="lg"
          title={editorHeading(t, editing.profile, editing.source)}
        >
          <div className="grid gap-6">
            {editing.profile === null && editing.source === null ? (
              <EditorSection hint={t('profiles.start.hint')} isFirst title={t('profiles.start')}>
                {domains.length > 1 ? (
                  <Select
                    className="max-w-md"
                    label={t('profiles.domain')}
                    onChange={(domain) =>
                      setEditing({ domain, profile: null, source: null, start: null })
                    }
                    options={domains.map((domain) => ({
                      id: domain,
                      label: qualityDomainLabel(t, domain),
                    }))}
                    value={activeDomain}
                  />
                ) : null}
                <div className="flex flex-wrap gap-2">
                  <StartingPoints
                    chosen={editing.start?.name}
                    definitions={definitionsForDomain(definitions, activeDomain)}
                    domain={activeDomain}
                    onChoose={(start) => {
                      setStarts((count) => count + 1)
                      setEditing({ profile: null, source: null, start })
                    }}
                  />
                </div>
              </EditorSection>
            ) : domains.length > 1 ? (
              <p className="text-body-sm text-fg-secondary">
                {t('profiles.domain.is', { domain: qualityDomainLabel(t, activeDomain) })}
              </p>
            ) : null}
            <ProfileEditor
              definitions={definitionsForDomain(definitions, activeDomain)}
              domain={activeDomain}
              formats={formatsForDomain(formats, kinds, activeDomain)}
              // A starting point replaces everything the form holds.
              key={starts}
              onDone={() => setEditing(null)}
              profile={editing.profile}
              profiles={profiles}
              source={editing.source}
              start={editing.start}
            />
          </div>
        </ModalDialog>
      )}
    </>
  )
}

/** The ready-made beginnings of a new profile, one button each. */
function StartingPoints({
  chosen,
  definitions,
  domain,
  onChoose,
}: Readonly<{
  chosen?: string | undefined
  domain: string
  definitions: readonly QualityDefinitionRow[]
  onChoose: (start: QualityProfileRow) => void
}>) {
  const t = useTranslate()
  return profileStarts
    .filter((start) => start.domain === domain)
    .map((start) => {
      const terms = startTerms(start, t(start.label), definitions)
      return terms.groups.length === 0 ? null : (
        <Button
          isSelected={chosen === undefined ? undefined : chosen === terms.name}
          key={start.id}
          onPress={() => onChoose(terms)}
        >
          {terms.name}
        </Button>
      )
    })
}

/**
 * One profile, read the way a person asks about it: what does it take, where
 * does it stop, and does it care about custom formats.
 *
 * The qualities read best first, as chips, because "which of these would I
 * rather have" is the question a ranking answers and the top of a list is
 * where a reader looks for the answer. The quality upgrading stops at is
 * marked on its chip and also stated in words below, so the mark is never the
 * only signal.
 */
function ProfileCard({
  actions,
  definitions,
  domain,
  hiddenFormats,
  row,
}: Readonly<{
  actions: React.ReactNode
  definitions: readonly QualityDefinitionRow[]
  domain: string | null
  hiddenFormats: ReadonlySet<string>
  row: QualityProfileRow
}>) {
  const t = useTranslate()
  // The score of a hidden format stays stored, and is not counted here.
  const scored = Object.entries(row.formatScores).filter(
    ([key, score]) => score !== 0 && !hiddenFormats.has(key),
  ).length
  const best = [...row.groups].reverse()
  return (
    <li
      className="grid min-w-0 content-start gap-3 rounded-md border border-border bg-surface-raised p-4"
      data-row-key={row.key}
      data-testid={`profile-${row.key}`}
    >
      <div className="flex min-w-0 items-baseline justify-between gap-2">
        <h3 className="min-w-0 break-words text-title text-fg">{row.name}</h3>
        <div className="-my-1.5 -me-2" data-row-actions>
          {actions}
        </div>
      </div>
      {best.length === 0 ? (
        <p className="text-body-sm text-fg-muted">{t('profiles.qualities.none')}</p>
      ) : (
        <ul
          aria-label={t('profiles.card.qualities', { name: row.name })}
          className="flex list-none flex-wrap gap-1.5 p-0"
        >
          {best.map((group) => {
            const isCutoff = row.upgradeAllowed && row.cutoff !== null && group.includes(row.cutoff)
            return (
              <li
                className={[
                  'inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-body-sm',
                  isCutoff
                    ? 'border-accent bg-accent-surface font-medium text-accent'
                    : 'border-border-strong text-fg-secondary',
                ].join(' ')}
                key={group.join('|')}
              >
                {entryLabel(group, definitions)}
                {isCutoff ? <span className="sr-only">{t('profiles.card.cutoff')}</span> : null}
              </li>
            )
          })}
        </ul>
      )}
      <FactLine>
        {domain === null ? null : <Fact>{qualityDomainLabel(t, domain)}</Fact>}
        <Fact>
          {!row.upgradeAllowed
            ? t('profiles.upgrades.off')
            : row.cutoff === null
              ? t('profiles.cutoff.none')
              : t('profiles.card.upgradesUntil', { name: definitionName(row.cutoff, definitions) })}
        </Fact>
        <Fact>
          {scored === 0 ? t('profiles.scores.none') : t('profiles.scores.count', { count: scored })}
        </Fact>
        {row.minFormatScore === 0 ? null : (
          <Fact>{t('profiles.card.minScore', { score: row.minFormatScore })}</Fact>
        )}
      </FactLine>
    </li>
  )
}

/**
 * One rank entry, named by what is in it.
 *
 * A group has no name of its own — `QualityGroup` (`solarr/quality.py`) carries
 * only its definition ids, and a name would be presentation the host does not
 * store. So an entry is called after its members: "WEBDL-1080p / WEBRip-1080p"
 * is both what the group is and the only honest thing to call it.
 */
function entryLabel(
  group: readonly string[],
  definitions: readonly QualityDefinitionRow[],
): string {
  return group.map((id) => definitionName(id, definitions)).join(' / ')
}

function definitionName(id: string, definitions: readonly QualityDefinitionRow[]): string {
  return definitions.find((entry) => entry.id === id)?.name ?? id
}

/**
 * What the editor is open on: the row being replaced, the row a clone copies,
 * or the ready-made terms a new profile begins from. At most one is set.
 */
type Editing = {
  profile: QualityProfileRow | null
  source: QualityProfileRow | null
  start: QualityProfileRow | null
  /** The type chosen for a new profile; a row or starting point brings its own. */
  domain?: string
}

type EditorProps = Omit<Editing, 'domain'> & {
  domain: string
  definitions: readonly QualityDefinitionRow[]
  formats: readonly CustomFormatRow[]
  profiles: readonly QualityProfileRow[]
  onDone: () => void
}

/**
 * One profile's terms, in the order a person decides them: what it is called,
 * which qualities it takes and in what preference, whether it upgrades and to
 * where, and what custom formats are worth to it.
 *
 * Only a name is asked for. The host derives the key a create is stored under
 * and keeps it through every rename, so the identity a title's assignment
 * points at never has to be chosen or typed.
 *
 * Groups are edited here rather than only carried through: a rank entry can
 * hold several definitions treated as equal, and this editor creates, splits,
 * merges and ungroups them in the same list that decides what is accepted at
 * all. That is the substantive gap §0 named — a TRaSH-style profile
 * (WEB 1080p = WEBDL + WEBRip) could previously be imported but not authored.
 *
 * Everything the profile is made of comes from `seed`: the row being replaced
 * for an edit, the row being copied for a clone, a starting point or nothing
 * for a create. Only
 * `profile` decides whether the save is a PUT, so a clone opens carrying the
 * source's terms and none of its identity.
 */
function ProfileEditor({
  definitions,
  domain,
  formats,
  onDone,
  profile,
  profiles,
  source,
  start,
}: EditorProps) {
  const t = useTranslate()
  const save = useSaveQualityProfile()
  const seed = profile ?? source ?? start
  const [name, setName] = useState(
    profile?.name ??
      (source === null ? (start?.name ?? '') : t('profiles.clone.name', { name: source.name })),
  )
  const [groups, setGroups] = useState<readonly (readonly string[])[]>(seed?.groups ?? [])
  // The empty value is "nobody has said yet", which only a new profile can be
  // in: a stored profile arrives wearing whatever cutoff it was saved with,
  // upgrades on or off, because dropping it would rewrite the host's answer on
  // a save that changed nothing else.
  const [cutoff, setCutoff] = useState<string>(initialCutoff(seed))
  const [upgradeAllowed, setUpgradeAllowed] = useState(seed?.upgradeAllowed ?? true)
  // Whether the cutoff on screen is a decision or an inheritance. A profile
  // saved with upgrades off carries whatever cutoff it was stored with, which
  // for an imported profile is routinely the worst quality it accepts; nobody
  // chose it as a stopping point, because with upgrades off there is nothing
  // to stop. Turning upgrades on makes it one, so it has to be chosen then.
  // A clone inherits the same way, because it inherits the same stale value.
  const [inherited, setInherited] = useState(seed !== null && !seed.upgradeAllowed)
  const [cutoffRefusal, setCutoffRefusal] = useState(false)
  const [nameRefusal, setNameRefusal] = useState<string | null>(null)
  // Each refused save moves focus to the first field it names, so the reason
  // is heard where it is fixed rather than left on Save.
  const [refused, setRefused] = useState(0)
  useEffect(() => {
    if (refused > 0) editor.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus()
  }, [refused])
  const [minFormatScore, setMinFormatScore] = useState(String(seed?.minFormatScore ?? 0))
  const [cutoffFormatScore, setCutoffFormatScore] = useState(String(seed?.cutoffFormatScore ?? 0))
  const [minUpgradeFormatScore, setMinUpgradeFormatScore] = useState(
    String(seed?.minUpgradeFormatScore ?? 1),
  )
  const [formatScores, setFormatScores] = useState<Readonly<Record<string, number>>>(
    seed?.formatScores ?? {},
  )
  // What the last reorder or regrouping did, for the live region. A drag
  // reports nothing on its own and a menu choice reports only that it was
  // chosen, so the outcome is stated here for every route.
  const [announcement, setAnnouncement] = useState('')
  // Whether the cutoff was returned to unchosen because the quality it named
  // stopped being accepted, which is a different thing from never having
  // picked one and is worth saying out loud.
  const [cutoffDropped, setCutoffDropped] = useState(false)
  // Another type has other qualities and formats: what was chosen among them
  // goes, and so does a starting point's name. What was typed stays.
  const [graded, setGraded] = useState(domain)
  const [startName] = useState(start?.name)
  if (graded !== domain) {
    setGraded(domain)
    setGroups([])
    setCutoff('')
    setInherited(false)
    setCutoffDropped(false)
    setCutoffRefusal(false)
    setFormatScores({})
    setAnnouncement('')
    if (name === startName) setName('')
  }
  // Ticking a quality moves it between the ranked list and the other
  // qualities, so the checkbox a keyboard pressed is gone after the press.
  // Focus follows the quality to its checkbox in the other list, where Space
  // undoes the change, instead of falling back to the dialog. A pointer press
  // moves it without scrolling, so a click never jumps the page.
  const editor = useRef<HTMLFormElement | null>(null)
  const followFocus = useRef<{ id: string; scroll: boolean } | null>(null)
  const [othersExpanded, setOthersExpanded] = useState(groups.length === 0)
  const follow = (id: string) => {
    followFocus.current = { id, scroll: keyboardFocused() }
  }
  useLayoutEffect(() => {
    const target = followFocus.current
    if (target === null) return
    followFocus.current = null
    editor.current
      ?.querySelector<HTMLInputElement>(`[data-quality-toggle="${CSS.escape(target.id)}"] input`)
      ?.focus({ preventScroll: !target.scroll })
  }, [groups])

  const chosen = new Set(groups.flat())
  // Best first, as the list on screen reads; `groups` stays worst first, as
  // the host stores it, and `rank` converts between the two.
  const others = definitions.filter((definition) => !chosen.has(definition.id)).reverse()
  const rank = (shown: number) => groups.length - 1 - shown

  /**
   * Rank changes only, so the cutoff cannot become unreachable and the
   * announcement is the whole outcome. Positions are as shown, best first.
   */
  const reorder = (from: number, to: number) => {
    const moving = groups[rank(from)]
    if (moving === undefined || to < 0 || to >= groups.length || from === to) return
    const next = move(groups, rank(from), rank(to))
    setGroups(next)
    setAnnouncement(
      t('profiles.qualities.moved', {
        name: entryLabel(moving, definitions),
        position: to + 1,
        total: next.length,
      }),
    )
  }

  /**
   * Membership changes, which can strand the cutoff.
   *
   * A cutoff naming a quality the profile no longer accepts is not a decision
   * any more — it is the same stale value L9 was filed about, arrived at by a
   * different route. So it returns to unchosen, and with upgrades on the save
   * refuses until somebody picks again.
   */
  const applyGroups = (next: readonly (readonly string[])[], said: string) => {
    setGroups(next)
    setAnnouncement(said)
    if (cutoff !== '' && cutoff !== NO_CUTOFF && !next.flat().includes(cutoff)) {
      setCutoff('')
      setInherited(false)
      setCutoffDropped(true)
    }
  }

  return (
    <form
      className="grid gap-6"
      ref={editor}
      onSubmit={(event) => {
        event.preventDefault()
        // The submit stays focusable while a save is out; Enter in a
        // field must not send a second one.
        if (save.isPending) return
        const refusal = nameProblem(t, name, profile, profiles)
        setNameRefusal(refusal)
        if (upgradeAllowed && cutoff === '') setCutoffRefusal(true)
        if (refusal !== null || (upgradeAllowed && cutoff === '')) {
          setRefused((count) => count + 1)
          return
        }
        setCutoffRefusal(false)
        save.mutate(
          {
            cutoff: cutoff === '' || cutoff === NO_CUTOFF ? null : cutoff,
            cutoffFormatScore: whole(cutoffFormatScore),
            domain,
            existing: profile !== null,
            formatScores,
            groups,
            key: profile?.key ?? '',
            language: profile?.language ?? null,
            minFormatScore: whole(minFormatScore),
            minUpgradeFormatScore: whole(minUpgradeFormatScore),
            name: name.trim(),
            upgradeAllowed,
          },
          { onSuccess: () => onDone() },
        )
      }}
    >
      <TextField
        errorMessage={nameRefusal ?? undefined}
        isInvalid={nameRefusal !== null}
        isRequired
        label={t('profiles.name')}
        onChange={(value) => {
          setName(value)
          setNameRefusal(null)
        }}
        validationBehavior="aria"
        value={name}
      />

      <EditorSection hint={t('profiles.qualities.hint')} title={t('profiles.qualities')}>
        {groups.length === 0 ? (
          <p className="rounded-sm border border-dashed border-border-strong px-3 py-2 text-body-sm text-fg-muted">
            {t('profiles.qualities.empty')}
          </p>
        ) : (
          <ReorderList
            className="grid list-none gap-1 p-0"
            data-testid="profile-qualities"
            onReorder={reorder}
          >
            {[...groups].reverse().map((group, shown) => {
              const index = rank(shown)
              const label = entryLabel(group, definitions)
              return (
                <RankEntry
                  above={shown === 0 ? null : entryLabel(groups[index + 1] ?? [], definitions)}
                  below={
                    shown === groups.length - 1
                      ? null
                      : entryLabel(groups[index - 1] ?? [], definitions)
                  }
                  cutoff={upgradeAllowed ? cutoff : ''}
                  definitions={definitions}
                  group={group}
                  // The first member survives a merge into this entry and most
                  // splits, so the entry (and keyboard focus in it) stays put.
                  key={group[0]}
                  onDrop={() => {
                    if (group[0] !== undefined) follow(group[0])
                    setOthersExpanded(true)
                    applyGroups(
                      groups.filter((_entry, position) => position !== index),
                      t('profiles.qualities.dropped', { name: label }),
                    )
                  }}
                  onDropQuality={(id) => {
                    // The member's menu goes with it, so focus follows it too.
                    follow(id)
                    setOthersExpanded(true)
                    applyGroups(
                      dropQuality(groups, index, id),
                      t('profiles.qualities.dropped', { name: definitionName(id, definitions) }),
                    )
                  }}
                  onMerge={(direction) => {
                    const target = direction === 'above' ? index + 1 : index - 1
                    applyGroups(
                      mergeInto(groups, index, target),
                      t('profiles.qualities.merged', {
                        name: label,
                        other: entryLabel(groups[target] ?? [], definitions),
                      }),
                    )
                  }}
                  onMove={(to) => reorder(shown, to)}
                  onSplit={(id) =>
                    applyGroups(
                      splitOut(groups, index, id),
                      t('profiles.qualities.split.done', {
                        name: definitionName(id, definitions),
                      }),
                    )
                  }
                  onUngroup={() =>
                    applyGroups(
                      ungroup(groups, index),
                      t('profiles.qualities.ungrouped', { name: label }),
                    )
                  }
                  shown={shown}
                  total={groups.length}
                />
              )
            })}
          </ReorderList>
        )}
        {/*
          Reordering by pointer is a drag; reordering by keyboard is the entry's
          Move up and Move down actions, which are the accessible path and not a
          fallback. A drag announces nothing on its own, so every route reports
          the result here.
        */}
        <p aria-live="polite" className="sr-only" data-testid="profile-qualities-announcement">
          {announcement}
        </p>
        {others.length === 0 ? null : (
          <Disclosure
            data-testid="profile-qualities-other"
            hint={t('profiles.qualities.other.hint', { count: others.length })}
            isExpanded={othersExpanded}
            label={t('profiles.qualities.other')}
            onExpandedChange={setOthersExpanded}
          >
            <ul className="grid list-none gap-x-4 gap-y-1 p-0 sm:grid-cols-2 lg:grid-cols-3">
              {others.map((definition) => (
                <li data-quality-toggle={definition.id} key={definition.id}>
                  <Checkbox
                    isSelected={false}
                    label={definition.name}
                    onChange={() => {
                      follow(definition.id)
                      applyGroups(
                        allow(groups, definition.id, definitions),
                        t('profiles.qualities.allowed', { name: definition.name }),
                      )
                    }}
                  />
                </li>
              ))}
            </ul>
          </Disclosure>
        )}
      </EditorSection>

      <EditorSection hint={t('profiles.upgrades.hint')} title={t('profiles.upgrades')}>
        <Checkbox
          isSelected={upgradeAllowed}
          label={t('profiles.upgradeAllowed')}
          onChange={(allowed) => {
            setUpgradeAllowed(allowed)
            // Turning upgrades on is not itself a cutoff decision: an
            // inherited cutoff goes back to unchosen so the save refuses until
            // somebody picks one, rather than silently committing the profile
            // to stop at a quality nobody named.
            if (allowed && inherited) {
              setCutoff('')
              setInherited(false)
            }
            if (!allowed) {
              setCutoffRefusal(false)
              // Turning upgrades back off restores what the profile was stored
              // with, so ticking and thinking better of it is the no-op it
              // looks like. Only an unchosen cutoff is restored: a pick made
              // while upgrades were on is a decision and stays.
              if (cutoff === '') {
                // A stored cutoff whose quality was since dropped stays
                // unchosen: restoring it would send what the host refuses.
                const stored = initialCutoff(seed)
                if (stored === NO_CUTOFF || groups.flat().includes(stored)) {
                  setCutoff(stored)
                  setInherited(seed !== null)
                }
              }
            }
          }}
        />
        {/*
          The cutoff is always on screen, even when it does not apply: hiding it
          while upgrades are off is what let a stale value become a decision the
          moment they were turned on.
        */}
        <div className="grid max-w-md gap-1">
          <Select
            isDisabled={!upgradeAllowed}
            label={t('profiles.cutoff')}
            onChange={(value) => {
              setCutoff(value)
              setCutoffRefusal(false)
              setCutoffDropped(false)
            }}
            options={cutoffOptions(t, groups, definitions)}
            value={cutoff}
          />
          <p className="text-body-sm text-fg-muted">
            {t(upgradeAllowed ? 'profiles.cutoff.hint' : 'profiles.cutoff.inactive')}
          </p>
          {cutoffDropped ? (
            <p className="text-body-sm text-fg-secondary">{t('profiles.cutoff.dropped')}</p>
          ) : null}
          {cutoffRefusal ? (
            <p className="text-body-sm text-status-critical" role="alert">
              {t('profiles.cutoff.required')}
            </p>
          ) : null}
        </div>
      </EditorSection>

      <EditorSection hint={t('profiles.formatScores.hint')} title={t('profiles.formatScores')}>
        {formats.length === 0 ? (
          <p className="text-body-sm text-fg-muted">{t('profiles.formatScores.none')}</p>
        ) : (
          <>
            <ul className="grid list-none divide-y divide-border rounded-sm border border-border p-0">
              {formats.map((format) => (
                <li className="px-3 py-1.5" key={format.key}>
                  <TextField
                    className="grid-cols-[minmax(0,1fr)_7rem] items-center gap-x-3"
                    label={format.name}
                    onChange={(value) =>
                      setFormatScores({ ...formatScores, [format.key]: whole(value) })
                    }
                    type="number"
                    value={String(formatScores[format.key] ?? 0)}
                  />
                </li>
              ))}
            </ul>
            <div className="grid gap-3 sm:grid-cols-3">
              <TextField
                description={t('profiles.minFormatScore.hint')}
                label={t('profiles.minFormatScore')}
                onChange={setMinFormatScore}
                type="number"
                value={minFormatScore}
              />
              <TextField
                description={t('profiles.cutoffFormatScore.hint')}
                isDisabled={!upgradeAllowed}
                label={t('profiles.cutoffFormatScore')}
                onChange={setCutoffFormatScore}
                type="number"
                value={cutoffFormatScore}
              />
              <TextField
                description={t('profiles.minUpgradeFormatScore.hint')}
                isDisabled={!upgradeAllowed}
                label={t('profiles.minUpgradeFormatScore')}
                onChange={setMinUpgradeFormatScore}
                type="number"
                value={minUpgradeFormatScore}
              />
            </div>
          </>
        )}
      </EditorSection>

      <ModalFooter
        status={
          <WriteState
            error={save.error}
            failedTitle={t('profiles.save.failed')}
            isPending={save.isPending}
            onDismiss={() => save.reset()}
            outcome={null}
            subject={t('profiles.saving')}
          />
        }
      >
        <Button isPending={save.isPending} type="submit" variant="primary">
          {t('profiles.save')}
        </Button>
        <Button onPress={onDone} variant="ghost">
          {t('profiles.cancel')}
        </Button>
      </ModalFooter>
    </form>
  )
}

/** A titled block of the editor, so its parts read as separate decisions. */
function EditorSection({
  children,
  hint,
  isFirst = false,
  title,
}: Readonly<{ children: React.ReactNode; hint: string; isFirst?: boolean; title: string }>) {
  return (
    <fieldset
      className={`grid min-w-0 gap-3 border-0 border-border p-0 ${isFirst ? '' : 'border-t pt-4'}`}
    >
      <legend className="float-left w-full p-0">
        <span className="block text-title text-fg">{title}</span>
        <span className="mt-1 block text-body-sm text-fg-muted">{hint}</span>
      </legend>
      {children}
    </fieldset>
  )
}

/**
 * Why the name cannot be saved, or `null` when it can.
 *
 * The key is out of sight now, so the name is the only way to tell two
 * profiles apart; Sonarr and Radarr refuse a duplicate for the same reason. A
 * profile that already shares its name (an import of both applications can do
 * that) can still be saved under it, so editing one is never blocked by a
 * clash it did not cause.
 */
function nameProblem(
  t: Translate,
  name: string,
  profile: QualityProfileRow | null,
  profiles: readonly QualityProfileRow[],
): string | null {
  const wanted = name.trim()
  if (wanted === '') return t('profiles.name.required')
  const comparable = comparableName(wanted)
  if (profile !== null && comparableName(profile.name) === comparable) return null
  const clash = profiles.some(
    (other) => other.key !== profile?.key && comparableName(other.name) === comparable,
  )
  return clash ? t('profiles.name.taken', { name: wanted }) : null
}

/**
 * What the editor says it is doing, which is the one thing a clone changes.
 *
 * A clone says whose terms it is carrying: an editor pre-filled with another
 * profile's ranking and scores, and headed "New profile", would be a form
 * nobody could tell apart from one they had filled in themselves.
 */
function editorHeading(
  t: Translate,
  profile: QualityProfileRow | null,
  source: QualityProfileRow | null,
): string {
  if (profile !== null) return t('profiles.editor.existing', { name: profile.name })
  if (source !== null) return t('profiles.editor.clone', { name: source.name })
  return t('profiles.editor.new')
}

/**
 * The value that means "keep upgrading forever", as a choice a person makes.
 *
 * Distinct from the empty value, which means nobody has decided yet: an option
 * that is already selected cannot be selected, so a no-cutoff profile has to be
 * expressible as an actual selection.
 */
const NO_CUTOFF = 'none'

/** Whether focus arrived by keyboard, the only case worth scrolling to follow. */
function keyboardFocused(): boolean {
  try {
    return document.activeElement?.matches(':focus-visible') ?? false
  } catch {
    return false
  }
}

/**
 * What the editor opens on: the stored decision, or nothing for a new profile.
 *
 * A stored cutoff survives regardless of `upgradeAllowed` — the Sonarr and
 * Radarr importers routinely produce a real cutoff with upgrades off, and core
 * reads a null cutoff as "the best allowed quality" (`solarr/quality.py`), so
 * discarding it here would change what the compat API answers. A new profile
 * starts on no selection instead, because a preselected quality is a decision
 * nobody made.
 */
function initialCutoff(profile: QualityProfileRow | null): string {
  if (profile === null) return ''
  return profile.cutoff ?? NO_CUTOFF
}

/**
 * The cutoff names one quality, so only qualities the profile accepts qualify.
 * Best first, matching the list above it.
 */
function cutoffOptions(
  t: Translate,
  groups: readonly (readonly string[])[],
  definitions: readonly QualityDefinitionRow[],
): SelectOption<string>[] {
  return [
    { id: '', label: t('profiles.cutoff.choose') },
    { id: NO_CUTOFF, label: t('profiles.cutoff.any') },
    ...groups
      .flat()
      .reverse()
      .map((id) => ({ id, label: definitionName(id, definitions) })),
  ]
}

/**
 * One step in a profile's ranking: a quality, or several treated as equal.
 *
 * There is no mode. Upstream puts grouping behind an "Edit Groups" button that
 * swaps the enabled checkboxes for text inputs and two unlabelled icons, so the
 * two things a person interleaves in practice — which qualities are accepted,
 * and which of them rank together — cannot be seen at once (§5.4.7). Here they
 * are the same list: the checkbox says the entry is accepted, and everything
 * else that can happen to it sits in its one overflow menu rather than as a
 * row of buttons repeated down every entry.
 *
 * Grouping joins an entry to a neighbour. Equal rank only means something
 * between adjacent entries, so a neighbour is the only partner worth offering.
 *
 * A group is unnamed on purpose. `QualityGroup` carries only `definition_ids`,
 * and "these are equal in rank" is the whole of what it means to the decision
 * engine; inventing a client-side name would be a label the host cannot store
 * and the compat surface would not answer.
 */
function RankEntry({
  above,
  below,
  cutoff,
  definitions,
  group,
  onDrop,
  onDropQuality,
  onMerge,
  onMove,
  onSplit,
  onUngroup,
  shown,
  total,
}: Readonly<{
  /** The entry ranked just above, by name, or `null` at the top. */
  above: string | null
  below: string | null
  cutoff: string
  definitions: readonly QualityDefinitionRow[]
  group: readonly string[]
  onDrop: () => void
  onDropQuality: (id: string) => void
  onMerge: (direction: 'above' | 'below') => void
  onMove: (to: number) => void
  onSplit: (id: string) => void
  onUngroup: () => void
  /** Position as shown, best first. */
  shown: number
  total: number
}>) {
  const t = useTranslate()
  const label = entryLabel(group, definitions)
  const isCutoff = cutoff !== '' && group.includes(cutoff)
  const actions: MenuAction[] = [
    {
      icon: 'arrow-up',
      id: 'up',
      isDisabled: shown === 0,
      label: t('profiles.qualities.up'),
      onAction: () => onMove(shown - 1),
    },
    {
      icon: 'arrow-down',
      id: 'down',
      isDisabled: shown === total - 1,
      label: t('profiles.qualities.down'),
      onAction: () => onMove(shown + 1),
    },
    ...(above === null
      ? []
      : [
          {
            icon: 'merge' as const,
            id: 'merge-above',
            label: t('profiles.qualities.merge', { other: above }),
            onAction: () => onMerge('above'),
          },
        ]),
    ...(below === null
      ? []
      : [
          {
            icon: 'merge' as const,
            id: 'merge-below',
            label: t('profiles.qualities.merge', { other: below }),
            onAction: () => onMerge('below'),
          },
        ]),
    ...(group.length > 1
      ? [
          {
            icon: 'split' as const,
            id: 'ungroup',
            label: t('profiles.qualities.ungroup'),
            onAction: onUngroup,
          },
        ]
      : []),
  ]

  return (
    <ReorderItem data-testid={`profile-quality-${shown}`} index={shown} label={label}>
      {/* The outline is inside the item: the item's own top border is the
          list's drop indicator. */}
      <div
        className="grid gap-1 rounded-sm border border-border bg-surface-raised px-2 py-1"
        data-quality-toggle={group[0]}
      >
        <div className="flex min-w-0 items-center gap-2">
          {/* Decoration: the keyboard path is the Move up and Move down actions,
            and a handle only a pointer can use should not be a tab stop. */}
          <span aria-hidden="true" className="cursor-grab px-0.5 text-fg-muted">
            ⠿
          </span>
          <Checkbox
            className="min-w-0 flex-1"
            isSelected
            label={label}
            onChange={(accepted) => {
              if (!accepted) onDrop()
            }}
          />
          {isCutoff ? (
            <span className="shrink-0 rounded-full bg-accent-surface px-2 py-0.5 text-label text-accent">
              {t('profiles.qualities.cutoffMark')}
            </span>
          ) : null}
          <MenuButton
            actions={actions}
            label={t('profiles.qualities.more', { name: label })}
            tooltip={t('row.more')}
            trigger={<Icon className="size-5" filled name="more" />}
          />
        </div>
        {group.length > 1 ? (
          <ul className="grid list-none gap-0.5 p-0 ps-12">
            {group.map((id) => {
              const member = definitionName(id, definitions)
              return (
                <li className="flex min-w-0 items-center justify-between gap-2" key={id}>
                  <span className="min-w-0 text-body-sm text-fg-secondary">{member}</span>
                  <MenuButton
                    actions={[
                      {
                        icon: 'split',
                        id: 'split',
                        label: t('profiles.qualities.split'),
                        onAction: () => onSplit(id),
                      },
                      {
                        icon: 'remove',
                        id: 'drop',
                        label: t('profiles.qualities.drop'),
                        onAction: () => onDropQuality(id),
                        tone: 'critical',
                      },
                    ]}
                    label={t('profiles.qualities.member.more', { name: member })}
                    tooltip={t('row.more')}
                    trigger={<Icon className="size-4" filled name="more" />}
                  />
                </li>
              )
            })}
          </ul>
        ) : null}
      </div>
    </ReorderItem>
  )
}

/**
 * A quality starts being accepted, placed where the host's own ordering of
 * definitions puts it: below every entry that holds something better.
 * Appending it at either end would rank SDTV above Bluray-2160p just because
 * it was ticked last.
 */
function allow(
  groups: readonly (readonly string[])[],
  id: string,
  definitions: readonly QualityDefinitionRow[],
): readonly (readonly string[])[] {
  const order = (entry: string) => definitions.findIndex((definition) => definition.id === entry)
  const position = groups.findIndex((group) => Math.min(...group.map(order)) > order(id))
  const at = position === -1 ? groups.length : position
  return [...groups.slice(0, at), [id], ...groups.slice(at)]
}

/** The group's members become entries of their own, in place. */
function ungroup(
  groups: readonly (readonly string[])[],
  index: number,
): readonly (readonly string[])[] {
  const group = groups[index]
  if (group === undefined) return groups
  return [...groups.slice(0, index), ...group.map((id) => [id]), ...groups.slice(index + 1)]
}

/** One member leaves its group and ranks immediately above it, on its own. */
function splitOut(
  groups: readonly (readonly string[])[],
  index: number,
  id: string,
): readonly (readonly string[])[] {
  const group = groups[index]
  if (group === undefined || group.length < 2) return groups
  const remaining = group.filter((member) => member !== id)
  return [...groups.slice(0, index), remaining, [id], ...groups.slice(index + 1)]
}

/** The profile stops accepting one quality; an emptied entry goes with it. */
function dropQuality(
  groups: readonly (readonly string[])[],
  index: number,
  id: string,
): readonly (readonly string[])[] {
  return groups
    .map((group, position) =>
      position === index ? group.filter((member) => member !== id) : group,
    )
    .filter((group) => group.length > 0)
}

/**
 * Two entries become one, which is how a group is made in the first place.
 *
 * The target keeps its rank and the source's members join it: "group WEBRip
 * with WEBDL" should leave the ranking where WEBDL already was, not move it to
 * wherever WEBRip happened to sit.
 */
function mergeInto(
  groups: readonly (readonly string[])[],
  from: number,
  to: number,
): readonly (readonly string[])[] {
  const source = groups[from]
  const target = groups[to]
  if (source === undefined || target === undefined || from === to) return groups
  return groups
    .map((group, position) => (position === to ? [...target, ...source] : group))
    .filter((_group, position) => position !== from)
}

function move<TItem>(items: readonly TItem[], from: number, to: number): TItem[] {
  const next = [...items]
  const [moved] = next.splice(from, 1)
  if (moved !== undefined) next.splice(to, 0, moved)
  return next
}

/** A score is a whole number; anything else is the host's own rejection. */
function whole(value: string): number {
  const parsed = Number.parseInt(value, 10)
  return Number.isNaN(parsed) ? 0 : parsed
}

function Definitions({
  caption,
  definitions,
}: Readonly<{ caption: string; definitions: readonly QualityDefinitionRow[] }>) {
  const t = useTranslate()
  // Source, resolution and modifier are how releases with a picture differ.
  const pictured = definitions.some((definition) => definition.resolutions.length > 0)
  return (
    <DataTable
      caption={caption}
      columns={(
        [
          {
            cell: (row: QualityDefinitionRow) => row.name,
            header: t('profiles.definitions.column.name'),
            id: 'name',
            mobilePriority: 'primary',
          },
          {
            cell: (row: QualityDefinitionRow) => row.source,
            header: t('profiles.definitions.column.source'),
            id: 'source',
          },
          {
            cell: (row: QualityDefinitionRow) =>
              row.resolutions
                .map((value) => t('profiles.definitions.resolution', { value }))
                .join(', '),
            header: t('profiles.definitions.column.resolutions'),
            id: 'resolutions',
            numeric: true,
          },
          {
            cell: (row: QualityDefinitionRow) => row.modifier,
            header: t('profiles.definitions.column.modifier'),
            id: 'modifier',
          },
        ] satisfies readonly Column<QualityDefinitionRow>[]
      ).filter((column) => pictured || column.id === 'name')}
      rowKey={(row) => `${row.domain}:${row.id}`}
      rows={definitions}
    />
  )
}

/**
 * A profile's actions: editing is what a person comes here to do, so
 * it stays visible; cloning and removing sit in the overflow, and removal
 * still asks by name.
 */
function ProfileActions({
  isRemoving,
  onClone,
  onEdit,
  onRemove,
  row,
}: Readonly<{
  row: QualityProfileRow
  isRemoving: boolean
  onEdit: () => void
  onClone: () => void
  onRemove: () => void
}>) {
  const t = useTranslate()
  const [asking, setAsking] = useState(false)
  return (
    <RowActions
      more={{
        actions: [
          { icon: 'copy', id: 'clone', label: t('profiles.clone'), onAction: onClone },
          {
            icon: 'remove',
            id: 'remove',
            isDisabled: isRemoving,
            label: t('profiles.remove'),
            onAction: () => setAsking(true),
            tone: 'critical',
          },
        ],
        label: t('row.more.label', { subject: row.name }),
        tooltip: t('row.more'),
      }}
      primary={{
        accessibleLabel: t('profiles.edit.label', { name: row.name }),
        icon: 'edit',
        id: 'edit',
        label: t('profiles.edit'),
        onAction: onEdit,
      }}
    >
      <ConfirmAction
        confirmLabel={t('profiles.remove.confirm')}
        isOpen={asking}
        isPending={isRemoving}
        onConfirm={onRemove}
        onOpenChange={setAsking}
        question={t('profiles.remove.question', { name: row.name })}
        tone="critical"
      />
    </RowActions>
  )
}

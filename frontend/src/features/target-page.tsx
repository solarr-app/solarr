import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { useState } from 'react'

import { targetPosterUrl } from '../api/artwork'
import {
  useSaveQualityProfileAssignment,
  useSaveTargetTags,
  useSetAvailability,
  useSetNumbering,
} from '../api/mutations'
import { mediaKindsQuery, qualityProfilesQuery, tagsQuery, targetQuery } from '../api/queries'
import type { TargetAvailability, TargetDetail, TargetNumbering } from '../api/reads'
import { numberingLabel, stageLabel } from '../i18n/host-words'
import { useTranslate } from '../i18n/i18n-context'
import { PageHeader, useStatePageTitle } from '../shell/page-title'
import { usePermission } from '../shell/permissions'
import { Button, LongText, OptionsPopover, Panel, Poster, Select } from '../ui'
import { profilesFor, useDomainOfOwner } from './media-kinds'
import { ReadState } from './read-state'
import { titleWithYear } from './subject'
import { TagChoices } from './tag-choices'
import { soleItem, TargetMonitoring } from './target-actions'
import { TitleDetails, TitleFacts, TitleMenu, TitleSearch, TitleState } from './target-header'
import { TargetHistory } from './target-history'
import { TargetFile, TargetItems } from './target-items'
import { WriteState } from './write-state'

/**
 * One target's detail page.
 *
 * Everything on it — monitoring, profile, location, each item's file, what the
 * upgrade loop still wants, and what is moving for it — arrives in the single
 * joined host read. There is no second request to fill the page in, so there is
 * no half-rendered state to design around.
 *
 * It is also where a person acts: monitoring is edited here, a search is
 * started for chosen items, a release is grabbed by hand, a file is removed
 * and the target itself is removed. Each of those is one native write, and the
 * page re-reads only what the write changed.
 */
export type TargetPageProps = {
  owner: string
  itemKey: string
}

export function TargetPage({ itemKey, owner }: TargetPageProps) {
  const t = useTranslate()
  const query = useQuery(targetQuery(owner, itemKey))
  // The page's heading is the target's own name: a reader arrived here for one
  // title, and "Title" announced as heading level 1 on every series tells them
  // nothing about which one they are on. The page draws that `h1` itself, above
  // its poster; until there is a title to name it still opens with one, the
  // route's own name.
  const detail = query.data
  const heading = detail === undefined ? null : titleWithYear(detail.title, detail.year)
  useStatePageTitle(heading, { inPage: true })
  return (
    <>
      {detail === undefined ? <PageHeader title={t('page.target.title')} /> : null}
      <ReadState
        data={query.data}
        error={query.error}
        isPending={query.isPending}
        onRetry={() => void query.refetch()}
        pending="header"
        subject={t('target.pending')}
      >
        {/* Keyed: an open hand search or a write's outcome belongs to one title. */}
        {(read) => <Detail detail={read} heading={heading ?? read.title} key={read.target} />}
      </ReadState>
    </>
  )
}

function Detail({ detail, heading }: Readonly<{ detail: TargetDetail; heading: string }>) {
  const t = useTranslate()
  // The actions on the title are a role's to take or not (ADR-0054).
  const canManage = usePermission('library.manage')
  const kinds = useQuery(mediaKindsQuery()).data
  const coverAspect = kinds?.find((kind) => kind.id === detail.owner)?.coverAspect ?? 'poster'
  const sole = soleItem(detail)
  const overview = detail.metadata?.overview ?? ''
  return (
    <div className="grid gap-4">
      {/* The way back is in the top bar; the page opens with the title. */}
      <Panel
        actions={
          canManage ? (
            <>
              <TitleSearch detail={detail} />
              <TitleMenu detail={detail} key={detail.target} />
            </>
          ) : undefined
        }
        className="bg-gradient-to-b from-accent-surface/30 via-surface-raised/85 to-surface-raised/85"
        headingLevel={1}
        isFlat
        title={heading}
      >
        {/*
          What this title is, how it stands, then what it is about, beside its
          art; the settings that change it follow on one row. What is
          looked up now and then is folded under them.
        */}
        <div className="grid grid-cols-[auto_minmax(0,1fr)] items-start gap-x-4 gap-y-4 sm:gap-x-6 lg:grid-rows-[auto_1fr]">
          <div className="lg:row-span-2">
            <Poster
              alt={detail.title}
              aspect={coverAspect}
              className="shadow-overlay"
              size="md"
              src={detail.poster ? targetPosterUrl(detail.owner, detail.key) : null}
            />
          </div>
          <div className="grid min-w-0 grid-cols-1 gap-2.5">
            <TitleFacts detail={detail} />
            <TitleState detail={detail} />
            {/* A blank overview is the provider's own blank, and stays one. */}
            {overview === '' ? null : (
              <LongText
                className="max-w-3xl text-body text-fg-secondary"
                more={t('target.overview.more')}
                text={overview}
              />
            )}
          </div>
          {/*
            Every setting is a label over its control, so the row reads as one
            line; what a setting has to add goes under its own control. A phone
            pairs them instead of wrapping them wherever they end.
          */}
          <div className="col-span-2 grid min-w-0 grid-cols-2 items-start gap-x-3 gap-y-3 sm:flex sm:flex-wrap sm:gap-x-5 lg:col-span-1">
            <TargetMonitoring key={detail.target} detail={detail} />
            <ProfileControl detail={detail} />
            {detail.availability === null ? null : (
              <AvailabilityControl availability={detail.availability} detail={detail} />
            )}
            {detail.numbering === null ? null : (
              <NumberingControl detail={detail} numbering={detail.numbering} />
            )}
            <TargetTags key={`${detail.target}/tags`} detail={detail} />
          </div>
        </div>
        <TitleDetails detail={detail} />
      </Panel>

      {sole === undefined ? (
        <TargetItems detail={detail} key={`${detail.target}/items`} />
      ) : (
        <TargetFile detail={detail} item={sole} key={`${detail.target}/file`} />
      )}

      <TargetHistory key={`${detail.target}/history`} detail={detail} />
    </div>
  )
}

/**
 * The title's tags on one line, changed in a popover: a host can have twenty,
 * and a title usually one or none.
 */
function TargetTags({ detail }: Readonly<{ detail: TargetDetail }>) {
  const t = useTranslate()
  const canManage = usePermission('library.manage')
  const canSet = usePermission('settings.manage')
  const tags = useQuery(tagsQuery())
  const save = useSaveTargetTags()
  const savedKey = detail.tagIds.join(',')
  const [synced, setSynced] = useState(savedKey)
  const [selected, setSelected] = useState<readonly number[]>(detail.tagIds)
  if (savedKey !== synced) {
    setSynced(savedKey)
    setSelected(detail.tagIds)
  }
  return (
    <div className="grid min-w-0 gap-1.5 sm:max-w-80">
      <p className="text-label text-fg-secondary">{t('target.tags')}</p>
      <ReadState
        data={tags.data}
        error={tags.error}
        isPending={tags.isPending}
        onRetry={() => void tags.refetch()}
        subject={t('tags.pending')}
      >
        {(known) => {
          if (!canManage) {
            return <AssignedTags known={known} tagIds={detail.tagIds} />
          }
          const assigned = known.filter((tag) => detail.tagIds.includes(tag.id))
          const names = assigned.map((tag) => tag.label).join(t('target.metadata.separator'))
          return (
            <OptionsPopover
              align="start"
              icon="edit"
              // The field's label is on screen; the trigger's name repeats it.
              ariaLabel={assigned.length === 0 ? undefined : t('target.tags.read', { tags: names })}
              label={assigned.length === 0 ? t('target.tags.add') : names}
              title={t('target.tags')}
            >
              {known.length === 0 ? (
                <p className="text-body-sm text-fg-muted">
                  {t('target.tags.empty')}{' '}
                  {canSet ? (
                    <Link className="text-accent underline" to="/settings/tags">
                      {t('target.tags.create')}
                    </Link>
                  ) : null}
                </p>
              ) : (
                <>
                  <TagChoices
                    disabled={save.isPending}
                    onChange={setSelected}
                    selected={selected}
                    tags={known}
                  />
                  <Button
                    isDisabled={sameIds(selected, detail.tagIds)}
                    isPending={save.isPending}
                    onPress={() =>
                      save.mutate({ key: detail.key, owner: detail.owner, tagIds: selected })
                    }
                    variant="secondary"
                  >
                    {t('target.tags.save')}
                  </Button>
                </>
              )}
              <WriteState
                error={save.error}
                failedTitle={t('target.tags.failed')}
                isPending={save.isPending}
                onDismiss={() => save.reset()}
                subject={t('target.tags.subject')}
              />
            </OptionsPopover>
          )
        }}
      </ReadState>
    </div>
  )
}

/** The tags a title carries, for a role that may read them but not change them. */
function AssignedTags({
  known,
  tagIds,
}: Readonly<{ known: readonly { id: number; label: string }[]; tagIds: readonly number[] }>) {
  const t = useTranslate()
  const assigned = known.filter((tag) => tagIds.includes(tag.id))
  if (assigned.length === 0) return <p className="text-body-sm text-fg-muted">{t('common.none')}</p>
  return (
    <ul className="flex list-none flex-wrap gap-2 p-0">
      {assigned.map((tag) => (
        <li
          className="rounded-sm border border-border bg-surface-sunken px-2 py-0.5 text-body-sm text-fg"
          key={tag.id}
        >
          {tag.label}
        </li>
      ))}
    </ul>
  )
}

function sameIds(left: readonly number[], right: readonly number[]): boolean {
  return left.length === right.length && left.every((id) => right.includes(id))
}

/** The option key that means "no assignment of your own", sent as null. */
const INHERIT = ''

/**
 * The profile this target selects releases with, edited in place.
 *
 * Two facts, not one, and the control shows both: what this target was told to
 * use, and what it will actually select with. They differ exactly when nothing
 * was told — an unassigned target inherits whatever the deployment's default
 * profile currently is, and a page that printed only the effective name would
 * make a target that follows the default look identical to one pinned to a
 * profile that happens to share it. Renaming the default would then silently
 * change what half the library appears to be assigned.
 *
 * "Inherit the default" is a real choice rather than the absence of one, so it
 * is an option in the list and sends null, which is the host's own word for it.
 */
function ProfileControl({ detail }: Readonly<{ detail: TargetDetail }>) {
  const t = useTranslate()
  const canManage = usePermission('library.manage')
  const profiles = useQuery(qualityProfilesQuery())
  const save = useSaveQualityProfileAssignment()
  const known = profiles.data ?? []
  const domainOfOwner = useDomainOfOwner()
  const offered = profilesFor(known, domainOfOwner(detail.owner))
  const assigned = detail.assignedProfile
  // The host states assignments as profile keys. A key whose profile this page
  // has not read is shown as itself rather than hidden: an assignment to a
  // profile the list does not carry is a fact worth seeing, not a blank.
  const name = (key: string): string => known.find((row) => row.key === key)?.name ?? key
  const assignedOption =
    assigned !== null && !offered.some((profile) => profile.key === assigned)
      ? [{ id: assigned, label: name(assigned) }]
      : []

  return (
    <div className="grid gap-1.5 sm:max-w-80">
      {canManage ? (
        <Select
          isPending={save.isPending}
          label={t('target.profile')}
          onChange={(next) => {
            save.mutate({
              key: detail.key,
              owner: detail.owner,
              profile: next === INHERIT ? null : next,
            })
          }}
          options={[
            {
              id: INHERIT,
              // Which one that is now, while it is what the title follows.
              label:
                assigned === null
                  ? t('target.profile.defaultNamed', { profile: name(detail.effectiveProfile) })
                  : t('target.profile.default'),
            },
            ...assignedOption,
            ...offered.map((profile) => ({ id: profile.key, label: profile.name })),
          ]}
          value={assigned ?? INHERIT}
        />
      ) : (
        // The sentence below names the profile; a role that cannot reassign it
        // reads that. Beside the select it would say the same thing twice.
        <p className="text-label text-fg-secondary">{t('target.profile')}</p>
      )}
      {/*
        Announced, because the sentence that changes after a write is this one:
        the select goes back to showing a chosen option either way, and without
        this a reader who cleared an assignment would never hear which default
        they landed on.
      */}
      <p aria-live="polite" className={canManage ? 'sr-only' : 'text-body-sm text-fg-secondary'}>
        {detail.assignedProfile === null
          ? t('target.profileInherited', { profile: name(detail.effectiveProfile) })
          : t('target.profileAssigned', { profile: name(detail.effectiveProfile) })}
      </p>
      <WriteState
        error={save.error}
        failedTitle={t('target.profile.failed')}
        isPending={save.isPending}
        onDismiss={() => save.reset()}
        subject={t('target.profile.applying')}
      />
    </div>
  )
}

/**
 * The release stage automatic acquisition waits for (ADR-0060).
 *
 * Shown only where the host states a policy, so a series never grows a control
 * nothing reads, and offered only where the policy has stages to choose among.
 * The sentence under it is today's verdict, and says plainly
 * that a search started by hand is never held back.
 */
function AvailabilityControl({
  availability,
  detail,
}: Readonly<{ availability: TargetAvailability; detail: TargetDetail }>) {
  const t = useTranslate()
  const canManage = usePermission('library.manage')
  const save = useSetAvailability()
  const hasChoice = availability.stages.length > 1

  return (
    <>
      {!hasChoice ? null : canManage ? (
        <Select
          isPending={save.isPending}
          label={t('target.availability')}
          onChange={(next) => {
            save.mutate({ key: detail.key, minimum: next, owner: detail.owner })
          }}
          options={availability.stages.map((stage) => ({
            id: stage,
            label: stageLabel(t, stage),
          }))}
          value={availability.minimum}
        />
      ) : (
        <p className="text-label text-fg-secondary">
          {t('target.availability.read', { stage: stageLabel(t, availability.minimum) })}
        </p>
      )}
      <p
        aria-live="polite"
        className={
          // Available is what the select, or having none, already implies; only
          // a wait needs words. On a line of its own, so the controls stay level.
          availability.available && (canManage || !hasChoice)
            ? 'sr-only'
            : 'order-last col-span-2 basis-full text-body-sm text-fg-secondary'
        }
      >
        {availability.available
          ? t('target.availability.available')
          : availability.dated
            ? t('target.availability.waiting')
            : t('target.availability.undated')}
      </p>
      <WriteState
        error={save.error}
        failedTitle={t('target.availability.failed')}
        isPending={save.isPending}
        onDismiss={() => save.reset()}
        subject={t('target.availability.applying')}
      />
    </>
  )
}

/**
 * How the title's items are numbered in release and file names (ADR-0098).
 *
 * Its metadata may speak for another choice than the one in force. That is
 * said and never applied: it also changes how files are named from then on.
 */
function NumberingControl({
  detail,
  numbering,
}: Readonly<{ detail: TargetDetail; numbering: TargetNumbering }>) {
  const t = useTranslate()
  const canManage = usePermission('library.manage')
  const save = useSetNumbering()
  return (
    <>
      {canManage ? (
        <Select
          isPending={save.isPending}
          label={t('target.numbering')}
          onChange={(next) => {
            save.mutate({ key: detail.key, numbering: next, owner: detail.owner })
          }}
          options={numbering.choices.map((choice) => ({
            id: choice,
            label: numberingLabel(t, choice),
          }))}
          value={numbering.current}
        />
      ) : (
        <p className="text-label text-fg-secondary">
          {t('target.numbering.read', { numbering: numberingLabel(t, numbering.current) })}
        </p>
      )}
      {!canManage || numbering.suggested === null ? null : (
        // On a line of its own, so the controls stay level.
        <p className="order-last col-span-2 basis-full text-body-sm text-fg-secondary">
          {t('target.numbering.suggested', {
            numbering: numberingLabel(t, numbering.suggested),
          })}
        </p>
      )}
      <WriteState
        error={save.error}
        failedTitle={t('target.numbering.failed')}
        isPending={save.isPending}
        onDismiss={() => save.reset()}
        subject={t('target.numbering.applying')}
      />
    </>
  )
}

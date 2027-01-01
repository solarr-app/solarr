import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { useState } from 'react'

import {
  mediaKindsQuery,
  qualityProfilesQuery,
  requestDefaultsQuery,
  rootFoldersQuery,
} from '../../api/queries'
import type {
  QualityProfileRow,
  RequestablePart,
  RequestableTitle,
  RequestDefaultsRow,
  RootFolderRow,
} from '../../api/reads'
import {
  movieStages,
  numberingLabel,
  profileNeededLabel,
  seriesNumberings,
  stageLabel,
} from '../../i18n/host-words'
import { useTranslate } from '../../i18n/i18n-context'
import { usePermission } from '../../shell/permissions'
import {
  Badge,
  Button,
  EmptyState,
  ErrorState,
  ModalDialog,
  ModalFooter,
  PendingState,
  Select,
} from '../../ui'
import { profilesFor } from '../media-kinds'
import { ReadState } from '../read-state'
import { rootFolderLabel, titleWithYear } from '../subject'
import { isSourceUnavailable, unavailableReasonMessage } from './request-status'
import { type TitleRequest, wholeActionLabel } from './title-request'

/** Leave numbering out of the request so the host reads it off the metadata (ADR-0098). */
const SUGGESTED = 'suggested'

export type AddRequestModalProps = {
  isOpen: boolean
  onClose: () => void
  onSubmitted?: (() => void) | undefined
  parts: readonly RequestablePart[]
  request: TitleRequest
  title: RequestableTitle
}

/**
 * Compact Seerr-style Add dialog for Admins and Editors on unheld titles.
 * Queries for defaults, folders, profiles, and kinds mount only while opened
 * by a `library.manage` operator so Requesters and Viewers never trigger them.
 */
export function AddRequestModal({
  isOpen,
  onClose,
  onSubmitted,
  parts,
  request,
  title,
}: Readonly<AddRequestModalProps>) {
  const t = useTranslate()
  const canManageLibrary = usePermission('library.manage')
  const heading = t('requests.operator.modal.title', {
    title: titleWithYear(title.title, title.year),
  })
  return (
    <ModalDialog
      isOpen={isOpen && canManageLibrary}
      onOpenChange={(open) => {
        if (!open && !request.isPending) onClose()
      }}
      title={heading}
    >
      {isOpen && canManageLibrary ? (
        <AddRequestBody
          onClose={onClose}
          onSubmitted={onSubmitted}
          parts={parts}
          request={request}
          title={title}
        />
      ) : null}
    </ModalDialog>
  )
}

function AddRequestBody({
  onClose,
  onSubmitted,
  parts,
  request,
  title,
}: Readonly<Omit<AddRequestModalProps, 'isOpen'>>) {
  const t = useTranslate()
  const canConfigure = usePermission('settings.manage')
  const defaults = useQuery(requestDefaultsQuery())
  const folders = useQuery(rootFoldersQuery())
  const profiles = useQuery(qualityProfilesQuery())
  const kinds = useQuery(mediaKindsQuery())
  const error = defaults.error ?? folders.error ?? profiles.error ?? kinds.error
  const isPending = defaults.isPending || folders.isPending || profiles.isPending || kinds.isPending
  const data =
    defaults.data !== undefined &&
    folders.data !== undefined &&
    profiles.data !== undefined &&
    kinds.data !== undefined
      ? {
          defaults: defaults.data,
          folders: folders.data,
          kinds: kinds.data,
          profiles: profiles.data,
        }
      : undefined

  return (
    <ReadState
      data={data}
      error={error}
      isPending={isPending}
      onRetry={() => {
        void defaults.refetch()
        void folders.refetch()
        void profiles.refetch()
        void kinds.refetch()
      }}
      subject={t('add.destinations.pending')}
    >
      {(loaded) => {
        const host = loaded.kinds.find((one) => one.presentationKind === title.kind)
        const qualityProfiles = profilesFor(loaded.profiles, host?.qualityDomain)
        if (loaded.folders.length === 0 || qualityProfiles.length === 0) {
          return (
            <EmptyState
              action={
                canConfigure ? (
                  <>
                    {loaded.folders.length === 0 ? (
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
                loaded.folders.length > 0
                  ? profileNeededLabel(t, title.kind)
                  : t(
                      qualityProfiles.length > 0
                        ? 'add.unconfigured.description.rootFolder'
                        : 'add.unconfigured.description',
                    )
              }
              title={t('add.unconfigured')}
            />
          )
        }
        const kindDefault = loaded.defaults.find((entry) => entry.kind === title.kind)
        return (
          <AddRequestForm
            folders={loaded.folders}
            kindDefault={kindDefault}
            onClose={onClose}
            onSubmitted={onSubmitted}
            parts={parts}
            profiles={qualityProfiles}
            request={request}
            title={title}
          />
        )
      }}
    </ReadState>
  )
}

function AddRequestForm({
  folders,
  kindDefault,
  onClose,
  onSubmitted,
  parts,
  profiles,
  request,
  title,
}: Readonly<{
  folders: readonly RootFolderRow[]
  kindDefault: RequestDefaultsRow | undefined
  onClose: () => void
  onSubmitted?: (() => void) | undefined
  parts: readonly RequestablePart[]
  profiles: readonly QualityProfileRow[]
  request: TitleRequest
  title: RequestableTitle
}>) {
  const t = useTranslate()
  const isMovie = title.kind === 'movie'
  const isSeries = title.kind === 'series'
  const isResolutionBlocked =
    request.isOperator &&
    (request.isResolutionPending ||
      request.resolutionError !== null ||
      request.unavailableReason !== null)
  const initialFolder = folders.find((one) => one.path === kindDefault?.rootFolderKey) ?? folders[0]
  const initialProfile = profiles.find((one) => one.key === kindDefault?.profileKey) ?? profiles[0]

  const [rootFolder, setRootFolder] = useState(initialFolder?.path ?? '')
  const [profile, setProfile] = useState(initialProfile?.key ?? '')
  const [minimumAvailability, setMinimumAvailability] = useState<string>('released')
  const [numbering, setNumbering] = useState<string>(SUGGESTED)

  const [onlyPart, ...otherParts] = parts
  const submitLabel =
    parts.length === 0
      ? wholeActionLabel(t, title.kind, true)
      : onlyPart !== undefined && otherParts.length === 0
        ? t('requests.operator.addPart', { part: onlyPart.label })
        : t('requests.operator.addSeasons.count', { count: parts.length })

  return (
    <form
      className="grid gap-4"
      onSubmit={(event) => {
        event.preventDefault()
        if (request.isPending || isResolutionBlocked) return
        const overrides = {
          ...(rootFolder !== (kindDefault?.rootFolderKey ?? '') ? { rootFolder } : {}),
          ...(profile !== (kindDefault?.profileKey ?? '') ? { profile } : {}),
          ...(isMovie ? { minimumAvailability } : {}),
          ...(isSeries && numbering !== SUGGESTED ? { numbering } : {}),
        }
        request.submit(
          parts.map((part) => part.key),
          () => {
            onClose()
            onSubmitted?.()
          },
          Object.keys(overrides).length === 0 ? undefined : overrides,
        )
      }}
    >
      {parts.length === 0 ? null : (
        <div className="grid gap-1.5">
          <span className="text-body-sm font-medium text-fg-secondary">
            {t('requests.operator.modal.selectedSeasons')}
          </span>
          <div className="flex flex-wrap gap-1.5">
            {parts.map((part) => (
              <Badge key={part.key}>{part.label}</Badge>
            ))}
          </div>
        </div>
      )}
      <div className="grid gap-4 sm:grid-cols-2">
        <Select
          isPending={request.isPending}
          label={t('add.rootFolder')}
          onChange={setRootFolder}
          options={folders.map((folder) => ({
            id: folder.path,
            label: rootFolderLabel(t, folder),
          }))}
          value={rootFolder}
        />
        <Select
          isPending={request.isPending}
          label={t('add.profile')}
          onChange={setProfile}
          options={profiles.map((entry) => ({ id: entry.key, label: entry.name }))}
          value={profile}
        />
        {isMovie ? (
          <Select
            isPending={request.isPending}
            label={t('add.minimumAvailability')}
            onChange={setMinimumAvailability}
            options={movieStages.map((stage) => ({
              id: stage as string,
              label: stageLabel(t, stage),
            }))}
            value={minimumAvailability}
          />
        ) : null}
        {isSeries ? (
          <Select
            description={numbering === SUGGESTED ? t('add.numbering.hint') : undefined}
            isPending={request.isPending}
            label={t('add.numbering')}
            onChange={setNumbering}
            options={[
              { id: SUGGESTED, label: t('add.numbering.suggested') },
              ...seriesNumberings.map((choice) => ({
                id: choice,
                label: numberingLabel(t, choice),
              })),
            ]}
            value={numbering}
          />
        ) : null}
      </div>
      <ModalFooter
        status={
          request.isOperator && request.resolutionError !== null ? (
            <ErrorState
              description={
                isSourceUnavailable(request.resolutionError)
                  ? t('requests.sourceUnavailable')
                  : t('requests.operator.resolveFailed')
              }
              onRetry={request.retryResolution}
              title={t('requests.operator.resolveFailed')}
            />
          ) : request.isOperator && request.unavailableReason !== null ? (
            <ErrorState
              description={unavailableReasonMessage(t, request.unavailableReason)}
              title={t('requests.refusal.title')}
            />
          ) : request.isOperator && request.isResolutionPending ? (
            <PendingState subject={t('requests.operator.checking')} />
          ) : request.isPending ? (
            <PendingState subject={t('add.submitting.subject')} />
          ) : request.refusal === null ? null : (
            <ErrorState description={request.refusal} title={t('requests.refusal.title')} />
          )
        }
      >
        <Button
          isDisabled={isResolutionBlocked}
          isPending={request.isPending}
          type="submit"
          variant="primary"
        >
          {submitLabel}
        </Button>
        <Button isDisabled={request.isPending} onPress={onClose} variant="ghost">
          {t('add.cancel')}
        </Button>
      </ModalFooter>
    </form>
  )
}

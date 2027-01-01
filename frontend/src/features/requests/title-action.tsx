import { Link } from '@tanstack/react-router'
import type { ReactNode } from 'react'

import type { RequestablePart, RequestableTitle } from '../../api/reads'
import { type Translate, useTranslate } from '../../i18n/i18n-context'
import { librarySearchDefaults } from '../../routing/state'
import { Button, PendingState } from '../../ui'
import { Dock } from './dock'
import { RemoveRequestAction } from './remove-request-action'
import { secondaryLinkClass } from './request-cells'
import {
  HoldingMark,
  isCompleteHolding,
  isSourceUnavailable,
  OperatorTargetStatusBadge,
  remainingLabel,
  RequestStatusLabel,
  unavailableReasonMessage,
} from './request-status'
import { type TitleRequest, wholeActionLabel } from './title-request'
import type { SeasonChoice } from './use-season-choice'

export type TitleActionProps = {
  choice: SeasonChoice
  /** A bar at the foot of the screen asks for what is chosen. */
  hasBar: boolean
  /** Takes the reader to where seasons are chosen. */
  onChoose: () => void
  /** Opens `AddRequestModal` for unheld operator adds with the named parts. */
  onOpenAddModal?: ((parts: readonly RequestablePart[]) => void) | undefined
  /** Called if removing the active whole-title request fails. */
  onRemoveError?: ((message: string) => void) | undefined
  /** Called after the active whole-title request is removed. */
  onRemoved?: (() => void) | undefined
  request: TitleRequest
  title: RequestableTitle
}

/** Link to an existing library entry for operators and viewers. */
export function OpenInLibraryLink({
  className = secondaryLinkClass,
  target,
}: Readonly<{ className?: string; target: Readonly<{ owner: string; key: string }> }>) {
  const t = useTranslate()
  return (
    <Link
      className={className}
      params={target}
      search={librarySearchDefaults}
      to="/library/$owner/$key"
    >
      {t('requests.operator.openInLibrary')}
    </Link>
  )
}

/** Prompt shown when an unheld operator add lacks configured host defaults. */
export function DefaultsUnsetNotice({ canConfigure }: Readonly<{ canConfigure: boolean }>) {
  const t = useTranslate()
  return (
    <div className="grid gap-1">
      <span>{t('requests.operator.defaultsUnset')}</span>
      {canConfigure ? (
        <Link
          className="text-body-sm font-medium text-accent underline underline-offset-2"
          hash="requests"
          to="/settings/general"
        >
          {t('requests.operator.setDefaults')}
        </Link>
      ) : (
        <span className="text-body-sm text-fg-secondary">
          {t('requests.operator.defaultsAskAdmin')}
        </span>
      )}
    </div>
  )
}

/** The one thing to do with a title, or what already became of it. */
export function TitleAction({
  choice,
  hasBar,
  onChoose,
  onOpenAddModal,
  onRemoveError,
  onRemoved,
  request,
  title,
}: Readonly<TitleActionProps>) {
  const t = useTranslate()
  const {
    activeRequests,
    blocked,
    canConfigure,
    canRemove,
    canSubmit,
    isComplete,
    isOperator,
    isPending,
    isResolutionPending,
    isResolutionRefreshing,
    left,
    libraryTarget,
    needsAddModal,
    needsDefaults,
    operatorTarget,
    resolutionError,
    retryResolution,
    unavailableReason,
  } = request
  const [active] = activeRequests
  const isDivided = title.parts !== null
  const hasAnyAvailable =
    isComplete ||
    (title.parts?.some((part) => isCompleteHolding(part.holding)) ?? false) ||
    activeRequests.some((row) => row.status === 'available' && !row.soFar)

  const action = (): ReactNode => {
    // State 1: resolution pending, transient 503/network error, or non-addable reason.
    if (isOperator && isResolutionPending) {
      return (
        <Said>
          <PendingState subject={t('requests.operator.checking')} />
        </Said>
      )
    }
    if (isOperator && resolutionError !== null) {
      return (
        <div className="grid gap-2">
          <Said>
            {isSourceUnavailable(resolutionError)
              ? t('requests.sourceUnavailable')
              : t('requests.operator.resolveFailed')}
          </Said>
          <div className="flex flex-wrap items-center gap-2">
            <Button onPress={retryResolution} variant="secondary">
              {t('state.error.retry')}
            </Button>
            {libraryTarget === null ? null : <OpenInLibraryLink target={libraryTarget} />}
          </div>
        </div>
      )
    }
    if (isOperator && unavailableReason !== null) {
      return (
        <div className="flex flex-wrap items-center gap-2">
          <Said>{unavailableReasonMessage(t, unavailableReason)}</Said>
          {libraryTarget === null ? null : <OpenInLibraryLink target={libraryTarget} />}
        </div>
      )
    }

    if (!isDivided && active !== undefined) {
      return (
        <div className="flex flex-wrap items-center gap-2">
          <Said>
            <RequestStatusLabel request={active} />
          </Said>
          <RemoveRequestAction
            onError={onRemoveError}
            onRemoved={onRemoved}
            request={active}
            variant="secondary"
          />
          {libraryTarget === null ? null : <OpenInLibraryLink target={libraryTarget} />}
        </div>
      )
    }
    // State 5: complete held title shows Open in Library beside Available.
    if (isComplete && (!isDivided || libraryTarget !== null)) {
      return (
        <div className="flex flex-wrap items-center gap-2">
          <Said>
            {operatorTarget !== null ? (
              <OperatorTargetStatusBadge
                soFar={operatorTarget.soFar}
                status={operatorTarget.status}
              />
            ) : (
              <HoldingMark holding={title.holding} />
            )}
          </Said>
          {libraryTarget === null ? null : <OpenInLibraryLink target={libraryTarget} />}
        </div>
      )
    }
    if (!canRemove) {
      if (libraryTarget !== null) return <OpenInLibraryLink target={libraryTarget} />
      return !isDivided && operatorTarget === null && title.holding !== null ? (
        <Said>
          <HoldingMark holding={title.holding} />
        </Said>
      ) : null
    }
    if (!title.requestable && !isComplete) {
      return (
        <div className="flex flex-wrap items-center gap-2">
          <Said>{t('requests.inspect.notRequestable')}</Said>
          {libraryTarget === null ? null : <OpenInLibraryLink target={libraryTarget} />}
        </div>
      )
    }
    if (isDivided && choice.open.length === 0) {
      if (libraryTarget !== null) return <OpenInLibraryLink target={libraryTarget} />
      return title.parts?.length === 0 && title.holding === null ? (
        <Said>{t('requests.inspect.noParts')}</Said>
      ) : null
    }
    // State 2: unheld operator add requires default add destinations first.
    if (isOperator && needsDefaults) {
      return (
        <Said>
          <DefaultsUnsetNotice canConfigure={canConfigure} />
        </Said>
      )
    }
    if (blocked !== null) return <Said>{blocked}</Said>
    if (!canSubmit && !(isOperator && isResolutionRefreshing)) {
      if (libraryTarget !== null) return <OpenInLibraryLink target={libraryTarget} />
      return !isDivided && operatorTarget === null && title.holding !== null ? (
        <Said>
          <HoldingMark holding={title.holding} />
        </Said>
      ) : null
    }
    if (!isDivided) {
      const isAtLimit = left !== null && left < 1
      return (
        <>
          {libraryTarget !== null ? (
            <OpenInLibraryLink target={libraryTarget} />
          ) : operatorTarget === null ? (
            <HoldingMark holding={title.holding} />
          ) : null}
          <Button
            isDisabled={isAtLimit || (isOperator && isResolutionRefreshing)}
            isPending={isPending}
            onPress={() => {
              if (needsAddModal && onOpenAddModal !== undefined) {
                onOpenAddModal([])
              } else {
                request.submit([])
              }
            }}
            variant="primary"
          >
            {wholeActionLabel(t, title.kind, isOperator)}
          </Button>
          {isAtLimit ? <Hint>{t('requests.title.noneLeft')}</Hint> : null}
        </>
      )
    }
    if (choice.due.length === 0 || (hasBar && choice.open.length > 1)) {
      return (
        <>
          {libraryTarget === null ? null : <OpenInLibraryLink target={libraryTarget} />}
          <Button onPress={onChoose} variant="primary">
            {t('requests.inspect.chooseSeasons')}
          </Button>
          {left === 0 && !hasBar ? <Hint>{t('requests.title.noneLeft')}</Hint> : null}
        </>
      )
    }
    return (
      <>
        {libraryTarget === null ? null : <OpenInLibraryLink target={libraryTarget} />}
        <SeasonSubmit
          choice={choice}
          isDisabled={isOperator && isResolutionRefreshing}
          isOperator={isOperator}
          isPending={isPending}
          onOpenAddModal={needsAddModal ? onOpenAddModal : undefined}
        />
        {choice.isOverLimit && !hasBar ? (
          <Hint isAnnounced>{overLimitMessage(t, left)}</Hint>
        ) : null}
      </>
    )
  }

  return (
    <>
      {action()}
      {hasAnyAvailable && !isOperator ? <Hint>{t('requests.available.cantFind')}</Hint> : null}
    </>
  )
}

/** On a phone, the chosen seasons and what is left, wherever the reader has scrolled to. */
export function SeasonRequestBar({
  choice,
  onOpenAddModal,
  request,
}: Readonly<{
  choice: SeasonChoice
  onOpenAddModal?: ((parts: readonly RequestablePart[]) => void) | undefined
  request: TitleRequest
}>) {
  const t = useTranslate()
  const isBlocked =
    request.isOperator &&
    (request.isResolutionPending ||
      request.isResolutionRefreshing ||
      request.resolutionError !== null ||
      request.unavailableReason !== null ||
      request.needsDefaults)
  const statusText = request.isOperator
    ? request.isResolutionPending
      ? t('requests.operator.checking')
      : request.resolutionError !== null
        ? isSourceUnavailable(request.resolutionError)
          ? t('requests.sourceUnavailable')
          : t('requests.operator.resolveFailed')
        : request.unavailableReason !== null
          ? unavailableReasonMessage(t, request.unavailableReason)
          : request.needsDefaults
            ? t('requests.operator.defaultsUnset')
            : null
    : null

  return (
    <Dock testId="season-request-bar">
      <p
        className="min-w-0 flex-1 ps-1 text-body-sm tabular-nums text-fg-secondary"
        {...(choice.isOverLimit || statusText !== null ? { role: 'status' } : {})}
      >
        {statusText ??
          (choice.isOverLimit
            ? t('requests.title.onlyLeft', { left: request.left ?? 0 })
            : request.kindRemaining === undefined
              ? null
              : remainingLabel(t, request.kindRemaining))}
      </p>
      {request.isOperator && request.resolutionError !== null ? (
        <Button className="shrink-0" onPress={request.retryResolution} variant="secondary">
          {t('state.error.retry')}
        </Button>
      ) : (
        <SeasonSubmit
          choice={choice}
          className="shrink-0"
          isDisabled={isBlocked || !request.canSubmit}
          isOperator={request.isOperator}
          isPending={request.isPending}
          onOpenAddModal={request.needsAddModal ? onOpenAddModal : undefined}
        />
      )}
    </Dock>
  )
}

function SeasonSubmit({
  choice,
  className,
  isDisabled = false,
  isOperator,
  isPending,
  onOpenAddModal,
}: Readonly<{
  choice: SeasonChoice
  className?: string
  isDisabled?: boolean
  isOperator: boolean
  isPending: boolean
  onOpenAddModal?: ((parts: readonly RequestablePart[]) => void) | undefined
}>) {
  const t = useTranslate()
  const [only, ...others] = choice.due
  const label =
    only !== undefined && others.length === 0
      ? t(isOperator ? 'requests.operator.addPart' : 'requests.inspect.requestPart', {
          part: only.label,
        })
      : t(
          isOperator
            ? 'requests.operator.addSeasons.count'
            : 'requests.title.request.seasons.count',
          { count: choice.due.length },
        )
  return (
    <Button
      className={className}
      isDisabled={choice.isOverLimit || isDisabled}
      isPending={isPending}
      onPress={() => {
        if (onOpenAddModal !== undefined) {
          onOpenAddModal(choice.due)
        } else {
          choice.submit()
        }
      }}
      variant="primary"
    >
      {label}
    </Button>
  )
}

function overLimitMessage(t: Translate, left: number | null): string {
  return left === null || left < 1
    ? t('requests.title.noneLeft')
    : t('requests.title.overLimit', { left })
}

/** What stands where the button would. */
function Said({ children }: Readonly<{ children: ReactNode }>) {
  return (
    <div className="flex min-h-control items-center rounded-sm border border-border bg-surface-sunken px-3 py-1.5 text-body text-fg">
      {children}
    </div>
  )
}

function Hint({
  children,
  isAnnounced = false,
}: Readonly<{ children: ReactNode; isAnnounced?: boolean }>) {
  return (
    <p className="text-body-sm text-fg-secondary" {...(isAnnounced ? { role: 'status' } : {})}>
      {children}
    </p>
  )
}

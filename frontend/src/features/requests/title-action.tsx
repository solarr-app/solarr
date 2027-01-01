import type { ReactNode } from 'react'

import type { RequestableTitle } from '../../api/reads'
import { type Translate, useTranslate } from '../../i18n/i18n-context'
import { Button } from '../../ui'
import { Dock } from './dock'
import { RemoveRequestAction } from './remove-request-action'
import {
  HoldingMark,
  isCompleteHolding,
  remainingLabel,
  RequestStatusLabel,
} from './request-status'
import { type TitleRequest, wholeRequestLabel } from './title-request'
import type { SeasonChoice } from './use-season-choice'

export type TitleActionProps = {
  choice: SeasonChoice
  /** A bar at the foot of the screen asks for what is chosen. */
  hasBar: boolean
  /** Takes the reader to where seasons are chosen. */
  onChoose: () => void
  /** Called if removing the active whole-title request fails. */
  onRemoveError?: ((message: string) => void) | undefined
  /** Called after the active whole-title request is removed. */
  onRemoved?: (() => void) | undefined
  request: TitleRequest
  title: RequestableTitle
}

/** The one thing to do with a title, or what already became of it. */
export function TitleAction({
  choice,
  hasBar,
  onChoose,
  onRemoveError,
  onRemoved,
  request,
  title,
}: Readonly<TitleActionProps>) {
  const t = useTranslate()
  const { activeRequests, blocked, canRemove, canSubmit, isPending, left } = request
  const [active] = activeRequests
  const isDivided = title.parts !== null
  const hasAnyAvailable =
    isCompleteHolding(title.holding) ||
    (title.parts?.some((part) => isCompleteHolding(part.holding)) ?? false) ||
    activeRequests.some((row) => row.status === 'available' && !row.soFar)

  const action = (): ReactNode => {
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
        </div>
      )
    }
    if (!isDivided && isCompleteHolding(title.holding)) {
      return (
        <Said>
          <HoldingMark holding={title.holding} />
        </Said>
      )
    }
    if (!canRemove) {
      return !isDivided && title.holding !== null ? (
        <Said>
          <HoldingMark holding={title.holding} />
        </Said>
      ) : null
    }
    if (!title.requestable && !isCompleteHolding(title.holding)) {
      return <Said>{t('requests.inspect.notRequestable')}</Said>
    }
    if (isDivided && choice.open.length === 0) {
      return title.parts?.length === 0 && title.holding === null ? (
        <Said>{t('requests.inspect.noParts')}</Said>
      ) : null
    }
    if (blocked !== null) return <Said>{blocked}</Said>
    if (!canSubmit) {
      return !isDivided && title.holding !== null ? (
        <Said>
          <HoldingMark holding={title.holding} />
        </Said>
      ) : null
    }
    if (!isDivided) {
      const isAtLimit = left !== null && left < 1
      return (
        <>
          {title.holding === null ? null : <HoldingMark holding={title.holding} />}
          <Button
            isDisabled={isAtLimit}
            isPending={isPending}
            onPress={() => request.submit([])}
            variant="primary"
          >
            {wholeRequestLabel(t, title.kind)}
          </Button>
          {isAtLimit ? <Hint>{t('requests.title.noneLeft')}</Hint> : null}
        </>
      )
    }
    if (choice.due.length === 0 || (hasBar && choice.open.length > 1)) {
      return (
        <>
          <Button onPress={onChoose} variant="primary">
            {t('requests.inspect.chooseSeasons')}
          </Button>
          {left === 0 && !hasBar ? <Hint>{t('requests.title.noneLeft')}</Hint> : null}
        </>
      )
    }
    return (
      <>
        <SeasonSubmit choice={choice} isPending={isPending} />
        {choice.isOverLimit && !hasBar ? (
          <Hint isAnnounced>{overLimitMessage(t, left)}</Hint>
        ) : null}
      </>
    )
  }

  return (
    <>
      {action()}
      {hasAnyAvailable ? <Hint>{t('requests.available.cantFind')}</Hint> : null}
    </>
  )
}

/** On a phone, the chosen seasons and what is left, wherever the reader has scrolled to. */
export function SeasonRequestBar({
  choice,
  request,
}: Readonly<{ choice: SeasonChoice; request: TitleRequest }>) {
  const t = useTranslate()
  return (
    <Dock testId="season-request-bar">
      <p
        className="min-w-0 flex-1 ps-1 text-body-sm tabular-nums text-fg-secondary"
        {...(choice.isOverLimit ? { role: 'status' } : {})}
      >
        {choice.isOverLimit
          ? t('requests.title.onlyLeft', { left: request.left ?? 0 })
          : request.kindRemaining === undefined
            ? null
            : remainingLabel(t, request.kindRemaining)}
      </p>
      <SeasonSubmit choice={choice} className="shrink-0" isPending={request.isPending} />
    </Dock>
  )
}

function SeasonSubmit({
  choice,
  className,
  isPending,
}: Readonly<{ choice: SeasonChoice; className?: string; isPending: boolean }>) {
  const t = useTranslate()
  const [only, ...others] = choice.due
  return (
    <Button
      className={className}
      isDisabled={choice.isOverLimit}
      isPending={isPending}
      onPress={choice.submit}
      variant="primary"
    >
      {only !== undefined && others.length === 0
        ? t('requests.inspect.requestPart', { part: only.label })
        : t('requests.title.request.seasons.count', { count: choice.due.length })}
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

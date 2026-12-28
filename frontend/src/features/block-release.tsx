import { Fragment, useEffect, useRef, useState } from 'react'

import { useBlockReleases } from '../api/mutations'
import type { BlockOutcome, BlockResult } from '../api/reads'
import { SeedingNote, SeedingWarning } from './seeding-warning'
import { WriteState } from './write-state'
import { useTranslate, type Translate } from '../i18n/i18n-context'
import { usePermission } from '../shell/permissions'
import { Button, Checkbox, ModalDialog, ModalFooter, TextField } from '../ui'

/** One acquisition a block would address, as the page names it. */
export type BlockSubject = {
  id: string
  /** The release title, or the best name the page has for the entry. */
  label: string
  /** The entry's state; unless still downloading, removal with data may cut its seeding short. */
  state?: string
}

export type BlockReleaseProps = {
  subjects: readonly BlockSubject[]
  /** The trigger's visible text; unused when `isOpen` is given. */
  label?: string
  /** The trigger's accessible name, carrying what is being blocked. */
  triggerLabel?: string
  /** Whether the entries can still be cleared from Downloads. */
  canRemove: boolean
  isDisabled?: boolean
  variant?: 'primary' | 'secondary' | 'ghost'
  /** Called once the host has answered, whatever it answered. */
  onSettled?: () => void
  /**
   * Opened by something else, such as a row's overflow menu: no
   * trigger is drawn, and `onOpenChange` reports the dialog closing.
   */
  isOpen?: boolean | undefined
  onOpenChange?: ((open: boolean) => void) | undefined
  /**
   * Hand the answer to the caller instead of showing it here, for a row that
   * may be gone (removed with its block) by the time the host answers.
   */
  onOutcome?: ((error: unknown, result: BlockResult | null) => void) | undefined
  /** Told when a block starts and settles, so an opener can hold its trigger. */
  onPendingChange?: ((pending: boolean) => void) | undefined
}

/**
 * Block the releases of one or more acquisitions (ADR-0046).
 *
 * Two confirming actions, because blocking and asking for a replacement are
 * different decisions: **Block** only records the refusal, and **Block and
 * search** also starts a search for exactly the blocked entry's items. Removal
 * from Downloads and data deletion are separate, unchecked every time the
 * dialog opens, and deletion is only offered with removal.
 */
export function BlockRelease({
  canRemove,
  isDisabled,
  isOpen,
  label,
  onOpenChange,
  onOutcome,
  onPendingChange,
  onSettled,
  subjects,
  triggerLabel,
  variant,
}: BlockReleaseProps) {
  const t = useTranslate()
  const canManage = usePermission('library.manage')
  const block = useBlockReleases()
  const [openHere, setOpen] = useState(false)
  const open = isOpen ?? openHere
  const [reason, setReason] = useState('')
  const [remove, setRemove] = useState(false)
  const [deleteData, setDeleteData] = useState(false)
  const [returnFocus, setReturnFocus] = useState(false)
  const trigger = useRef<HTMLButtonElement>(null)

  // The trigger stays focusable while the host answers (pending, not
  // disabled), so focus returns as soon as the dialog closes.
  useEffect(() => {
    if (!open && returnFocus) {
      trigger.current?.focus()
      setReturnFocus(false)
    }
  }, [open, returnFocus])

  // Opened from elsewhere, this draws no trigger to disable while the host
  // answers, so the opener is told and holds its own (no second block).
  useEffect(() => {
    onPendingChange?.(block.isPending)
  }, [block.isPending, onPendingChange])

  function changeOpen(next: boolean): void {
    // Every choice starts off again: a destructive option ticked for one
    // entry must not carry over to the next one this dialog is opened for.
    // Opened from elsewhere, the dialog only reports closing, so it resets then.
    if (next || isOpen !== undefined) {
      setReason('')
      setRemove(false)
      setDeleteData(false)
    }
    if (!next && isOpen === undefined) setReturnFocus(true)
    setOpen(next)
    onOpenChange?.(next)
  }

  function confirm(search: boolean): void {
    changeOpen(false)
    const request = {
      acquisitions: subjects,
      deleteData: remove && deleteData,
      reason,
      remove,
      search,
    }
    if (onOutcome !== undefined) {
      // Not per-call callbacks: those are dropped if this unmounts first.
      block.mutateAsync(request).then(
        (result) => onOutcome(null, result),
        (error: unknown) => onOutcome(error, null),
      )
      return
    }
    block.mutate(request, { onSettled: () => onSettled?.() })
  }

  // Blocking is a library write (ADR-0054); the host would refuse it.
  if (!canManage) return null
  // Opened from elsewhere, it adds no box of its own to its parent's layout.
  const Frame = isOpen === undefined ? 'div' : Fragment
  return (
    <Frame {...(isOpen === undefined ? { className: 'grid gap-2' } : {})}>
      {isOpen === undefined ? (
        <Button
          {...(triggerLabel === undefined ? {} : { 'aria-label': triggerLabel })}
          isDisabled={(isDisabled ?? false) || subjects.length === 0}
          isPending={block.isPending}
          onPress={() => changeOpen(true)}
          ref={trigger}
          variant={variant ?? 'secondary'}
        >
          {label}
        </Button>
      ) : null}
      <ModalDialog
        description={t('block.explain')}
        isOpen={open}
        onOpenChange={changeOpen}
        title={t('block.question', { count: subjects.length })}
      >
        <div className="grid gap-4">
          <ul className="grid max-h-48 list-none gap-0.5 overflow-auto p-0 text-body-sm text-fg-secondary">
            {subjects.map((subject) => (
              <li className="min-w-0 break-all font-mono" key={subject.id}>
                {subject.label}
              </li>
            ))}
          </ul>
          <TextField
            label={t('block.reason')}
            maxLength={500}
            onChange={setReason}
            value={reason}
          />
          {canRemove ? (
            <div className="grid gap-2">
              <Checkbox
                isSelected={remove}
                label={t('block.remove')}
                onChange={(next) => {
                  setRemove(next)
                  if (!next) setDeleteData(false)
                }}
              />
              <Checkbox
                isDisabled={!remove}
                isSelected={remove && deleteData}
                label={t('block.deleteData')}
                onChange={setDeleteData}
              />
              {remove ? null : (
                <p className="text-body-sm text-fg-muted">{t('block.deleteData.needsRemove')}</p>
              )}
              {remove && deleteData ? <SeedingCaution subjects={subjects} /> : null}
            </div>
          ) : null}
          <ModalFooter>
            {/*
              Removal makes this a destructive confirmation:
              Block reads in the critical tone then. It opens on Cancel
              either way, so Enter right away blocks nothing.
            */}
            <Button onPress={() => confirm(false)} variant={remove ? 'critical' : 'primary'}>
              {t('block.confirm')}
            </Button>
            <Button onPress={() => confirm(true)} variant="secondary">
              {t('block.confirmSearch')}
            </Button>
            <Button autoFocus onPress={() => changeOpen(false)} variant="ghost">
              {t('action.cancel')}
            </Button>
          </ModalFooter>
        </div>
      </ModalDialog>
      <WriteState
        error={onOutcome === undefined ? block.error : null}
        about={subjects.length === 1 ? subjects[0]?.label : undefined}
        failedTitle={t('block.failed')}
        floating
        needsReading={block.data !== undefined && blockNeedsReading(block.data)}
        isPending={block.isPending}
        onDismiss={() => block.reset()}
        outcome={
          block.data === undefined || onOutcome !== undefined ? null : (
            <>
              {subjects.length === 1 ? (
                <p className="text-body-sm font-medium break-all text-fg">{subjects[0]?.label}</p>
              ) : null}
              <BlockReceipt result={block.data} />
            </>
          )
        }
        subject={t('block.subject')}
      />
    </Frame>
  )
}

/** One settled entry is read for its seeding; several get one line between them. */
function SeedingCaution({ subjects }: Readonly<{ subjects: readonly BlockSubject[] }>) {
  const settled = subjects.filter(
    (subject) => subject.state !== undefined && subject.state !== 'grabbed',
  )
  if (settled.length === 0) return null
  const [only] = settled
  return subjects.length === 1 && only !== undefined ? (
    <SeedingWarning acquisitionId={only.id} failed={only.state === 'failed'} />
  ) : (
    <SeedingNote />
  )
}

/** Whether a receipt names a step that did not happen, so it must not pass unread. */
export function blockNeedsReading(result: BlockResult): boolean {
  return result.outcomes.some(
    (outcome) =>
      outcome.error !== null ||
      outcome.removalError !== null ||
      outcome.searchError !== null ||
      outcome.detached.length > 0 ||
      outcome.leftBehind.length > 0,
  )
}

/** Every acquisition's own answer, applied or not, in the order asked. */
export function BlockReceipt({ result }: Readonly<{ result: BlockResult }>) {
  const t = useTranslate()
  return (
    <div className="grid gap-1" data-testid="block-receipt">
      <p className="text-body text-fg">
        {t('block.outcome', { blocked: result.blocked, total: result.outcomes.length })}
      </p>
      {result.outcomes.flatMap((outcome) => outcomeLines(t, outcome))}
    </div>
  )
}

function outcomeLines(t: Translate, outcome: BlockOutcome) {
  const id = outcome.acquisition
  const release = outcome.label || t('block.unknownRelease')
  const line = (key: string, tone: string, text: string) => (
    <p className={`text-body-sm ${tone}`} key={`${id}:${key}`}>
      {text}
    </p>
  )
  if (outcome.error !== null) {
    return [
      line(
        'error',
        'text-status-critical',
        t('block.outcome.error', { error: outcome.error, release }),
      ),
    ]
  }
  const lines = []
  if (!outcome.created) {
    lines.push(line('existing', 'text-fg-muted', t('block.outcome.existing', { release })))
  }
  if (outcome.removalError !== null) {
    lines.push(
      line(
        'removal',
        'text-status-critical',
        t('block.outcome.removalFailed', { error: outcome.removalError, release }),
      ),
    )
  } else if (outcome.removed) {
    lines.push(
      outcome.detached.length > 0
        ? line(
            'removed',
            'text-status-attention',
            t('block.outcome.detached', { reason: outcome.detached, release }),
          )
        : line(
            'removed',
            'text-fg',
            t(outcome.deletedData ? 'block.outcome.removedWithData' : 'block.outcome.removed', {
              release,
            }),
          ),
    )
  }
  if (outcome.leftBehind.length > 0) {
    lines.push(
      line(
        'leftBehind',
        'text-status-attention',
        t('block.outcome.leftBehind', { reason: outcome.leftBehind, release }),
      ),
    )
  }
  if (outcome.searchError !== null) {
    lines.push(
      line(
        'search',
        'text-status-attention',
        t('block.outcome.searchFailed', { error: outcome.searchError, release }),
      ),
    )
  } else if (outcome.searchOperation !== null) {
    lines.push(line('search', 'text-fg', t('block.outcome.search', { release })))
  }
  return lines
}

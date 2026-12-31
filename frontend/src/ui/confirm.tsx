import { useEffect, useRef, useState, type ReactNode } from 'react'

import { Button, type ButtonProps, type ButtonVariant } from './button'
import { useTranslate } from '../i18n/i18n-context'
import { ModalDialog } from './modal-dialog'

export type ConfirmActionProps = {
  /** The trigger's visible text or icon; unused when `isOpen` is given. */
  label?: ReactNode
  /** The trigger's accessible name, which carries what is being acted on. */
  triggerLabel?: string
  /** What confirming will do, stated before it happens. */
  question: string
  /** The confirming button's visible text. */
  confirmLabel: string
  onConfirm: () => void
  onOpenChange?: (open: boolean) => void
  isPending?: boolean
  isDisabled?: boolean
  shape?: ButtonProps['shape']
  variant?: ButtonVariant
  /**
   * The confirming button's tone. Required and only ever `critical`: every
   * confirmation here is destructive, so each call site states it and the
   * dialog opens on Cancel (DESIGN.md destructive confirmations).
   */
  tone: 'critical'
  /** Choices that only matter once confirming — "and delete the files". */
  children?: ReactNode
  /**
   * Opened by something else, such as a row's overflow menu: no
   * trigger is drawn, and `onOpenChange` reports the dialog closing. The
   * opener owns focus return then; a menu's trigger gets it back from React
   * Aria's focus restoration.
   */
  isOpen?: boolean | undefined
}

/**
 * A destructive action and the question it has to answer first.
 *
 * The target remains visible beneath a focused confirmation dialog. React Aria
 * owns Escape, outside dismissal, focus trapping and hiding the background;
 * nothing is written until the explicit destructive press.
 */
export function ConfirmAction({
  children,
  confirmLabel,
  isDisabled,
  isOpen,
  isPending,
  label,
  onConfirm,
  onOpenChange,
  question,
  shape,
  tone,
  triggerLabel,
  variant,
}: ConfirmActionProps) {
  const t = useTranslate()
  const [askingHere, setAsking] = useState(false)
  const asking = isOpen ?? askingHere
  const [returnFocus, setReturnFocus] = useState(false)
  const trigger = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    if (!asking && returnFocus) {
      trigger.current?.focus()
      setReturnFocus(false)
    }
  }, [asking, returnFocus])

  function changeOpen(open: boolean): void {
    setAsking(open)
    onOpenChange?.(open)
    if (!open && isOpen === undefined) setReturnFocus(true)
  }

  return (
    <>
      {isOpen === undefined ? (
        <Button
          {...(triggerLabel === undefined ? {} : { 'aria-label': triggerLabel })}
          isDisabled={isDisabled ?? false}
          // Pending, not disabled: focus returns here when the dialog closes
          // and must stay while the write is out.
          isPending={isPending ?? false}
          onPress={() => changeOpen(true)}
          ref={trigger}
          shape={shape}
          variant={variant ?? 'secondary'}
        >
          {label}
        </Button>
      ) : null}
      <ModalDialog isOpen={asking} onOpenChange={changeOpen} title={question}>
        <div className="grid gap-5">
          {children}
          <div className="flex flex-wrap justify-end gap-2">
            {/* Opens on Cancel, so Enter right away forgets nothing. */}
            <Button
              autoFocus
              isDisabled={isPending ?? false}
              onPress={() => changeOpen(false)}
              variant="ghost"
            >
              {t('action.cancel')}
            </Button>
            <Button
              isDisabled={isPending ?? false}
              onPress={() => {
                changeOpen(false)
                onConfirm()
              }}
              variant={tone}
            >
              {confirmLabel}
            </Button>
          </div>
        </div>
      </ModalDialog>
    </>
  )
}

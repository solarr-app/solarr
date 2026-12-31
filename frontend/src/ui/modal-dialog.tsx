import type { ReactNode } from 'react'
import { Dialog, Heading, Modal, ModalOverlay } from 'react-aria-components'

import { useTranslate } from '../i18n/i18n-context'
import { Button } from './button'
import { Icon } from './icon'
import { scrimClass, visibleAreaClass } from './overlay'
import { SheetHandle } from './sheet-handle'

export type ModalDialogProps = {
  title: string
  description?: string | undefined
  isOpen: boolean
  onOpenChange: (open: boolean) => void
  children: ReactNode
  /** `xl` is for comparing a table's columns, not for forms. */
  size?: 'md' | 'lg' | 'xl'
}

/**
 * The dialog body's padding, shared with the footer so its negative margins
 * cancel the padding exactly: a footer that overshoots or undershoots either
 * leaves a gap for content to show through or hangs past the scroll end.
 */
const bodyPaddingClass = 'px-4 pt-4 sm:px-6 sm:pt-5'

const overlayClass = `${scrimClass} z-40 backdrop-blur-[2px]`

const sizeClass = { md: 'sm:max-w-2xl', lg: 'sm:max-w-4xl', xl: 'sm:max-w-7xl' } as const

/**
 * A temporary editing task that keeps the collection beneath it in context.
 * React Aria owns focus trapping, outside-page hiding, Escape, dismissal and
 * focus restoration; this wrapper owns the stable header and scroll boundary.
 * On a phone it rises from the foot of the screen and is pulled down to close.
 */
export function ModalDialog({
  children,
  description,
  isOpen,
  onOpenChange,
  size = 'md',
  title,
}: ModalDialogProps) {
  const t = useTranslate()
  return (
    <ModalOverlay
      className={overlayClass}
      isDismissable
      isOpen={isOpen}
      onOpenChange={onOpenChange}
    >
      <div className={`${visibleAreaClass} items-end sm:items-center sm:p-6`}>
        <Modal
          className={[
            'max-h-[var(--visual-viewport-height)] w-full overflow-hidden outline-hidden',
            'rounded-t-lg bg-surface-overlay shadow-overlay sm:rounded-lg sm:border sm:border-border',
            'transition-transform ease-standard duration-[var(--solarr-duration-slow)]',
            'data-entering:translate-y-4 data-exiting:translate-y-4 sm:max-h-[min(calc(var(--visual-viewport-height)*0.9),56rem)]',
            sizeClass[size],
          ].join(' ')}
        >
          <Dialog className="grid max-h-[inherit] grid-rows-[auto_minmax(0,1fr)] outline-hidden">
            {({ close }) => (
              <>
                <div className="border-b border-border">
                  <SheetHandle isDialog onClose={close} />
                  <div className="flex min-w-0 items-baseline justify-between gap-3 px-4 pt-2 pb-4 sm:gap-4 sm:px-6 sm:pt-4">
                    <div className="grid min-w-0 gap-1">
                      <Heading className="min-w-0 break-words text-heading text-fg" slot="title">
                        {title}
                      </Heading>
                      {description === undefined ? null : (
                        <p className="max-w-prose text-body-sm text-pretty text-fg-muted">
                          {description}
                        </p>
                      )}
                    </div>
                    <Button
                      aria-label={t('action.dismiss')}
                      className="-my-1.5 -me-2"
                      onPress={close}
                      shape="icon"
                      variant="ghost"
                    >
                      <Icon name="close" />
                    </Button>
                  </div>
                </div>
                <div
                  className={[
                    'grid min-h-0 content-start overflow-y-auto overscroll-contain',
                    bodyPaddingClass,
                    // Space after the last field when no footer closes the body.
                    'pb-[max(1rem,env(safe-area-inset-bottom))] sm:pb-5 has-[[data-modal-footer]]:pb-0 sm:has-[[data-modal-footer]]:pb-0',
                  ].join(' ')}
                >
                  {children}
                </div>
              </>
            )}
          </Dialog>
        </Modal>
      </div>
    </ModalOverlay>
  )
}

export type ModalFooterProps = {
  /** The form's actions: the primary one first. */
  children: ReactNode
  /**
   * Pending, failure and receipt text for those actions. It sits directly
   * above the buttons, inside the footer, so the result of pressing Save is
   * always in view instead of below the fold of a long form.
   */
  status?: ReactNode
}

/**
 * The action bar that closes a dialog's form.
 *
 * It must be the last element of the dialog's content. It sticks to the
 * bottom of the scrolling body, and because it is in flow — not fixed — the
 * last field always scrolls clear above it rather than behind it.
 */
export function ModalFooter({ children, status }: ModalFooterProps) {
  return (
    <div
      className={[
        'sticky bottom-0 z-10 -mx-4 mt-2 grid gap-2 border-t border-border bg-surface-overlay',
        'px-4 pt-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] sm:-mx-6 sm:px-6 sm:pb-4',
      ].join(' ')}
      data-modal-footer=""
    >
      {status}
      <div className="flex flex-wrap items-center gap-2">{children}</div>
    </div>
  )
}

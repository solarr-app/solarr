import type { ReactNode } from 'react'
import { Dialog, Heading, Modal, ModalOverlay } from 'react-aria-components'

import { useTranslate } from '../i18n/i18n-context'
import { Button } from './button'
import { Icon } from './icon'
import { scrimClass } from './overlay'

export type BottomSheetProps = {
  isOpen: boolean
  onOpenChange: (open: boolean) => void
  /** Heading of the sheet, and its accessible name. */
  title: string
  children: ReactNode
}

const overlayClass = `${scrimClass} z-40 flex items-end justify-center`

const modalClass = [
  'flex max-h-[90dvh] w-full max-w-2xl flex-col overflow-hidden rounded-t-lg',
  'border border-b-0 border-border bg-surface-overlay shadow-overlay outline-hidden',
  'transition-transform ease-standard duration-[var(--solarr-duration-slow)]',
  'data-entering:translate-y-full data-exiting:translate-y-full',
].join(' ')

/**
 * A panel rising from the bottom edge, for a look at one thing on a narrow
 * screen. React Aria owns the focus trap, Escape and outside-press dismissal,
 * focus restoration and hiding the rest of the document. The handle only marks
 * the edge as a sheet's; closing is the button's, Escape's or the backdrop's.
 */
export function BottomSheet({ children, isOpen, onOpenChange, title }: BottomSheetProps) {
  const t = useTranslate()
  return (
    <ModalOverlay
      className={overlayClass}
      isDismissable
      isOpen={isOpen}
      onOpenChange={onOpenChange}
    >
      <Modal className={modalClass}>
        <Dialog className="flex min-h-0 flex-col outline-hidden">
          {({ close }) => (
            <>
              <span
                aria-hidden="true"
                className="mx-auto mt-2 h-1 w-10 shrink-0 rounded-full bg-border-strong"
                data-sheet-handle=""
              />
              <div className="flex min-w-0 items-center justify-between gap-3 px-4 py-2">
                <Heading className="min-w-0 break-words text-heading text-fg" slot="title">
                  {title}
                </Heading>
                <Button
                  aria-label={t('action.dismiss')}
                  className="-me-2"
                  onPress={close}
                  shape="icon"
                  variant="ghost"
                >
                  <Icon name="close" />
                </Button>
              </div>
              <div className="min-h-0 overflow-y-auto overscroll-contain px-4 pb-[max(1rem,env(safe-area-inset-bottom))]">
                {children}
              </div>
            </>
          )}
        </Dialog>
      </Modal>
    </ModalOverlay>
  )
}

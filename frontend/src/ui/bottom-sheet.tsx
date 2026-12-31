import type { ReactNode } from 'react'
import { Dialog, Heading, Modal, ModalOverlay } from 'react-aria-components'

import { useTranslate } from '../i18n/i18n-context'
import { Button } from './button'
import { Icon } from './icon'
import { scrimClass, visibleAreaClass } from './overlay'
import { SheetHandle } from './sheet-handle'

export type BottomSheetProps = {
  isOpen: boolean
  onOpenChange: (open: boolean) => void
  /** Heading of the sheet, and its accessible name. */
  title: string
  children: ReactNode
}

const overlayClass = `${scrimClass} z-40`

const modalClass = [
  'flex max-h-[calc(var(--visual-viewport-height)*0.9)] w-full max-w-2xl flex-col overflow-hidden rounded-t-lg',
  'border border-b-0 border-border bg-surface-overlay shadow-overlay outline-hidden',
  'transition-transform ease-standard duration-[var(--solarr-duration-slow)]',
  'data-entering:translate-y-full data-exiting:translate-y-full',
].join(' ')

/**
 * A panel rising from the bottom edge, for a look at one thing on a narrow
 * screen. React Aria owns the focus trap, Escape and outside-press dismissal,
 * focus restoration and hiding the rest of the document. By touch it is also
 * pulled down to close (`SheetHandle`).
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
      <div className={`${visibleAreaClass} items-end`}>
        <Modal className={modalClass}>
          <Dialog className="flex min-h-0 flex-col outline-hidden">
            {({ close }) => (
              <>
                <SheetHandle onClose={close} />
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
      </div>
    </ModalOverlay>
  )
}

import type { ReactNode } from 'react'
import { Dialog, DialogTrigger, Modal, ModalOverlay } from 'react-aria-components'

import { Button } from './button'

export type DrawerProps = {
  /** Accessible name of the panel. */
  label: string
  /** Visible text of the trigger; it is also the trigger's accessible name. */
  triggerLabel: string
  closeLabel: string
  children: (close: () => void) => ReactNode
  className?: string | undefined
}

const overlayClass = [
  'fixed inset-0 z-30 bg-scrim transition-opacity ease-standard',
  'duration-[var(--solarr-duration-slow)]',
  'data-entering:opacity-0 data-exiting:opacity-0',
].join(' ')

const modalClass = [
  'fixed inset-y-0 start-0 flex w-nav max-w-[85vw] flex-col',
  'border-e border-border bg-surface-raised shadow-overlay',
  'transition-transform ease-standard duration-[var(--solarr-duration-slow)]',
  'data-entering:-translate-x-full data-exiting:-translate-x-full',
  'rtl:data-entering:translate-x-full rtl:data-exiting:translate-x-full',
].join(' ')

/**
 * An edge panel for narrow screens. React Aria owns the focus trap, the escape
 * and outside-press dismissal, focus restoration and hiding the rest of the
 * document from assistive technology.
 */
export function Drawer({ children, className, closeLabel, label, triggerLabel }: DrawerProps) {
  return (
    <DialogTrigger>
      <Button className={className} variant="ghost">
        {triggerLabel}
      </Button>
      <ModalOverlay className={overlayClass} isDismissable>
        <Modal className={modalClass}>
          <Dialog aria-label={label} className="flex min-h-0 flex-1 flex-col outline-hidden">
            {({ close }) => (
              <>
                <div className="flex items-center justify-end p-2">
                  <Button onPress={close} variant="ghost">
                    {closeLabel}
                  </Button>
                </div>
                <div className="min-h-0 flex-1 overflow-y-auto">{children(close)}</div>
              </>
            )}
          </Dialog>
        </Modal>
      </ModalOverlay>
    </DialogTrigger>
  )
}

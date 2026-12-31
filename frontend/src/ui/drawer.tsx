import type { ReactNode } from 'react'
import { Dialog, DialogTrigger, Modal, ModalOverlay } from 'react-aria-components'

import { Button } from './button'
import { Icon } from './icon'
import { scrimClass } from './overlay'

export type DrawerProps = {
  /** Accessible name of the panel. */
  label: string
  /** Accessible name of the trigger, which shows the sidebar's icon: a phone's bar has no room for words. */
  triggerLabel: string
  closeLabel: string
  children: (close: () => void) => ReactNode
  className?: string | undefined
}

const overlayClass = `${scrimClass} z-30`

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
      <Button aria-label={triggerLabel} className={className} shape="icon" variant="ghost">
        <Icon className="size-5 rtl:-scale-x-100" name="sidebar" />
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

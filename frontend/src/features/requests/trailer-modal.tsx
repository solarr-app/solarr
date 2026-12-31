import { useId, useState } from 'react'

import { useTranslate } from '../../i18n/i18n-context'
import { Icon, ModalDialog } from '../../ui'

export type TrailerModalProps = {
  isOpen: boolean
  /** The title the trailer is of. */
  title: string
  /** A YouTube video key, as the host checked it. */
  trailerId: string
  onClose: () => void
}

/**
 * A title's trailer, behind a gate: nothing is asked of YouTube until the reader
 * presses play, and closing takes the player away again.
 */
export function TrailerModal({ isOpen, onClose, ...asked }: Readonly<TrailerModalProps>) {
  const t = useTranslate()
  const privacyId = useId()
  const [playing, setPlaying] = useState<string | null>(null)
  // The trailer last opened. The dialog is still in view while it goes away,
  // and by then its parent may have none.
  const [shown, setShown] = useState(asked)
  if (isOpen && (shown.trailerId !== asked.trailerId || shown.title !== asked.title)) {
    setShown(asked)
    setPlaying(null)
  }
  const [wasOpen, setWasOpen] = useState(isOpen)
  if (wasOpen !== isOpen) {
    setWasOpen(isOpen)
    // Opened again, it asks again.
    if (isOpen) setPlaying(null)
  }
  const { title, trailerId } = isOpen ? asked : shown
  const name = t('requests.trailer.title', { title })
  return (
    <ModalDialog
      isOpen={isOpen}
      onOpenChange={(open) => {
        if (!open) onClose()
      }}
      title={name}
    >
      {playing === trailerId ? (
        // Focus goes to the frame's box, not into the player: a key pressed
        // inside another site's frame, Escape too, never reaches this page.
        <div
          className="aspect-video w-full overflow-hidden rounded-md bg-surface-sunken outline-none"
          ref={focusOnMount}
          tabIndex={-1}
        >
          {/* The player stops at once; its box stays until the dialog is gone. */}
          {isOpen ? (
            <iframe
              allow="autoplay; encrypted-media; fullscreen; picture-in-picture"
              className="size-full border-0"
              referrerPolicy="strict-origin-when-cross-origin"
              src={`https://www.youtube-nocookie.com/embed/${trailerId}?autoplay=1`}
              title={name}
            />
          ) : null}
        </div>
      ) : (
        <div className="flex min-h-48 w-full flex-col items-center justify-center gap-3 rounded-md bg-surface-sunken p-4 text-center sm:aspect-video">
          <button
            aria-describedby={privacyId}
            className="group flex cursor-pointer flex-col items-center justify-center gap-3 rounded-md p-2 outline-none focus-visible:ring-2 focus-visible:ring-accent"
            onClick={() => setPlaying(trailerId)}
            type="button"
          >
            <span className="flex size-14 items-center justify-center rounded-full bg-accent text-fg-on-accent shadow-raised transition-colors ease-standard duration-[var(--solarr-duration-fast)] group-hover:bg-accent-hover">
              <Icon className="size-7" filled name="play" />
            </span>
            {/* Read as the button's description, not as part of its name. */}
            <span
              aria-hidden="true"
              className="max-w-prose text-body text-fg-secondary"
              id={privacyId}
            >
              {t('requests.trailer.privacy')}
            </span>
            <span className="inline-flex min-h-control items-center justify-center rounded-sm border border-accent bg-accent px-3 py-0.5 text-body font-medium text-fg-on-accent shadow-raised transition-colors ease-standard duration-[var(--solarr-duration-fast)] group-hover:border-accent-hover group-hover:bg-accent-hover">
              {t('requests.trailer.play')}
            </span>
          </button>
        </div>
      )}
      <a
        className="mt-3 inline-flex min-h-control w-fit items-center text-body text-accent underline"
        href={`https://www.youtube.com/watch?v=${trailerId}`}
        rel="noreferrer noopener"
        target="_blank"
      >
        {t('requests.trailer.openExternal')}
      </a>
    </ModalDialog>
  )
}

function focusOnMount(element: HTMLElement | null) {
  element?.focus()
}

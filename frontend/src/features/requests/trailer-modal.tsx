import { useState } from 'react'

import { useTranslate } from '../../i18n/i18n-context'
import { Button, Icon, ModalDialog } from '../../ui'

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
export function TrailerModal({ isOpen, onClose, title, trailerId }: Readonly<TrailerModalProps>) {
  const t = useTranslate()
  const [playing, setPlaying] = useState<string | null>(null)
  if (!isOpen && playing !== null) setPlaying(null)
  const name = t('requests.trailer.title', { title })
  return (
    <ModalDialog
      isOpen={isOpen}
      onOpenChange={(open) => {
        if (!open) onClose()
      }}
      title={name}
    >
      {isOpen && playing === trailerId ? (
        // Focus goes to the frame's box, not into the player: a key pressed
        // inside another site's frame, Escape too, never reaches this page.
        <div
          className="aspect-video w-full overflow-hidden rounded-md bg-surface-sunken outline-none"
          ref={focusOnMount}
          tabIndex={-1}
        >
          <iframe
            allow="encrypted-media; fullscreen; picture-in-picture"
            className="size-full border-0"
            referrerPolicy="strict-origin-when-cross-origin"
            src={`https://www.youtube-nocookie.com/embed/${trailerId}`}
            title={name}
          />
        </div>
      ) : (
        <div className="flex min-h-48 w-full flex-col items-center justify-center gap-3 rounded-md bg-surface-sunken p-4 text-center sm:aspect-video">
          <span className="flex size-12 items-center justify-center rounded-full bg-accent text-fg-on-accent">
            <Icon className="size-6" filled name="play" />
          </span>
          <p className="max-w-prose text-body text-fg-secondary">{t('requests.trailer.privacy')}</p>
          <Button onPress={() => setPlaying(trailerId)} variant="primary">
            {t('requests.trailer.play')}
          </Button>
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

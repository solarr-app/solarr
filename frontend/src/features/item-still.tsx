import { useState } from 'react'

/** An item's wide still, or its empty frame; the title beside it says what it shows. */
export function ItemStill({ className, src }: Readonly<{ className: string; src: string | null }>) {
  const [failed, setFailed] = useState(false)
  return (
    <span
      aria-hidden="true"
      className={`block aspect-video overflow-hidden rounded-sm bg-surface-sunken ${className}`}
    >
      {src === null || failed ? null : (
        <img
          alt=""
          className="size-full object-cover"
          decoding="async"
          loading="lazy"
          onError={() => setFailed(true)}
          src={src}
        />
      )}
    </span>
  )
}

import { useState } from 'react'

function initialsOf(name: string): string {
  const words = name.trim().split(/\s+/u).filter(Boolean)
  if (words.length === 0) return '?'
  const first = words[0]?.[0] ?? ''
  const last = words.length > 1 ? (words.at(-1)?.[0] ?? '') : ''
  return `${first}${last}`.toUpperCase()
}

export type PersonPortraitProps = {
  className?: string | undefined
  name: string
  src: string | null
}

/** 2:3 person portrait with a calm initials fallback when missing or failed. */
export function PersonPortrait({ className, name, src }: Readonly<PersonPortraitProps>) {
  const [failedSrc, setFailedSrc] = useState<string | null>(null)
  const showImage = src !== null && failedSrc !== src
  return (
    <div
      aria-hidden="true"
      className={[
        'relative aspect-2/3 overflow-hidden rounded-md border border-border bg-surface-sunken',
        className ?? '',
      ]
        .join(' ')
        .trimEnd()}
    >
      {showImage ? (
        <img
          alt=""
          className="size-full object-cover object-top"
          decoding="async"
          loading="lazy"
          onError={() => setFailedSrc(src)}
          src={src}
        />
      ) : (
        <span className="flex size-full items-center justify-center text-heading font-semibold tracking-wide text-fg-muted select-none">
          {initialsOf(name)}
        </span>
      )}
    </div>
  )
}

import { useState } from 'react'

// `fill` takes the width of its container, for a card that is the artwork.
export const posterSizes = ['sm', 'md', 'fill'] as const

export type PosterSize = (typeof posterSizes)[number]

export type CoverAspect = 'poster' | 'square'

export type PosterProps = {
  /**
   * A same-origin poster route on this host, or null where the host said it has
   * no artwork for this title. Never a metadata provider's own URL: the browser
   * only ever loads images from Solarr itself (ADR-0038).
   */
  src: string | null
  /** The title the artwork is of. Also the placeholder's initials. */
  alt: string
  /** Cover frame ratio: 2:3 poster (default) or 1:1 square. */
  aspect?: CoverAspect
  size?: PosterSize
  className?: string
}

const widthClass: Record<PosterSize, string> = {
  fill: 'w-full',
  md: 'w-poster-md',
  sm: 'w-poster-sm',
}

const initialsClass: Record<PosterSize, string> = {
  fill: 'text-display',
  md: 'text-display',
  sm: 'text-title',
}

/**
 * The one way cover art is drawn.
 *
 * The box is always the same shape (2:3 poster or 1:1 square) whether or not
 * there is an image, and it is reserved before anything loads, so a list of
 * fifty rows never reflows as artwork arrives. A title with no poster — or one
 * whose fetch failed — gets a typographic placeholder rather than a broken-image
 * glyph, because "this host has no artwork for this" is an ordinary state and
 * not an error.
 *
 * The image carries the title as its `alt`, so it is never an unlabelled
 * graphic. The placeholder is the other way round: its initials are a visual
 * stand-in for artwork that is not there, and a reader who cannot see it has
 * lost nothing, so it is hidden from assistive technology rather than being
 * announced as two letters.
 */
export function Poster({ alt, aspect = 'poster', className, size = 'sm', src }: PosterProps) {
  const [failed, setFailed] = useState<string | null>(null)
  const usable = src !== null && failed !== src
  return (
    <div
      className={[
        'relative shrink-0 overflow-hidden border border-border bg-surface-sunken shadow-raised',
        size === 'sm' ? 'rounded-sm' : 'rounded-md',
        aspect === 'square' ? 'aspect-square' : 'aspect-[2/3]',
        widthClass[size],
        className ?? '',
      ]
        .join(' ')
        .trimEnd()}
      data-poster={usable ? 'image' : 'placeholder'}
    >
      {usable ? (
        <img
          alt={alt}
          className="h-full w-full object-cover"
          decoding="async"
          // Fifty rows must not be fifty requests before the page is usable.
          loading="lazy"
          // A host that has the record but not the bytes — an unreachable
          // provider CDN — falls back to the placeholder rather than leaving
          // the reader a broken image they cannot act on.
          onError={() => setFailed(src)}
          src={src}
        />
      ) : (
        <span
          aria-hidden="true"
          className={[
            'flex h-full w-full items-center justify-center font-semibold tracking-wide text-fg-muted',
            initialsClass[size],
          ].join(' ')}
        >
          {initials(alt)}
        </span>
      )}
    </div>
  )
}

const graphemes = new Intl.Segmenter(undefined, { granularity: 'grapheme' })

/**
 * Up to two leading characters of a title.
 *
 * Segmented rather than indexed: the first *character* of a title is not its
 * first UTF-16 unit or even its first code point, and cutting one in half is
 * how a placeholder for a Devanagari or emoji-bearing title becomes mojibake.
 */
function initials(title: string): string {
  const words = title.split(/\s+/u).filter((word) => word.length > 0)
  return words
    .slice(0, 2)
    .map((word) => [...graphemes.segment(word)][0]?.segment ?? '')
    .join('')
    .toLocaleUpperCase()
}

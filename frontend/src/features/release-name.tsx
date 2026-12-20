import { Fragment } from 'react'

/**
 * A release name, which has no spaces to wrap at: it may break after its own
 * separators, and inside a word only when one alone is wider than its box.
 */
export function ReleaseName({ children }: Readonly<{ children: string }>) {
  const parts = children.split(/(?<=[._-])/u)
  return (
    <span className="min-w-0 [overflow-wrap:anywhere]">
      {parts.map((part, index) => (
        <Fragment key={parts.slice(0, index).join('').length}>
          {index === 0 ? null : <wbr />}
          {part}
        </Fragment>
      ))}
    </span>
  )
}

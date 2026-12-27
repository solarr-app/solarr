import { Fragment, type ReactNode } from 'react'

type Block =
  | { kind: 'heading'; text: string }
  | { kind: 'paragraph'; text: string }
  | { kind: 'list'; items: string[] }

/**
 * The Markdown a changelog section uses (docs/changelog): headings, lists and
 * paragraphs whose lines wrap in the source. A nested list reads as one list.
 */
function blocks(source: string): Block[] {
  const found: Block[] = []
  // What an unmarked line continues. After a blank line only an indented one
  // continues, and only a list item.
  let blank = false
  let open: 'none' | 'paragraph' | 'item' = 'none'
  for (const line of source.split(/\r?\n/)) {
    const text = line.trim()
    const last = found.at(-1)
    if (blank && (open === 'paragraph' || !/^\s/.test(line))) open = 'none'
    blank = text === ''
    const heading = /^#{1,6}\s+(.*)$/.exec(text)
    const item = /^[-*+]\s+(.*)$/.exec(text)
    if (text === '') continue
    if (heading !== null) {
      found.push({ kind: 'heading', text: heading[1] ?? '' })
      open = 'none'
    } else if (item !== null) {
      if (last?.kind === 'list') last.items.push(item[1] ?? '')
      else found.push({ items: [item[1] ?? ''], kind: 'list' })
      open = 'item'
    } else if (open === 'item' && last?.kind === 'list') {
      last.items.push(`${last.items.pop() ?? ''} ${text}`)
    } else if (open === 'paragraph' && last?.kind === 'paragraph') {
      last.text += ` ${text}`
    } else {
      found.push({ kind: 'paragraph', text })
      open = 'paragraph'
    }
  }
  return found
}

const inlinePattern =
  /`([^`]+)`|\*\*(.+?)\*\*|\*([^\s*](?:[^*]*[^\s*])?)\*|\[([^\]]+)\]\(([^)\s]+)\)/g

/**
 * Code, bold, emphasis and links. Everything else stays text, so nothing in the notes
 * can become markup, and only an https address becomes a link.
 */
function inline(source: string): ReactNode[] {
  const parts: ReactNode[] = []
  let end = 0
  for (const match of source.matchAll(inlinePattern)) {
    const [whole, code, bold, emphasis, label, address] = match
    parts.push(source.slice(end, match.index))
    if (code !== undefined) parts.push(<code className="font-mono">{code}</code>)
    else if (bold !== undefined) parts.push(<strong>{inline(bold)}</strong>)
    else if (emphasis !== undefined) parts.push(<em>{inline(emphasis)}</em>)
    else if (label !== undefined && address?.startsWith('https://') === true)
      parts.push(
        <a
          className="text-accent underline"
          href={address}
          rel="noreferrer noopener"
          target="_blank"
        >
          {inline(label)}
        </a>,
      )
    else parts.push(label === undefined ? whole : inline(label))
    end = match.index + whole.length
  }
  parts.push(source.slice(end))
  return parts.map((part, index) => <Fragment key={index}>{part}</Fragment>)
}

/** One release's notes. They are written in English, whatever the interface speaks. */
export function ReleaseNotes({ source }: Readonly<{ source: string }>) {
  return (
    <div
      className="grid min-w-0 max-w-prose gap-2 text-body-sm [overflow-wrap:anywhere]"
      dir="ltr"
      lang="en"
    >
      {blocks(source).map((block, index) => {
        if (block.kind === 'heading')
          return (
            <h5 className="mt-1 text-label text-fg-secondary" key={index}>
              {inline(block.text)}
            </h5>
          )
        if (block.kind === 'paragraph') return <p key={index}>{inline(block.text)}</p>
        return (
          <ul className="grid list-disc gap-1.5 ps-5" key={index}>
            {block.items.map((item, position) => (
              <li key={position}>{inline(item)}</li>
            ))}
          </ul>
        )
      })}
    </div>
  )
}

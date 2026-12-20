import type { Translate } from '../i18n/i18n-context'

/**
 * How a result or confirmation names what it is about.
 *
 * Titles and episode labels, never the host's keys: a person reads "Babylon 5
 * — S01E02", not the base64 item key the write addressed. A movie's one item
 * is labelled with its own title, so the label is not repeated.
 */
export function itemSubject(title: string, label: string | null | undefined): string {
  if (label === null || label === undefined || label === '') return title
  if (label.toLowerCase() === title.toLowerCase()) return title
  return `${title} — ${label}`
}

/** A title with its year, unless the title already ends in it ("Castle (2009)"). */
export function titleWithYear(title: string, year: number | null): string {
  return year === null || title.endsWith(`(${year})`) ? title : `${title} (${year})`
}

/** An item as a list names it: its label, and its own name where it has one. */
export function itemName(item: Readonly<{ label: string; name: string | null }>): string {
  return item.name ? `${item.label} · ${item.name}` : item.label
}

/**
 * How a root folder is named: its label beside its path, or the path
 * alone when it has no label. The path is what the folder is; a label never
 * stands in for it.
 */
export function rootFolderLabel(
  t: Translate,
  folder: Readonly<{ name: string | null; path: string }>,
): string {
  return folder.name === null
    ? folder.path
    : t('rootFolders.label', { name: folder.name, path: folder.path })
}

/**
 * A setting's name as a reader tells it apart: composition, padding and case
 * aside, exactly as the host's `comparable_name` reads it, so the field
 * flags no clash the host would accept and misses none it would refuse.
 *
 * The host strips Python's whitespace after NFKC and compares `casefold`. JS
 * `trim` also strips U+FEFF and keeps U+001C–U+001F and U+0085, so the set is
 * spelled out. Folding each character through upper then lower case gives
 * casefold's classes (`ς`, `ᾳ`, Cherokee, `ẞ` via `ß`), and per character
 * rather than per string, so final sigma is not context-dependent; the one
 * letter this joins that casefold keeps apart is dotless `ı`, kept as it is.
 * Letters newer than one side's Unicode version can still differ.
 */
export function comparableName(name: string): string {
  const letters = Array.from(name.normalize('NFKC'))
  let first = 0
  let last = letters.length
  while (first < last && HOST_SPACE.has(letters[first]!)) first += 1
  while (last > first && HOST_SPACE.has(letters[last - 1]!)) last -= 1
  return letters
    .slice(first, last)
    .map((letter) => (letter === 'ı' ? letter : letter.toUpperCase().toLowerCase()))
    .join('')
    .replaceAll('ß', 'ss')
}

/** What Python's `str.strip` removes once NFKC has made other spaces U+0020. */
const HOST_SPACE: ReadonlySet<string> = new Set(
  [0x09, 0x0a, 0x0b, 0x0c, 0x0d, 0x1c, 0x1d, 0x1e, 0x1f, 0x20, 0x85, 0x1680, 0x2028, 0x2029].map(
    (point) => String.fromCodePoint(point),
  ),
)

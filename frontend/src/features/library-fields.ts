import { useQuery } from '@tanstack/react-query'

import { libraryFieldsQuery, type LibraryFieldSpec } from '../api/queries'
import type { MessageKey } from '../i18n/catalog'

/**
 * The Library fields this client can name and draw (walkthrough R06).
 *
 * The host's catalog (`GET /api/v1/library/fields`) says which fields exist and
 * what the host can do with each: sort the whole library by it, filter by it.
 * This list is only what the client has words and formatting for. A field the
 * host adds before the client learns it is left out rather than drawn without a
 * label, and a field the host stops offering disappears from every choice.
 */
export const libraryFieldIds = [
  'title',
  'year',
  'kind',
  'items',
  'files',
  'missing',
  'monitored',
  'size',
  'profile',
  'status',
  'network',
  'release',
  'aired',
  'rating',
  'path',
  'added',
  'author',
  'narrator',
  'runtime',
] as const

export type LibraryFieldId = (typeof libraryFieldIds)[number]

export type LibraryField = Omit<LibraryFieldSpec, 'id'> & { id: LibraryFieldId }

const known: ReadonlySet<string> = new Set(libraryFieldIds)

export function isLibraryFieldId(value: string): value is LibraryFieldId {
  return known.has(value)
}

/** Narrow a catalog to fields applicable to one presentation kind (excluding `kind` itself). */
export function fieldsForKind(
  fields: readonly LibraryField[],
  kind: string | undefined,
): readonly LibraryField[] {
  if (kind === undefined) return fields
  return fields.filter(
    (field) =>
      field.id !== 'kind' && (field.mediaKinds === null || field.mediaKinds.includes(kind)),
  )
}

/** Each field's name as a column header or option label. */
export const fieldLabelKeys: Readonly<Record<LibraryFieldId, MessageKey>> = {
  added: 'library.column.added',
  aired: 'library.column.aired',
  author: 'library.column.author',
  files: 'library.column.files',
  items: 'library.column.items',
  kind: 'library.column.kind',
  missing: 'library.column.missing',
  monitored: 'library.column.monitored',
  narrator: 'library.column.narrator',
  network: 'library.column.network',
  path: 'library.column.path',
  profile: 'library.column.profile',
  rating: 'library.column.rating',
  release: 'library.column.release',
  runtime: 'library.column.runtime',
  size: 'library.column.size',
  status: 'library.column.status',
  title: 'library.column.title',
  year: 'library.column.year',
}

/** Each field as it reads inside a sentence ("Sorted by size on disk"). */
export const fieldSentenceKeys: Readonly<Record<LibraryFieldId, MessageKey>> = {
  added: 'library.order.field.added',
  aired: 'library.order.field.aired',
  author: 'library.order.field.author',
  files: 'library.order.field.files',
  items: 'library.order.field.items',
  kind: 'library.order.field.kind',
  missing: 'library.order.field.missing',
  monitored: 'library.order.field.monitored',
  narrator: 'library.order.field.narrator',
  network: 'library.order.field.network',
  path: 'library.order.field.path',
  profile: 'library.order.field.profile',
  rating: 'library.order.field.rating',
  release: 'library.order.field.release',
  runtime: 'library.order.field.runtime',
  size: 'library.order.field.size',
  status: 'library.order.field.status',
  title: 'library.order.field.title',
  year: 'library.order.field.year',
}

/**
 * The host's catalog, narrowed to the fields this client can draw, in the
 * host's order. Empty while it loads or when it cannot be read: a page then
 * offers no sort but the one in force rather than guessing what the host can do.
 */
export function useLibraryFields(): readonly LibraryField[] {
  const catalog = useQuery(libraryFieldsQuery())
  return (catalog.data ?? []).flatMap((field) =>
    isLibraryFieldId(field.id) ? [{ ...field, id: field.id }] : [],
  )
}

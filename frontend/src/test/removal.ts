import type {
  LibraryRemovalResponse,
  LibraryRemovalTitleResponse,
} from '../api/generated/types.gen'

/** One title of a background removal as the host answers it. */
export function removalTitle(
  target: string,
  title: string,
  overrides: Partial<LibraryRemovalTitleResponse> = {},
): LibraryRemovalTitleResponse {
  const [owner = '', key = ''] = target.split('/')
  return {
    error: null,
    failed_files: [],
    files_done: 0,
    files_total: 0,
    key,
    owner,
    state: 'pending',
    target,
    title,
    ...overrides,
  }
}

/** A background removal as the host answers it, its counts taken from its titles. */
export function removal(
  id: string,
  state: LibraryRemovalResponse['state'],
  titles: LibraryRemovalTitleResponse[],
): LibraryRemovalResponse {
  return {
    created: '2026-12-27T12:00:00+00:00',
    delete_files: true,
    ended: state === 'finished' ? '2026-12-27T12:01:00+00:00' : null,
    failed: titles.filter((title) => title.state === 'failed').length,
    id,
    removed: titles.filter((title) => title.state === 'removed').length,
    state,
    titles,
    total: titles.length,
  }
}

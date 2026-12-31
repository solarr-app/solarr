/**
 * Where a page points an `<img>` for cover art.
 *
 * An image `src` is the browser's own request, not a `fetch` this client makes,
 * so these two routes cannot go through the generated SDK's request functions
 * the way every other read does — there is no response for the page to hold.
 * What they do use is the SDK's own URL builder, so the path templates and the
 * escaping of an opaque owner, key or identifier stay the generated client's
 * job rather than being restated by hand here.
 *
 * Both URLs are same-origin by construction. That is the whole point: the host
 * fetches, caches and serves artwork itself, and the browser is never handed a
 * metadata provider's CDN address (ADR-0038).
 */

import { client } from './generated/client.gen'
import { hostBaseUrl } from './deployment'

/** The cover art for one library target, addressed by its two opaque halves. */
export function targetPosterUrl(owner: string, key: string): string {
  return client.buildUrl({
    baseUrl: hostBaseUrl(),
    path: { key, owner },
    url: '/api/v1/library/{owner}/{key}/poster',
  })
}

/** The cover art for one discovered title, addressed by the identifier it was found by. */
export function candidatePosterUrl(namespace: string, id: string): string {
  return client.buildUrl({
    baseUrl: hostBaseUrl(),
    path: { identifier: id, namespace },
    url: '/api/v1/metadata/{namespace}/{identifier}/poster',
  })
}

/** The cover art for one requestable title, served under the Requester's own area. */
export function requestablePosterUrl(kind: string, namespace: string, value: string): string {
  return client.buildUrl({
    baseUrl: hostBaseUrl(),
    path: { kind, namespace, value },
    url: '/api/v1/requests/titles/{kind}/{namespace}/{value}/poster',
  })
}

/** The wide art behind one requestable title, served under the Requester's own area. */
export function requestableBackdropUrl(kind: string, namespace: string, value: string): string {
  return client.buildUrl({
    baseUrl: hostBaseUrl(),
    path: { kind, namespace, value },
    url: '/api/v1/requests/titles/{kind}/{namespace}/{value}/backdrop',
  })
}

/** The portrait of one person, served under the Requester's own area. */
export function requestablePersonImageUrl(namespace: string, value: string): string {
  return client.buildUrl({
    baseUrl: hostBaseUrl(),
    path: { namespace, value },
    url: '/api/v1/requests/people/{namespace}/{value}/image',
  })
}

/** A still of one item of a requestable part, served under the Requester's own area. */
export function requestablePartItemImageUrl(
  title: Readonly<{ kind: string; namespace: string; value: string }>,
  partKey: string,
  code: string,
): string {
  const { kind, namespace, value } = title
  return client.buildUrl({
    baseUrl: hostBaseUrl(),
    path: { code, kind, namespace, part_key: partKey, value },
    url: '/api/v1/requests/titles/{kind}/{namespace}/{value}/parts/{part_key}/items/{code}/image',
  })
}

/** A still of one item of a library target, by the item's opaque key. */
export function targetItemImageUrl(owner: string, key: string, item: string): string {
  return client.buildUrl({
    baseUrl: hostBaseUrl(),
    path: { item, key, owner },
    url: '/api/v1/library/{owner}/{key}/items/{item}/image',
  })
}

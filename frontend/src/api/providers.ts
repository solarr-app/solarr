/**
 * The plugin kinds, as one table the pages iterate.
 *
 * Every kind has the same six operations, and the host names them per kind
 * (`addIndexer`, `addDownloadClient`) so a generated client reads them as the
 * separate calls they are. The registry is where that naming stops: a page
 * renders "the providers of this kind" once, and another kind is one more entry
 * here rather than another copy of a settings page.
 *
 * Nothing in this table describes what a provider is configured with. That is
 * the manifest's job, read from the host at run time (ADR-0018), so no field
 * list for any concrete plugin exists in the browser.
 */

import {
  addDownloadClient,
  addIndexer,
  addMetadataProvider,
  addMediaServer,
  addNotifier,
  listDownloadClients,
  listIndexers,
  listMetadataProviders,
  listMediaServers,
  listNotifiers,
  removeDownloadClient,
  removeIndexer,
  removeMetadataProvider,
  removeMediaServer,
  removeNotifier,
  testDownloadClient,
  testIndexer,
  testMetadataProvider,
  testMediaServer,
  testNotifier,
  updateDownloadClient,
  updateIndexer,
  updateMetadataProvider,
  updateMediaServer,
  updateNotifier,
} from './generated/sdk.gen'

/** The host's own kind words, as `/api/v1/plugins?kind=` accepts them. */
export const providerKinds = [
  'indexer',
  'download-client',
  'metadata-provider',
  'media-server',
  'notifier',
] as const

export type ProviderKind = (typeof providerKinds)[number]

type ProviderOperations = {
  list: typeof listIndexers
  add: typeof addIndexer
  update: typeof updateIndexer
  remove: typeof removeIndexer
  test: typeof testIndexer
}

const operations: Readonly<Record<ProviderKind, ProviderOperations>> = {
  'download-client': {
    add: addDownloadClient,
    list: listDownloadClients,
    remove: removeDownloadClient,
    test: testDownloadClient,
    update: updateDownloadClient,
  },
  indexer: {
    add: addIndexer,
    list: listIndexers,
    remove: removeIndexer,
    test: testIndexer,
    update: updateIndexer,
  },
  'metadata-provider': {
    add: addMetadataProvider,
    list: listMetadataProviders,
    remove: removeMetadataProvider,
    test: testMetadataProvider,
    update: updateMetadataProvider,
  },
  'media-server': {
    add: addMediaServer,
    list: listMediaServers,
    remove: removeMediaServer,
    test: testMediaServer,
    update: updateMediaServer,
  },
  notifier: {
    add: addNotifier,
    list: listNotifiers,
    remove: removeNotifier,
    test: testNotifier,
    update: updateNotifier,
  },
}

export function providerOperations(kind: ProviderKind): ProviderOperations {
  return operations[kind]
}

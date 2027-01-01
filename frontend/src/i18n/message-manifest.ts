import { defineMessage } from '@lingui/core/macro'

/**
 * Extraction-only Lingui message manifest. Runtime code imports compiled catalogs.
 *
 * The English source catalog. Every visible string in the application comes
 * from here, so a new locale is a new catalog rather than a code change.
 *
 * Keys are grouped by surface. Placeholders use `{name}` and are preserved by
 * every locale transform, including the pseudo-locale.
 */
export const messageDescriptors = {
  'folderBrowser.enter': defineMessage({ id: 'folderBrowser.enter', message: 'Enter path' }),
  'folderBrowser.back': defineMessage({ id: 'folderBrowser.back', message: 'Back to folders' }),
  'folderBrowser.breadcrumbs': defineMessage({
    id: 'folderBrowser.breadcrumbs',
    message: 'Folder path',
  }),
  'folderBrowser.root': defineMessage({ id: 'folderBrowser.root', message: 'Server root' }),
  'folderBrowser.selection': defineMessage({
    id: 'folderBrowser.selection',
    message: 'Selected folder',
  }),

  'folderBrowser.unopened': defineMessage({
    id: 'folderBrowser.unopened',
    message: 'Press Go to open this location before selecting a folder.',
  }),
  'folderBrowser.browse': defineMessage({ id: 'folderBrowser.browse', message: 'Browse…' }),
  'folderBrowser.title': defineMessage({ id: 'folderBrowser.title', message: 'Choose a folder' }),
  'folderBrowser.description': defineMessage({
    id: 'folderBrowser.description',
    message: 'Choose where Solarr will store your media. These folders are on the Solarr server.',
  }),
  'folderBrowser.location': defineMessage({
    id: 'folderBrowser.location',
    message: 'Folder location',
  }),
  'folderBrowser.go': defineMessage({ id: 'folderBrowser.go', message: 'Go' }),
  'folderBrowser.filter': defineMessage({
    id: 'folderBrowser.filter',
    message: 'Find a folder',
  }),
  'folderBrowser.pending': defineMessage({ id: 'folderBrowser.pending', message: 'folders' }),
  'folderBrowser.empty': defineMessage({
    id: 'folderBrowser.empty',
    message: 'No subfolders.',
  }),
  'folderBrowser.noMatches': defineMessage({
    id: 'folderBrowser.noMatches',
    message: 'No folders match this filter.',
  }),
  'folderBrowser.open': defineMessage({ id: 'folderBrowser.open', message: 'Open {name}' }),
  'folderBrowser.select': defineMessage({ id: 'folderBrowser.select', message: 'Select folder' }),
  'folderBrowser.cancel': defineMessage({ id: 'folderBrowser.cancel', message: 'Cancel' }),
  'folderBrowser.readonly': defineMessage({
    id: 'folderBrowser.readonly',
    message: 'Solarr cannot write to this folder. Choose a writable location.',
  }),
  'folderBrowser.truncated': defineMessage({
    id: 'folderBrowser.truncated',
    message:
      'Some folders could not be listed. Enter a more specific path if the folder you need is missing.',
  }),

  'appearance.density': defineMessage({ id: 'appearance.density', message: 'Density' }),
  'appearance.density.comfortable': defineMessage({
    id: 'appearance.density.comfortable',
    message: 'Comfortable',
  }),
  'appearance.density.compact': defineMessage({
    id: 'appearance.density.compact',
    message: 'Compact',
  }),
  'appearance.theme': defineMessage({ id: 'appearance.theme', message: 'Theme' }),
  'appearance.theme.dark': defineMessage({ id: 'appearance.theme.dark', message: 'Dark' }),
  'appearance.theme.high-contrast': defineMessage({
    id: 'appearance.theme.high-contrast',
    message: 'High contrast',
  }),
  'appearance.theme.light': defineMessage({ id: 'appearance.theme.light', message: 'Light' }),
  'appearance.theme.system': defineMessage({
    id: 'appearance.theme.system',
    message: 'Match system',
  }),
  'appearance.title': defineMessage({ id: 'appearance.title', message: 'Appearance' }),
  'appearance.description': defineMessage({
    id: 'appearance.description',
    message:
      'Saved on this browser only, so each browser you use can look its own way. Changes apply at once.',
  }),
  'brand.home': defineMessage({ id: 'brand.home', message: 'Solarr home' }),
  'brand.name': defineMessage({ id: 'brand.name', message: 'Solarr' }),
  'host.apiKey': defineMessage({ id: 'host.apiKey', message: 'API key' }),
  'host.apiKeyHint': defineMessage({
    id: 'host.apiKeyHint',
    message: 'Use the key configured for this Solarr host.',
  }),
  'host.connect': defineMessage({ id: 'host.connect', message: 'Connect to this host' }),
  'host.connecting': defineMessage({ id: 'host.connecting', message: 'Connecting…' }),
  'host.invalidKey': defineMessage({
    id: 'host.invalidKey',
    message: 'That key could not open this Solarr host.',
  }),
  'host.title': defineMessage({ id: 'host.title', message: 'Host status' }),
  'library.itemCount': defineMessage({
    id: 'library.itemCount',
    message: '{count, plural, one {# item} other {# items}}',
  }),
  'library.empty': defineMessage({
    id: 'library.empty',
    message: 'No titles match this view.',
  }),
  'library.emptyLibrary.title': defineMessage({
    id: 'library.emptyLibrary.title',
    message: 'Nothing in the library yet',
  }),
  'library.emptyLibrary.description': defineMessage({
    id: 'library.emptyLibrary.description',
    message: 'Add a movie or series to start filling it.',
  }),
  'library.emptyLibrary.add': defineMessage({
    id: 'library.emptyLibrary.add',
    message: 'Add a title',
  }),
  'library.emptyTab.title': defineMessage({
    id: 'library.emptyTab.title',
    message: 'No {kind} in your library yet',
  }),
  'library.emptyTab.description': defineMessage({
    id: 'library.emptyTab.description',
    message: 'Add one to see it here.',
  }),
  'library.kind.label': defineMessage({
    id: 'library.kind.label',
    message: 'Media type',
  }),
  'library.kind.switch.movie': defineMessage({
    id: 'library.kind.switch.movie',
    message: 'Movies',
  }),
  'library.kind.switch.series': defineMessage({
    id: 'library.kind.switch.series',
    message: 'TV',
  }),
  'library.kind.switch.audiobook': defineMessage({
    id: 'library.kind.switch.audiobook',
    message: 'Audiobooks',
  }),
  'library.monitored': defineMessage({ id: 'library.monitored', message: 'Monitored' }),
  'library.notMonitored': defineMessage({ id: 'library.notMonitored', message: 'Not monitored' }),
  'library.title': defineMessage({ id: 'library.title', message: 'Combined library' }),
  'library.total': defineMessage({
    id: 'library.total',
    message: '{count, plural, one {# title} other {# titles}}',
  }),
  'library.more': defineMessage({ id: 'library.more', message: 'Show more titles' }),
  'library.more.loading': defineMessage({
    id: 'library.more.loading',
    message: 'Loading more titles…',
  }),
  'library.more.failed': defineMessage({
    id: 'library.more.failed',
    message: 'More titles could not be loaded.',
  }),
  'library.more.retry': defineMessage({ id: 'library.more.retry', message: 'Try again' }),
  'library.more.end': defineMessage({
    id: 'library.more.end',
    message: '{count, plural, one {The # title is shown} other {All # titles are shown}}',
  }),
  'page.library.title': defineMessage({ id: 'page.library.title', message: 'Library' }),
  'nav.cleanup': defineMessage({ id: 'nav.cleanup', message: 'Cleanup' }),
  'page.cleanup.title': defineMessage({ id: 'page.cleanup.title', message: 'Cleanup' }),
  'cleanup.title': defineMessage({ id: 'cleanup.title', message: 'Cleanup review' }),
  'cleanup.description': defineMessage({
    id: 'cleanup.description',
    message: 'Find older titles with no recorded viewing across every Jellyfin account.',
  }),
  'cleanup.description.books': defineMessage({
    id: 'cleanup.description.books',
    message:
      'Find older audiobooks with no recorded listening across every Audiobookshelf account.',
  }),
  'cleanup.boundary': defineMessage({
    id: 'cleanup.boundary',
    message:
      'This review never deletes files, changes monitoring, removes torrents or writes to Jellyfin. Every result needs a complete, current scan.',
  }),
  'cleanup.boundary.books': defineMessage({
    id: 'cleanup.boundary.books',
    message:
      'This review never deletes files, changes monitoring, removes torrents or writes to Audiobookshelf. Every result needs a complete, current scan.',
  }),
  'cleanup.pending': defineMessage({ id: 'cleanup.pending', message: 'cleanup setup' }),
  'cleanup.setup.title': defineMessage({
    id: 'cleanup.setup.title',
    message: 'Connect a media server first',
  }),
  'cleanup.setup.description': defineMessage({
    id: 'cleanup.setup.description',
    message: 'Cleanup review needs an available Jellyfin connection configured on this host.',
  }),
  'cleanup.setup.description.any': defineMessage({
    id: 'cleanup.setup.description.any',
    message: 'Cleanup review needs an available media-server connection configured on this host.',
  }),
  'cleanup.setup.action': defineMessage({ id: 'cleanup.setup.action', message: 'Set up Jellyfin' }),
  'cleanup.setup.action.any': defineMessage({
    id: 'cleanup.setup.action.any',
    message: 'Set up a media server',
  }),
  'cleanup.connector': defineMessage({ id: 'cleanup.connector', message: 'Jellyfin connection' }),
  'cleanup.connector.books': defineMessage({
    id: 'cleanup.connector.books',
    message: 'Audiobookshelf connection',
  }),
  'cleanup.age': defineMessage({ id: 'cleanup.age', message: 'Older than (days)' }),
  'cleanup.age.invalid': defineMessage({
    id: 'cleanup.age.invalid',
    message: 'Enter a whole number from 1 to 36,500.',
  }),
  'cleanup.scan': defineMessage({ id: 'cleanup.scan', message: 'Scan' }),
  'cleanup.scanning': defineMessage({ id: 'cleanup.scanning', message: 'Starting scan…' }),
  'cleanup.scan.pending': defineMessage({ id: 'cleanup.scan.pending', message: 'the scan' }),
  'cleanup.scan.subject': defineMessage({ id: 'cleanup.scan.subject', message: 'cleanup scan' }),
  'cleanup.scan.failed': defineMessage({
    id: 'cleanup.scan.failed',
    message: 'The scan did not start',
  }),
  'cleanup.scan.unknown.title': defineMessage({
    id: 'cleanup.scan.unknown.title',
    message: 'Scan start unconfirmed',
  }),
  'cleanup.scan.unknown.description': defineMessage({
    id: 'cleanup.scan.unknown.description',
    message:
      'The response was lost, so Solarr may still be scanning. Older results are hidden while recent scans are checked.',
  }),
  'cleanup.scan.unknown.check': defineMessage({
    id: 'cleanup.scan.unknown.check',
    message: 'Check recent scans',
  }),
  'cleanup.results.title': defineMessage({
    id: 'cleanup.results.title',
    message: 'Review results',
  }),
  'cleanup.empty': defineMessage({ id: 'cleanup.empty', message: 'No scan yet' }),
  'cleanup.empty.description': defineMessage({
    id: 'cleanup.empty.description',
    message: 'Choose a connection and age, then scan to create a review snapshot.',
  }),
  'cleanup.expired': defineMessage({ id: 'cleanup.expired', message: 'Last scan expired' }),
  'cleanup.expired.description': defineMessage({
    id: 'cleanup.expired.description',
    message:
      'Its activity snapshot was valid until {date}. Scan again to review current candidates.',
  }),
  'cleanup.scan.receipt': defineMessage({
    id: 'cleanup.scan.receipt',
    message: 'the scan receipt',
  }),
  'cleanup.scan.state.queued': defineMessage({
    id: 'cleanup.scan.state.queued',
    message: 'Queued',
  }),
  'cleanup.scan.state.running': defineMessage({
    id: 'cleanup.scan.state.running',
    message: 'Scanning',
  }),
  'cleanup.scan.state.completed': defineMessage({
    id: 'cleanup.scan.state.completed',
    message: 'Completed',
  }),
  'cleanup.scan.state.failed': defineMessage({
    id: 'cleanup.scan.state.failed',
    message: 'Failed',
  }),
  'cleanup.scan.state.interrupted': defineMessage({
    id: 'cleanup.scan.state.interrupted',
    message: 'Interrupted',
  }),
  'cleanup.scan.created': defineMessage({ id: 'cleanup.scan.created', message: 'Started {date}' }),
  'cleanup.scan.complete': defineMessage({
    id: 'cleanup.scan.complete',
    message:
      'Reviewed {rows} titles across {accounts} Jellyfin accounts, including disabled accounts.',
  }),
  'cleanup.scan.complete.books': defineMessage({
    id: 'cleanup.scan.complete.books',
    message:
      'Reviewed {rows} titles across {accounts} Audiobookshelf accounts, including disabled accounts.',
  }),
  'cleanup.scan.threshold': defineMessage({
    id: 'cleanup.scan.threshold',
    message: 'Reviewed titles older than {days} days.',
  }),
  'cleanup.scan.freshUntil': defineMessage({
    id: 'cleanup.scan.freshUntil',
    message: 'Snapshot current until {date}.',
  }),
  'cleanup.filter.preset': defineMessage({ id: 'cleanup.filter.preset', message: 'Library' }),
  'cleanup.sizeCaveat': defineMessage({
    id: 'cleanup.sizeCaveat',
    message:
      "Size on disk totals a title's files as Solarr records them. Hardlinks may share storage, so this is not guaranteed reclaimable space.",
  }),
  'cleanup.filter.status': defineMessage({ id: 'cleanup.filter.status', message: 'Review status' }),
  'cleanup.filter.sort': defineMessage({ id: 'cleanup.filter.sort', message: 'Sort by' }),
  'cleanup.filter.direction': defineMessage({
    id: 'cleanup.filter.direction',
    message: 'Direction',
  }),
  'cleanup.preset.all': defineMessage({
    id: 'cleanup.preset.all',
    message: 'Movies, series and anime',
  }),
  'cleanup.preset.all.books': defineMessage({
    id: 'cleanup.preset.all.books',
    message: 'Movies, series, anime and audiobooks',
  }),
  'cleanup.preset.movies': defineMessage({ id: 'cleanup.preset.movies', message: 'Movies' }),
  'cleanup.preset.series': defineMessage({ id: 'cleanup.preset.series', message: 'Series' }),
  'cleanup.preset.anime': defineMessage({ id: 'cleanup.preset.anime', message: 'Anime' }),
  'cleanup.preset.audiobooks': defineMessage({
    id: 'cleanup.preset.audiobooks',
    message: 'Audiobooks',
  }),
  'cleanup.status.all': defineMessage({ id: 'cleanup.status.all', message: 'All results' }),
  'cleanup.status.candidate': defineMessage({
    id: 'cleanup.status.candidate',
    message: 'Review candidates',
  }),
  'cleanup.status.excluded': defineMessage({ id: 'cleanup.status.excluded', message: 'Excluded' }),
  'cleanup.status.protected': defineMessage({
    id: 'cleanup.status.protected',
    message: 'Protected',
  }),
  'cleanup.status.watched': defineMessage({
    id: 'cleanup.status.watched',
    message: 'Viewing recorded',
  }),
  'cleanup.status.watched.books': defineMessage({
    id: 'cleanup.status.watched.books',
    message: 'Listening recorded',
  }),
  'cleanup.status.young': defineMessage({ id: 'cleanup.status.young', message: 'Recently added' }),
  'cleanup.status.unknown': defineMessage({ id: 'cleanup.status.unknown', message: 'Unknown' }),
  'cleanup.status.unmatched': defineMessage({
    id: 'cleanup.status.unmatched',
    message: 'Unmatched',
  }),
  'cleanup.status.ambiguous': defineMessage({
    id: 'cleanup.status.ambiguous',
    message: 'Ambiguous',
  }),
  'cleanup.status.stale': defineMessage({ id: 'cleanup.status.stale', message: 'Stale' }),
  'cleanup.status.unavailable': defineMessage({
    id: 'cleanup.status.unavailable',
    message: 'Unavailable',
  }),
  'cleanup.sort.title': defineMessage({ id: 'cleanup.sort.title', message: 'Title' }),
  'cleanup.sort.age': defineMessage({ id: 'cleanup.sort.age', message: 'Age' }),
  'cleanup.sort.size': defineMessage({ id: 'cleanup.sort.size', message: 'Size on disk' }),
  'cleanup.direction.asc': defineMessage({ id: 'cleanup.direction.asc', message: 'Ascending' }),
  'cleanup.direction.desc': defineMessage({ id: 'cleanup.direction.desc', message: 'Descending' }),
  'cleanup.candidates.pending': defineMessage({
    id: 'cleanup.candidates.pending',
    message: 'cleanup results',
  }),
  'cleanup.candidates.empty': defineMessage({
    id: 'cleanup.candidates.empty',
    message: 'No results match this view',
  }),
  'cleanup.candidates.empty.description': defineMessage({
    id: 'cleanup.candidates.empty.description',
    message: 'Change the review status or library filter to inspect the rest of this snapshot.',
  }),
  'cleanup.total': defineMessage({
    id: 'cleanup.total',
    message: '{count, plural, one {# result} other {# results}}',
  }),
  'cleanup.results.caption': defineMessage({
    id: 'cleanup.results.caption',
    message: 'Cleanup results',
  }),
  'cleanup.column.title': defineMessage({ id: 'cleanup.column.title', message: 'Title' }),
  'cleanup.column.review': defineMessage({ id: 'cleanup.column.review', message: 'Review' }),
  'cleanup.column.facts': defineMessage({ id: 'cleanup.column.facts', message: 'Snapshot facts' }),
  'cleanup.column.actions': defineMessage({ id: 'cleanup.column.actions', message: 'Actions' }),
  'cleanup.fact.added': defineMessage({
    id: 'cleanup.fact.added',
    message: 'Added to Jellyfin {date}',
  }),
  'cleanup.fact.added.books': defineMessage({
    id: 'cleanup.fact.added.books',
    message: 'Added to Audiobookshelf {date}',
  }),
  'cleanup.fact.addedAge': defineMessage({
    id: 'cleanup.fact.addedAge',
    message: 'Added to Jellyfin {date} ({age} ago)',
  }),
  'cleanup.fact.addedAge.books': defineMessage({
    id: 'cleanup.fact.addedAge.books',
    message: 'Added to Audiobookshelf {date} ({age} ago)',
  }),
  'cleanup.fact.files': defineMessage({
    id: 'cleanup.fact.files',
    message: '{count, plural, one {# file} other {# files}}',
  }),
  'cleanup.days': defineMessage({
    id: 'cleanup.days',
    message: '{count, plural, one {# day} other {# days}}',
  }),
  'cleanup.exclude': defineMessage({ id: 'cleanup.exclude', message: 'Exclude' }),
  'cleanup.exclude.label': defineMessage({
    id: 'cleanup.exclude.label',
    message: 'Exclude {title} from cleanup review',
  }),
  'cleanup.include': defineMessage({ id: 'cleanup.include', message: 'Include again' }),
  'cleanup.include.label': defineMessage({
    id: 'cleanup.include.label',
    message: 'Include again in cleanup review: {title}',
  }),
  'cleanup.exclusion.pending': defineMessage({
    id: 'cleanup.exclusion.pending',
    message: 'the exclusion',
  }),
  'cleanup.exclusion.subject': defineMessage({
    id: 'cleanup.exclusion.subject',
    message: 'cleanup exclusion',
  }),
  'cleanup.exclusion.failed': defineMessage({
    id: 'cleanup.exclusion.failed',
    message: 'The exclusion was not changed',
  }),
  'nav.calendar': defineMessage({ id: 'nav.calendar', message: 'Calendar' }),
  'nav.componentStates': defineMessage({
    id: 'nav.componentStates',
    message: 'Component states',
  }),
  'nav.activity': defineMessage({ id: 'nav.activity', message: 'Activity' }),
  'activity.sectionNavigation': defineMessage({
    id: 'activity.sectionNavigation',
    message: 'Activity sections',
  }),
  'nav.history': defineMessage({ id: 'nav.history', message: 'History' }),
  'nav.library': defineMessage({ id: 'nav.library', message: 'Library' }),
  'nav.queue': defineMessage({ id: 'nav.queue', message: 'Downloads' }),
  'nav.requests': defineMessage({ id: 'nav.requests', message: 'Requests' }),
  'page.requests.title': defineMessage({ id: 'page.requests.title', message: 'Requests' }),
  'page.request.title': defineMessage({ id: 'page.request.title', message: 'Request' }),
  'page.request.person': defineMessage({ id: 'page.request.person', message: 'Person' }),
  'nav.settings': defineMessage({ id: 'nav.settings', message: 'Settings' }),
  'page.componentStates.actions': defineMessage({
    id: 'page.componentStates.actions',
    message: 'Actions',
  }),
  'page.componentStates.disabled': defineMessage({
    id: 'page.componentStates.disabled',
    message: 'Disabled',
  }),
  'page.componentStates.fields': defineMessage({
    id: 'page.componentStates.fields',
    message: 'Fields',
  }),
  'page.componentStates.formats': defineMessage({
    id: 'page.componentStates.formats',
    message: 'Locale formats',
  }),
  'page.componentStates.intro': defineMessage({
    id: 'page.componentStates.intro',
    message:
      'Every shared component in every state it can reach. Switch theme, density and locale to check a change before a feature page depends on it.',
  }),
  'page.componentStates.invalid': defineMessage({
    id: 'page.componentStates.invalid',
    message: 'Invalid',
  }),
  'page.componentStates.longStrings': defineMessage({
    id: 'page.componentStates.longStrings',
    message: 'Long strings',
  }),
  'page.componentStates.states': defineMessage({
    id: 'page.componentStates.states',
    message: 'States',
  }),
  'page.componentStates.statusTones': defineMessage({
    id: 'page.componentStates.statusTones',
    message: 'Status tones',
  }),
  'page.componentStates.title': defineMessage({
    id: 'page.componentStates.title',
    message: 'Component states',
  }),
  'login.intro': defineMessage({
    id: 'login.intro',
    message: 'Sign in with your Solarr account.',
  }),
  'login.external.intro': defineMessage({
    id: 'login.external.intro',
    message: 'Sign in with your {server} account.',
  }),
  'login.title': defineMessage({ id: 'login.title', message: 'Sign in to Solarr' }),
  'page.login.title': defineMessage({ id: 'page.login.title', message: 'Sign in' }),
  'page.notFound.title': defineMessage({ id: 'page.notFound.title', message: 'Not found' }),
  'nav.wanted': defineMessage({ id: 'nav.wanted', message: 'Wanted' }),
  'page.wanted.title': defineMessage({ id: 'page.wanted.title', message: 'Wanted' }),
  'wanted.title': defineMessage({ id: 'wanted.title', message: 'Wanted' }),
  'wanted.description': defineMessage({
    id: 'wanted.description',
    message: 'Every title with a file still to find, or a better one, and how many.',
  }),
  'wanted.pending': defineMessage({ id: 'wanted.pending', message: 'what is wanted' }),
  'wanted.empty': defineMessage({
    id: 'wanted.empty',
    message: 'Nothing is wanted: every monitored item has a file that meets its profile.',
  }),
  'wanted.empty.missing': defineMessage({
    id: 'wanted.empty.missing',
    message: 'Nothing is missing: every monitored item that is out has a file.',
  }),
  'wanted.empty.cutoff': defineMessage({
    id: 'wanted.empty.cutoff',
    message: 'Nothing is below its cutoff: every file meets its profile.',
  }),
  'wanted.total': defineMessage({
    id: 'wanted.total',
    message: '{count, plural, one {# title} other {# titles}}',
  }),
  'wanted.missingOnly': defineMessage({
    id: 'wanted.missingOnly',
    message: 'No file at all',
  }),
  'wanted.cutoffUnmet': defineMessage({
    id: 'wanted.cutoffUnmet',
    message: 'Below the cutoff',
  }),
  'wanted.missing': defineMessage({
    id: 'wanted.missing',
    message: '{count, plural, one {# missing} other {# missing}}',
  }),
  'wanted.below': defineMessage({
    id: 'wanted.below',
    message: '{count, plural, one {# below the cutoff} other {# below the cutoff}}',
  }),
  'wanted.noFile': defineMessage({
    id: 'wanted.noFile',
    message: 'No file',
  }),
  'wanted.need': defineMessage({
    id: 'wanted.need',
    message: '{reason} ({size})',
  }),
  'wanted.ungrouped': defineMessage({
    id: 'wanted.ungrouped',
    message: 'Other',
  }),
  'wanted.items': defineMessage({
    id: 'wanted.items',
    message: 'What it wants',
  }),
  'wanted.items.label': defineMessage({
    id: 'wanted.items.label',
    message: 'What {title} wants',
  }),
  'wanted.search': defineMessage({
    id: 'wanted.search',
    message: 'Search',
  }),
  'wanted.search.label': defineMessage({
    id: 'wanted.search.label',
    message: 'Search for what {title} wants',
  }),
  'wanted.search.running': defineMessage({
    id: 'wanted.search.running',
    message: 'Searching',
  }),
  'wanted.search.running.label': defineMessage({
    id: 'wanted.search.running.label',
    message: '{title} is being searched for',
  }),
  'wanted.column.title': defineMessage({
    id: 'wanted.column.title',
    message: 'Title',
  }),
  'wanted.column.wants': defineMessage({
    id: 'wanted.column.wants',
    message: 'Wants',
  }),
  'wanted.column.profile': defineMessage({
    id: 'wanted.column.profile',
    message: 'Profile',
  }),
  'wanted.column.actions': defineMessage({
    id: 'wanted.column.actions',
    message: 'Actions',
  }),
  'wanted.selection.column': defineMessage({
    id: 'wanted.selection.column',
    message: 'Selected',
  }),
  'wanted.selection.select': defineMessage({
    id: 'wanted.selection.select',
    message: 'Select {title}',
  }),
  'wanted.selection.selectAll': defineMessage({
    id: 'wanted.selection.selectAll',
    message: 'Select every title shown',
  }),
  'wanted.selection.title': defineMessage({
    id: 'wanted.selection.title',
    message: 'Act on the selected titles',
  }),
  'wanted.selection.count': defineMessage({
    id: 'wanted.selection.count',
    message: '{count, plural, one {# title selected} other {# titles selected}}',
  }),
  'wanted.selection.clear': defineMessage({
    id: 'wanted.selection.clear',
    message: 'Clear the selection',
  }),
  'wanted.selection.cancel': defineMessage({
    id: 'wanted.selection.cancel',
    message: 'Back',
  }),
  'wanted.selection.search': defineMessage({
    id: 'wanted.selection.search',
    message: 'Search selected',
  }),
  'wanted.selection.search.review': defineMessage({
    id: 'wanted.selection.search.review',
    message:
      '{count, plural, one {# wanted item will be searched for} other {# wanted items will be searched for}}',
  }),
  'wanted.selection.search.scope': defineMessage({
    id: 'wanted.selection.search.scope',
    message:
      'A series is searched season by season. Matching releases are downloaded automatically.',
  }),
  'wanted.selection.search.title': defineMessage({
    id: 'wanted.selection.search.title',
    message: '{title} — {count, number}',
  }),
  'search.selection.scope': defineMessage({
    id: 'search.selection.scope',
    message:
      'Search only the selected items for missing files or upgrades allowed by their quality profiles. Matching releases are downloaded automatically.',
  }),
  'wanted.selection.search.apply': defineMessage({
    id: 'wanted.selection.search.apply',
    message: '{count, plural, one {Search # title} other {Search # titles}}',
  }),
  'wanted.selection.search.applying': defineMessage({
    id: 'wanted.selection.search.applying',
    message: 'the searches',
  }),
  'wanted.selection.search.failed': defineMessage({
    id: 'wanted.selection.search.failed',
    message: 'The searches did not run',
  }),
  'wanted.selection.search.outcome': defineMessage({
    id: 'wanted.selection.search.outcome',
    message:
      '{started, plural, one {# search} other {# searches}} started for {titles, plural, one {# title} other {# titles}}.',
  }),
  'wanted.selection.search.outcome.failed': defineMessage({
    id: 'wanted.selection.search.outcome.failed',
    message: '{title}: {error}',
  }),
  'notFound.description': defineMessage({
    id: 'notFound.description',
    message: 'This host has no page at that address. It may have moved, or the link may be wrong.',
  }),
  'notFound.home': defineMessage({ id: 'notFound.home', message: 'Go to the home page' }),
  'session.pending': defineMessage({ id: 'session.pending', message: 'Opening Solarr…' }),
  'session.unreachable': defineMessage({
    id: 'session.unreachable',
    message:
      'This host did not answer. It may be restarting, or the network between you and it is down.',
  }),
  'session.unreachableTitle': defineMessage({
    id: 'session.unreachableTitle',
    message: 'Cannot reach this host',
  }),
  'shell.closeNavigation': defineMessage({
    id: 'shell.closeNavigation',
    message: 'Close sections',
  }),
  'shell.live': defineMessage({ id: 'shell.live', message: 'Live' }),
  'shell.liveDescription': defineMessage({
    id: 'shell.liveDescription',
    message: 'This host is pushing changes to this page.',
  }),
  'shell.openNavigation': defineMessage({ id: 'shell.openNavigation', message: 'Sections' }),
  'shell.search': defineMessage({ id: 'shell.search', message: 'Search' }),
  'shell.searchPlaceholder': defineMessage({
    id: 'shell.searchPlaceholder',
    message: 'Search library, add, or jump…',
  }),
  'shell.searchHint': defineMessage({
    id: 'shell.searchHint',
    message: 'Press / or Ctrl+K to search from anywhere.',
  }),
  'shell.searchEmpty': defineMessage({
    id: 'shell.searchEmpty',
    message: 'Nothing matches that.',
  }),
  'shell.searchPending': defineMessage({ id: 'shell.searchPending', message: 'Searching…' }),
  'shell.searchFailed': defineMessage({
    id: 'shell.searchFailed',
    message: 'The library could not be searched.',
  }),
  'shell.searchResults': defineMessage({
    id: 'shell.searchResults',
    message: '{count, plural, one {# match} other {# matches}}',
  }),
  'shell.palette.quickJump': defineMessage({
    id: 'shell.palette.quickJump',
    message: 'Quick jump',
  }),
  'shell.palette.library': defineMessage({
    id: 'shell.palette.library',
    message: 'In your library',
  }),
  'shell.palette.pages': defineMessage({
    id: 'shell.palette.pages',
    message: 'Pages & Settings',
  }),
  'shell.palette.add': defineMessage({
    id: 'shell.palette.add',
    message: 'Add to library',
  }),
  'shell.palette.addPending': defineMessage({
    id: 'shell.palette.addPending',
    message: 'Searching metadata…',
  }),
  'shell.palette.addFailed': defineMessage({
    id: 'shell.palette.addFailed',
    message: 'Metadata could not be searched.',
  }),
  'shell.palette.seeAllAdd': defineMessage({
    id: 'shell.palette.seeAllAdd',
    message: 'See all results in Discover for “{term}”',
  }),
  'shell.palette.footer': defineMessage({
    id: 'shell.palette.footer',
    message: '↑↓ Navigate · ↵ Open · Esc Close',
  }),
  'shell.palette.added': defineMessage({
    id: 'shell.palette.added',
    message: 'Added {title}.',
  }),
  'shell.palette.alreadyAdded': defineMessage({
    id: 'shell.palette.alreadyAdded',
    message: '{title} is already in your library.',
  }),
  'shell.primaryNavigation': defineMessage({
    id: 'shell.primaryNavigation',
    message: 'Sections',
  }),
  'shell.reconnecting': defineMessage({ id: 'shell.reconnecting', message: 'Reconnecting' }),
  'shell.reconnectingDescription': defineMessage({
    id: 'shell.reconnectingDescription',
    message: 'Live changes have stopped arriving. This page is refreshing on its own instead.',
  }),
  'shell.appearanceLandmark': defineMessage({
    id: 'shell.appearanceLandmark',
    message: 'Appearance',
  }),
  'shell.navigationLandmark': defineMessage({
    id: 'shell.navigationLandmark',
    message: 'Sections',
  }),
  'shell.manage': defineMessage({
    id: 'shell.manage',
    message: 'Manage',
  }),
  'shell.skipToContent': defineMessage({
    id: 'shell.skipToContent',
    message: 'Skip to content',
  }),
  'state.empty.title': defineMessage({ id: 'state.empty.title', message: 'Nothing here yet' }),
  'state.error.retry': defineMessage({ id: 'state.error.retry', message: 'Try again' }),
  'state.error.title': defineMessage({ id: 'state.error.title', message: 'That did not load' }),
  'state.pending': defineMessage({ id: 'state.pending', message: 'Loading {subject}…' }),
  'status.active': defineMessage({ id: 'status.active', message: 'Working' }),
  'status.attention': defineMessage({ id: 'status.attention', message: 'Needs attention' }),
  'status.critical': defineMessage({ id: 'status.critical', message: 'Failed' }),
  'status.idle': defineMessage({ id: 'status.idle', message: 'Idle' }),
  'status.ok': defineMessage({ id: 'status.ok', message: 'Ready' }),
  'common.none': defineMessage({ id: 'common.none', message: 'None' }),
  'pager.label': defineMessage({ id: 'pager.label', message: 'Pagination' }),
  'pager.previous': defineMessage({ id: 'pager.previous', message: 'Previous page' }),
  'pager.next': defineMessage({ id: 'pager.next', message: 'Next page' }),
  'pager.position': defineMessage({ id: 'pager.position', message: 'Page {page} of {pages}' }),
  'pager.size': defineMessage({ id: 'pager.size', message: 'Rows per page' }),
  'pager.size.option': defineMessage({ id: 'pager.size.option', message: '{count} per page' }),
  'calendar.agendaDays': defineMessage({ id: 'calendar.agendaDays', message: 'Days shown' }),
  'calendar.agendaDays.option': defineMessage({
    id: 'calendar.agendaDays.option',
    message: '{count} days',
  }),
  'interface.firstDayOfWeek': defineMessage({
    id: 'interface.firstDayOfWeek',
    message: 'First day of the week',
  }),
  'interface.firstDayOfWeek.description': defineMessage({
    id: 'interface.firstDayOfWeek.description',
    message: "The day the calendar's weeks and months start on.",
  }),
  'interface.dates': defineMessage({ id: 'interface.dates', message: 'Dates and times' }),
  'interface.dates.description': defineMessage({
    id: 'interface.dates.description',
    message: 'How every page writes dates and times. Each option shows today in that style.',
  }),
  'interface.dates.plain': defineMessage({ id: 'interface.dates.plain', message: 'Dates' }),
  'interface.dates.long': defineMessage({
    id: 'interface.dates.long',
    message: 'Spelled-out dates',
  }),
  'interface.dates.clock': defineMessage({ id: 'interface.dates.clock', message: 'Clock' }),
  'interface.dates.clock.h12': defineMessage({
    id: 'interface.dates.clock.h12',
    message: '12-hour ({example})',
  }),
  'interface.dates.clock.h23': defineMessage({
    id: 'interface.dates.clock.h23',
    message: '24-hour ({example})',
  }),
  'interface.dates.relative': defineMessage({
    id: 'interface.dates.relative',
    message: 'Say Today, Yesterday and Tomorrow',
  }),
  'interface.dates.example': defineMessage({
    id: 'interface.dates.example',
    message: 'Now reads: {date} · {long} · {time} · {day}',
  }),
  'interface.firstDayOfWeek.locale': defineMessage({
    id: 'interface.firstDayOfWeek.locale',
    message: 'As the language does ({day})',
  }),
  'qualityDomain.video': defineMessage({
    id: 'qualityDomain.video',
    message: 'Video',
  }),
  'qualityDomain.audiobook': defineMessage({
    id: 'qualityDomain.audiobook',
    message: 'Audiobook',
  }),
  'add.narrators': defineMessage({
    id: 'add.narrators',
    message: 'Read by {names}',
  }),
  'add.abridged': defineMessage({
    id: 'add.abridged',
    message: 'Abridged',
  }),
  'add.unabridged': defineMessage({
    id: 'add.unabridged',
    message: 'Unabridged',
  }),
  'add.unconfigured.description.profile.audiobook': defineMessage({
    id: 'add.unconfigured.description.profile.audiobook',
    message: 'An audiobook quality profile is needed first.',
  }),
  'target.item.incomplete': defineMessage({
    id: 'target.item.incomplete',
    message: 'Incomplete',
  }),
  'target.item.incomplete.count': defineMessage({
    id: 'target.item.incomplete.count',
    message: '{count, plural, one {# file missing} other {# files missing}}',
  }),
  'library.selection.profile.mixed': defineMessage({
    id: 'library.selection.profile.mixed',
    message: 'Select titles of one quality type to change the profile.',
  }),
  'profiles.domain': defineMessage({
    id: 'profiles.domain',
    message: 'Quality type',
  }),
  'profiles.domain.is': defineMessage({
    id: 'profiles.domain.is',
    message: 'Quality type: {domain}',
  }),
  'profiles.domain.title': defineMessage({
    id: 'profiles.domain.title',
    message: '{domain} profiles',
  }),
  'profiles.domain.video': defineMessage({
    id: 'profiles.domain.video',
    message: 'Video profiles',
  }),
  'profiles.domain.audiobook': defineMessage({
    id: 'profiles.domain.audiobook',
    message: 'Audio profiles',
  }),
  'profiles.add.domain': defineMessage({
    id: 'profiles.add.domain',
    message: 'Add a profile for {domain}',
  }),
  'formats.domain.title': defineMessage({
    id: 'formats.domain.title',
    message: '{domain} formats',
  }),
  'formats.domain.video': defineMessage({
    id: 'formats.domain.video',
    message: 'Video formats',
  }),
  'formats.domain.audiobook': defineMessage({
    id: 'formats.domain.audiobook',
    message: 'Audio formats',
  }),
  'formats.shared.title': defineMessage({
    id: 'formats.shared.title',
    message: 'Shared formats',
  }),
  'profiles.definitions.caption.domain': defineMessage({
    id: 'profiles.definitions.caption.domain',
    message: '{domain} qualities',
  }),
  'profiles.start.m4b': defineMessage({
    id: 'profiles.start.m4b',
    message: 'M4B',
  }),
  'profiles.start.mp3': defineMessage({
    id: 'profiles.start.mp3',
    message: 'MP3',
  }),
  'profiles.start.anyFormat': defineMessage({
    id: 'profiles.start.anyFormat',
    message: 'Any format',
  }),
  'naming.scheme.audiobook': defineMessage({
    id: 'naming.scheme.audiobook',
    message: 'Audiobooks',
  }),
  'naming.field.author_folder': defineMessage({
    id: 'naming.field.author_folder',
    message: 'Author folder',
  }),
  'naming.field.book_folder': defineMessage({
    id: 'naming.field.book_folder',
    message: 'Book folder',
  }),
  'naming.field.series_book_folder': defineMessage({
    id: 'naming.field.series_book_folder',
    message: 'Book folder in a series',
  }),
  'naming.field.single_file': defineMessage({
    id: 'naming.field.single_file',
    message: 'Single file',
  }),
  'naming.field.part_file': defineMessage({
    id: 'naming.field.part_file',
    message: 'Part file',
  }),
  'naming.example.book_folder': defineMessage({
    id: 'naming.example.book_folder',
    message: 'Book folder',
  }),
  'naming.example.series_book_folder': defineMessage({
    id: 'naming.example.series_book_folder',
    message: 'Book folder in a series',
  }),
  'naming.example.single_file': defineMessage({
    id: 'naming.example.single_file',
    message: 'Single file',
  }),
  'naming.example.part_file': defineMessage({
    id: 'naming.example.part_file',
    message: 'Part file',
  }),
  'kind.audiobook': defineMessage({ id: 'kind.audiobook', message: 'Audiobook' }),
  'kind.movie': defineMessage({ id: 'kind.movie', message: 'Movie' }),
  'kind.series': defineMessage({ id: 'kind.series', message: 'Series' }),
  'kind.audiobook.plural': defineMessage({
    id: 'kind.audiobook.plural',
    message: 'audiobooks',
  }),
  'kind.movie.plural': defineMessage({ id: 'kind.movie.plural', message: 'movies' }),
  'kind.series.plural': defineMessage({ id: 'kind.series.plural', message: 'series' }),
  'mediaKind.audiobook': defineMessage({ id: 'mediaKind.audiobook', message: 'Audiobooks' }),
  'mediaKind.audiobook.optional': defineMessage({
    id: 'mediaKind.audiobook.optional',
    message: 'Audiobooks (beta)',
  }),
  'mediaKind.audiobook.hint': defineMessage({
    id: 'mediaKind.audiobook.hint',
    message:
      'Find, download and organize audiobooks. Turning this off hides them and deletes nothing.',
  }),
  'mediaKind.optional.hint': defineMessage({
    id: 'mediaKind.optional.hint',
    message: 'Turning this off hides it and deletes nothing.',
  }),
  'mediaKind.save': defineMessage({ id: 'mediaKind.save', message: 'Save' }),
  'mediaKind.saved': defineMessage({ id: 'mediaKind.saved', message: 'Setting saved.' }),
  'mediaKind.save.failed': defineMessage({
    id: 'mediaKind.save.failed',
    message: 'Could not save the setting',
  }),
  'mediaKind.save.subject': defineMessage({ id: 'mediaKind.save.subject', message: 'Setting' }),
  'mediaKind.pending': defineMessage({ id: 'mediaKind.pending', message: 'Optional media' }),
  'mediaKind.movie': defineMessage({ id: 'mediaKind.movie', message: 'Movies' }),
  'mediaKind.tv': defineMessage({ id: 'mediaKind.tv', message: 'Series' }),
  'state.grabbed': defineMessage({ id: 'state.grabbed', message: 'Downloading' }),
  'state.imported': defineMessage({ id: 'state.imported', message: 'Imported' }),
  'state.failed': defineMessage({ id: 'state.failed', message: 'Failed' }),
  'filter.label': defineMessage({ id: 'filter.label', message: 'Filters' }),
  'filter.search': defineMessage({ id: 'filter.search', message: 'Search titles' }),
  'filter.apply': defineMessage({ id: 'filter.apply', message: 'Search' }),
  'filter.kind': defineMessage({ id: 'filter.kind', message: 'Media type' }),
  'filter.kind.any': defineMessage({ id: 'filter.kind.any', message: 'All media' }),
  'filter.monitored': defineMessage({ id: 'filter.monitored', message: 'Monitoring' }),
  'filter.monitored.any': defineMessage({
    id: 'filter.monitored.any',
    message: 'Monitored or not',
  }),
  'filter.monitored.yes': defineMessage({ id: 'filter.monitored.yes', message: 'Monitored' }),
  'filter.monitored.no': defineMessage({ id: 'filter.monitored.no', message: 'Not monitored' }),
  'row.more': defineMessage({ id: 'row.more', message: 'More actions' }),
  'row.more.label': defineMessage({ id: 'row.more.label', message: 'More actions for {subject}' }),
  'filter.state': defineMessage({ id: 'filter.state', message: 'State' }),
  'filter.state.any': defineMessage({ id: 'filter.state.any', message: 'Any state' }),
  'filter.state.unfinished': defineMessage({
    id: 'filter.state.unfinished',
    message: 'In progress or failed',
  }),
  'filter.sort': defineMessage({ id: 'filter.sort', message: 'Order' }),
  'filter.numberingSuggested': defineMessage({
    id: 'filter.numberingSuggested',
    message: 'Numbering to review',
  }),
  'filter.descending': defineMessage({ id: 'filter.descending', message: 'Descending' }),
  'library.pending': defineMessage({ id: 'library.pending', message: 'the library' }),
  'library.filesPresent': defineMessage({
    id: 'library.filesPresent',
    message: '{present} of {total} with files',
  }),
  'library.hasFile': defineMessage({
    id: 'library.hasFile',
    message: 'Has a file',
  }),
  'library.missingCount': defineMessage({
    id: 'library.missingCount',
    message: '{count, plural, one {# missing} other {# missing}}',
  }),
  'library.view': defineMessage({ id: 'library.view', message: 'Layout' }),
  'library.view.list': defineMessage({ id: 'library.view.list', message: 'List' }),
  'library.view.table': defineMessage({ id: 'library.view.table', message: 'Table' }),
  'library.view.poster': defineMessage({ id: 'library.view.poster', message: 'Posters' }),
  'library.table.caption': defineMessage({
    id: 'library.table.caption',
    message: 'Library titles, one row each',
  }),
  'library.poster.caption': defineMessage({
    id: 'library.poster.caption',
    message: 'Library titles, one card each',
  }),
  'library.column.year': defineMessage({ id: 'library.column.year', message: 'Year' }),
  'library.column.kind': defineMessage({ id: 'library.column.kind', message: 'Media type' }),
  'library.column.items': defineMessage({ id: 'library.column.items', message: 'Items' }),
  'library.column.files': defineMessage({ id: 'library.column.files', message: 'Files' }),
  'library.column.missing': defineMessage({ id: 'library.column.missing', message: 'Missing' }),
  'library.column.monitored': defineMessage({
    id: 'library.column.monitored',
    message: 'Monitoring',
  }),
  'library.column.title': defineMessage({ id: 'library.column.title', message: 'Title' }),
  'library.fact.size': defineMessage({ id: 'library.fact.size', message: '{size} on disk' }),
  'library.fact.labelled': defineMessage({
    id: 'library.fact.labelled',
    message: '{field}: {value}',
  }),
  'library.options': defineMessage({ id: 'library.options', message: 'Options' }),
  'library.options.title.table': defineMessage({
    id: 'library.options.title.table',
    message: 'Table options',
  }),
  'library.options.title.list': defineMessage({
    id: 'library.options.title.list',
    message: 'List options',
  }),
  'library.options.title.poster': defineMessage({
    id: 'library.options.title.poster',
    message: 'Poster options',
  }),
  'library.options.columns': defineMessage({ id: 'library.options.columns', message: 'Columns' }),
  'library.options.columns.hint': defineMessage({
    id: 'library.options.columns.hint',
    message: 'The title is always shown first. Up and Down change the order.',
  }),
  'library.options.facts': defineMessage({
    id: 'library.options.facts',
    message: 'Facts under the title',
  }),
  'library.options.facts.hint': defineMessage({
    id: 'library.options.facts.hint',
    message: 'The year and monitoring are always shown. Up and Down change the order.',
  }),
  'library.options.size': defineMessage({ id: 'library.options.size', message: 'Poster size' }),
  'library.options.size.small': defineMessage({
    id: 'library.options.size.small',
    message: 'Small',
  }),
  'library.options.size.medium': defineMessage({
    id: 'library.options.size.medium',
    message: 'Medium',
  }),
  'library.options.size.large': defineMessage({
    id: 'library.options.size.large',
    message: 'Large',
  }),
  'library.options.up': defineMessage({ id: 'library.options.up', message: 'Up' }),
  'library.options.up.label': defineMessage({
    id: 'library.options.up.label',
    message: 'Move {field} up',
  }),
  'library.options.down': defineMessage({ id: 'library.options.down', message: 'Down' }),
  'library.options.down.label': defineMessage({
    id: 'library.options.down.label',
    message: 'Move {field} down',
  }),
  'library.options.moved': defineMessage({
    id: 'library.options.moved',
    message: '{field} moved to position {position} of {total}',
  }),
  'library.options.reset': defineMessage({
    id: 'library.options.reset',
    message: 'Use the built-in options',
  }),
  'library.options.failed': defineMessage({
    id: 'library.options.failed',
    message: 'Not saved: {message}',
  }),
  'library.options.failed.generic': defineMessage({
    id: 'library.options.failed.generic',
    message: 'Not saved. Try again.',
  }),
  'library.column.size': defineMessage({ id: 'library.column.size', message: 'Size on disk' }),
  'library.order.field.size': defineMessage({
    id: 'library.order.field.size',
    message: 'size on disk',
  }),
  'library.column.profile': defineMessage({
    id: 'library.column.profile',
    message: 'Quality profile',
  }),
  'library.order.field.profile': defineMessage({
    id: 'library.order.field.profile',
    message: 'quality profile',
  }),
  'library.column.status': defineMessage({ id: 'library.column.status', message: 'Status' }),
  'library.order.field.status': defineMessage({
    id: 'library.order.field.status',
    message: 'status',
  }),
  'library.column.network': defineMessage({
    id: 'library.column.network',
    message: 'Network or studio',
  }),
  'library.order.field.network': defineMessage({
    id: 'library.order.field.network',
    message: 'network or studio',
  }),
  'library.column.release': defineMessage({
    id: 'library.column.release',
    message: 'Release or next airing',
  }),
  'library.order.field.release': defineMessage({
    id: 'library.order.field.release',
    message: 'release or next airing',
  }),
  'library.column.aired': defineMessage({
    id: 'library.column.aired',
    message: 'Last aired or released',
  }),
  'library.order.field.aired': defineMessage({
    id: 'library.order.field.aired',
    message: 'last aired or released',
  }),
  'library.column.rating': defineMessage({ id: 'library.column.rating', message: 'Rating' }),
  'library.order.field.rating': defineMessage({
    id: 'library.order.field.rating',
    message: 'rating',
  }),
  'library.column.path': defineMessage({ id: 'library.column.path', message: 'Path' }),
  'library.order.field.path': defineMessage({
    id: 'library.order.field.path',
    message: 'path',
  }),
  'library.column.added': defineMessage({ id: 'library.column.added', message: 'Added' }),
  'library.column.author': defineMessage({ id: 'library.column.author', message: 'Author' }),
  'library.order.field.author': defineMessage({
    id: 'library.order.field.author',
    message: 'author',
  }),
  'library.column.narrator': defineMessage({ id: 'library.column.narrator', message: 'Narrator' }),
  'library.order.field.narrator': defineMessage({
    id: 'library.order.field.narrator',
    message: 'narrator',
  }),
  'library.column.runtime': defineMessage({ id: 'library.column.runtime', message: 'Duration' }),
  'library.order.field.runtime': defineMessage({
    id: 'library.order.field.runtime',
    message: 'duration',
  }),
  'library.order.field.title': defineMessage({ id: 'library.order.field.title', message: 'title' }),
  'library.order.field.added': defineMessage({
    id: 'library.order.field.added',
    message: 'date added',
  }),
  'library.order.field.missing': defineMessage({
    id: 'library.order.field.missing',
    message: 'missing items',
  }),
  'library.order.field.year': defineMessage({ id: 'library.order.field.year', message: 'year' }),
  'library.order.field.kind': defineMessage({
    id: 'library.order.field.kind',
    message: 'media type',
  }),
  'library.order.field.items': defineMessage({
    id: 'library.order.field.items',
    message: 'item count',
  }),
  'library.order.field.files': defineMessage({
    id: 'library.order.field.files',
    message: 'file count',
  }),
  'library.order.field.monitored': defineMessage({
    id: 'library.order.field.monitored',
    message: 'monitoring',
  }),
  'library.order.whole': defineMessage({
    id: 'library.order.whole',
    message: 'Sorted by {field}',
  }),
  'page.target.title': defineMessage({ id: 'page.target.title', message: 'Library entry' }),
  'target.pending': defineMessage({ id: 'target.pending', message: 'this title' }),
  'target.profile': defineMessage({ id: 'target.profile', message: 'Quality profile' }),
  'target.profileInherited': defineMessage({
    id: 'target.profileInherited',
    message: '{profile} (inherited)',
  }),
  'target.profileAssigned': defineMessage({
    id: 'target.profileAssigned',
    message: '{profile} (assigned to this title)',
  }),
  'target.profile.default': defineMessage({
    id: 'target.profile.default',
    message: 'Inherit the default profile',
  }),
  'target.profile.defaultNamed': defineMessage({
    id: 'target.profile.defaultNamed',
    message: 'Default: {profile}',
  }),
  'target.overview.more': defineMessage({
    id: 'target.overview.more',
    message: 'More about this title',
  }),
  'target.profile.applying': defineMessage({
    id: 'target.profile.applying',
    message: 'the profile change',
  }),
  'target.profile.failed': defineMessage({
    id: 'target.profile.failed',
    message: 'The profile did not change',
  }),
  'target.availability': defineMessage({
    id: 'target.availability',
    message: 'Minimum availability',
  }),
  'target.availability.read': defineMessage({
    id: 'target.availability.read',
    message: 'Minimum availability: {stage}',
  }),
  'target.availability.available': defineMessage({
    id: 'target.availability.available',
    message: 'Available: RSS sync and the automatic search may grab it.',
  }),
  'target.availability.waiting': defineMessage({
    id: 'target.availability.waiting',
    message: 'Not yet available: only a search you start can grab it.',
  }),
  'target.availability.undated': defineMessage({
    id: 'target.availability.undated',
    message:
      'No release date known yet: only a search you start can grab it. Refresh the title or lower its minimum availability.',
  }),
  'target.availability.applying': defineMessage({
    id: 'target.availability.applying',
    message: 'the minimum availability change',
  }),
  'target.availability.failed': defineMessage({
    id: 'target.availability.failed',
    message: 'The minimum availability did not change',
  }),
  'target.numbering': defineMessage({ id: 'target.numbering', message: 'Numbering' }),
  'target.numbering.read': defineMessage({
    id: 'target.numbering.read',
    message: 'Numbering: {numbering}',
  }),
  'target.numbering.suggested': defineMessage({
    id: 'target.numbering.suggested',
    message:
      'Metadata suggests {numbering}. Numbering decides how releases are searched and new files are named.',
  }),
  'target.numbering.applying': defineMessage({
    id: 'target.numbering.applying',
    message: 'the numbering change',
  }),
  'target.numbering.failed': defineMessage({
    id: 'target.numbering.failed',
    message: 'The numbering did not change',
  }),
  'numbering.standard': defineMessage({ id: 'numbering.standard', message: 'Standard' }),
  'numbering.daily': defineMessage({ id: 'numbering.daily', message: 'Daily' }),
  'numbering.anime': defineMessage({ id: 'numbering.anime', message: 'Anime' }),
  'availability.stage.announced': defineMessage({
    id: 'availability.stage.announced',
    message: 'Announced',
  }),
  'availability.stage.inCinemas': defineMessage({
    id: 'availability.stage.inCinemas',
    message: 'In cinemas',
  }),
  'availability.stage.released': defineMessage({
    id: 'availability.stage.released',
    message: 'Released',
  }),
  'target.path': defineMessage({ id: 'target.path', message: 'Path' }),
  'target.pathUnknown': defineMessage({ id: 'target.pathUnknown', message: 'Not recorded' }),
  'target.added': defineMessage({ id: 'target.added', message: 'Added' }),
  'target.metadata.studio': defineMessage({ id: 'target.metadata.studio', message: 'Studio' }),
  'target.metadata.runtimeValue': defineMessage({
    id: 'target.metadata.runtimeValue',
    message: '{count, plural, one {# min} other {# min}}',
  }),
  'target.metadata.originalTitle': defineMessage({
    id: 'target.metadata.originalTitle',
    message: 'Original title',
  }),
  'target.metadata.originalLanguage': defineMessage({
    id: 'target.metadata.originalLanguage',
    message: 'Original language',
  }),
  'target.metadata.separator': defineMessage({ id: 'target.metadata.separator', message: ', ' }),
  'target.metadata.rating': defineMessage({
    id: 'target.metadata.rating',
    message: '{value} from {votes} votes',
  }),
  'target.metadata.alternateTitles': defineMessage({
    id: 'target.metadata.alternateTitles',
    message: 'Also known as',
  }),
  'target.metadata.alternateTitle': defineMessage({
    id: 'target.metadata.alternateTitle',
    message: '{title} ({source})',
  }),
  'target.metadata.identifiers': defineMessage({
    id: 'target.metadata.identifiers',
    message: 'External IDs',
  }),
  'target.metadata.identifier': defineMessage({
    id: 'target.metadata.identifier',
    message: '{namespace} {value}',
  }),
  'target.metadata.identifierLink': defineMessage({
    id: 'target.metadata.identifierLink',
    message: 'Opens {namespace} in a new tab',
  }),
  'target.metadata.provenance': defineMessage({
    id: 'target.metadata.provenance',
    message: 'Fetched from {provider} on {refreshed}',
  }),
  'target.backToLibrary': defineMessage({
    id: 'target.backToLibrary',
    message: 'Back to the library',
  }),
  'target.items.title': defineMessage({ id: 'target.items.title', message: 'Items' }),
  'target.items.caption': defineMessage({
    id: 'target.items.caption',
    message: 'Items of {title}',
  }),
  'target.column.item': defineMessage({ id: 'target.column.item', message: 'Item' }),
  'target.column.aired': defineMessage({ id: 'target.column.aired', message: 'Date' }),
  'target.column.file': defineMessage({ id: 'target.column.file', message: 'File' }),
  'target.column.wanted': defineMessage({ id: 'target.column.wanted', message: 'Wanted' }),
  'target.column.actions': defineMessage({ id: 'target.column.actions', message: 'Actions' }),
  'target.noFile': defineMessage({ id: 'target.noFile', message: 'No file' }),
  'target.empty': defineMessage({ id: 'target.empty', message: 'This title has no items yet.' }),
  'group.season': defineMessage({ id: 'group.season', message: 'Season {number}' }),
  'group.specials': defineMessage({ id: 'group.specials', message: 'Specials' }),
  'target.group.ungrouped': defineMessage({
    id: 'target.group.ungrouped',
    message: 'Other items',
  }),
  'target.group.counts': defineMessage({
    id: 'target.group.counts',
    message: '{files}/{items} with files',
  }),
  'target.group.downloading': defineMessage({
    id: 'target.group.downloading',
    message: '{count} downloading',
  }),
  'target.group.unreleased': defineMessage({
    id: 'target.group.unreleased',
    message: '{count} not out yet',
  }),
  'target.fact.rating': defineMessage({
    id: 'target.fact.rating',
    message: '{source} {value}',
  }),
  'target.fact.releases': defineMessage({
    id: 'target.fact.releases',
    message: 'Releases {date}',
  }),
  'target.fact.released': defineMessage({
    id: 'target.fact.released',
    message: 'Released {date}',
  }),
  'target.fact.next': defineMessage({
    id: 'target.fact.next',
    message: 'Next: {item} on {date}',
  }),
  'target.fact.latest': defineMessage({
    id: 'target.fact.latest',
    message: 'Latest: {item} on {date}',
  }),
  'target.item.missing': defineMessage({ id: 'target.item.missing', message: 'Missing' }),
  'target.item.unreleased': defineMessage({
    id: 'target.item.unreleased',
    message: 'Not out yet',
  }),
  'target.item.details': defineMessage({
    id: 'target.item.details',
    message: 'Details for {item}',
  }),
  'target.item.details.short': defineMessage({
    id: 'target.item.details.short',
    message: 'Details',
  }),
  'target.item.media': defineMessage({ id: 'target.item.media', message: 'Audio and video' }),
  'target.item.release': defineMessage({ id: 'target.item.release', message: 'Release' }),
  'target.item.search.label': defineMessage({
    id: 'target.item.search.label',
    message: 'Search for {item}',
  }),
  'target.group.caption': defineMessage({
    id: 'target.group.caption',
    message: '{group} of {title}',
  }),
  'target.group.choose': defineMessage({
    id: 'target.group.choose',
    message: 'Choose all items in {group}',
  }),
  'target.group.monitoring.label': defineMessage({
    id: 'target.group.monitoring.label',
    message: 'Monitor all items in {group}',
  }),
  'target.group.monitoring.failed': defineMessage({
    id: 'target.group.monitoring.failed',
    message: 'Monitoring for {group} was not changed',
  }),
  'target.group.search.label': defineMessage({
    id: 'target.group.search.label',
    message: 'Search monitored items in {group}',
  }),
  'target.group.search.failed': defineMessage({
    id: 'target.group.search.failed',
    message: 'The search for {group} did not run',
  }),
  'page.calendar.title': defineMessage({ id: 'page.calendar.title', message: 'Calendar' }),
  'calendar.title': defineMessage({ id: 'calendar.title', message: 'Coming up' }),
  'calendar.pending': defineMessage({ id: 'calendar.pending', message: 'the calendar' }),
  'calendar.empty': defineMessage({
    id: 'calendar.empty',
    message: 'Nothing is dated in this window.',
  }),
  'calendar.window': defineMessage({ id: 'calendar.window', message: '{start} to {end}' }),
  'calendar.moveWindow': defineMessage({ id: 'calendar.moveWindow', message: 'Move the window' }),
  'calendar.previousWindow': defineMessage({ id: 'calendar.previousWindow', message: 'Earlier' }),
  'calendar.nextWindow': defineMessage({ id: 'calendar.nextWindow', message: 'Later' }),
  'calendar.today': defineMessage({ id: 'calendar.today', message: 'Today' }),
  'calendar.caption': defineMessage({
    id: 'calendar.caption',
    message: 'Dated releases from {window}',
  }),
  'calendar.total': defineMessage({
    id: 'calendar.total',
    message: '{count, plural, one {# dated release} other {# dated releases}}',
  }),
  'calendar.column.date': defineMessage({ id: 'calendar.column.date', message: 'Date' }),
  'calendar.column.title': defineMessage({ id: 'calendar.column.title', message: 'Title' }),
  'calendar.column.item': defineMessage({ id: 'calendar.column.item', message: 'Item' }),
  'calendar.column.state': defineMessage({ id: 'calendar.column.state', message: 'State' }),
  'calendar.present': defineMessage({ id: 'calendar.present', message: 'Have it' }),
  'calendar.awaiting': defineMessage({ id: 'calendar.awaiting', message: 'Due today' }),
  'calendar.missing': defineMessage({ id: 'calendar.missing', message: 'Missing' }),
  'calendar.upcoming': defineMessage({ id: 'calendar.upcoming', message: 'Expected' }),
  'calendar.view': defineMessage({ id: 'calendar.view', message: 'Arrangement' }),
  'calendar.view.agenda': defineMessage({ id: 'calendar.view.agenda', message: 'Agenda' }),
  'calendar.view.week': defineMessage({ id: 'calendar.view.week', message: 'Week' }),
  'calendar.view.month': defineMessage({ id: 'calendar.view.month', message: 'Month' }),
  'calendar.grid.caption': defineMessage({
    id: 'calendar.grid.caption',
    message: 'Dated releases from {window}, one column per day of the week',
  }),
  'calendar.grid.narrow': defineMessage({
    id: 'calendar.grid.narrow',
    message: 'A seven-column grid cannot be read at this width, so the window is listed by day.',
  }),
  'calendar.grid.day': defineMessage({
    id: 'calendar.grid.day',
    message: '{date}: {count, plural, one {# dated release} other {# dated releases}}',
  }),
  'calendar.grid.more': defineMessage({
    id: 'calendar.grid.more',
    message: '{count, plural, one {# more that day} other {# more that day}}',
  }),
  'calendar.legend': defineMessage({ id: 'calendar.legend', message: 'What each colour says' }),
  'calendar.legend.present': defineMessage({
    id: 'calendar.legend.present',
    message: 'The file is on disk.',
  }),
  'calendar.legend.awaiting': defineMessage({
    id: 'calendar.legend.awaiting',
    message: 'Dated today, nothing imported yet.',
  }),
  'calendar.legend.missing': defineMessage({
    id: 'calendar.legend.missing',
    message: 'The date has passed and no file arrived.',
  }),
  'calendar.legend.upcoming': defineMessage({
    id: 'calendar.legend.upcoming',
    message: 'Dated later than today.',
  }),
  'calendar.legend.notMonitored': defineMessage({
    id: 'calendar.legend.notMonitored',
    message: 'Solarr is not watching this one.',
  }),
  'calendar.search.label': defineMessage({
    id: 'calendar.search.label',
    message: 'Search for {subject}',
  }),
  'calendar.search.started': defineMessage({
    id: 'calendar.search.started',
    message: 'Searching for {subject}.',
  }),
  'download.grabbed': defineMessage({ id: 'download.grabbed', message: 'Grabbed' }),
  'queue.column.state': defineMessage({ id: 'queue.column.state', message: 'State' }),
  'download.column': defineMessage({ id: 'download.column', message: 'Transfer' }),
  'download.inactive': defineMessage({ id: 'download.inactive', message: 'No active transfer' }),
  'download.loading': defineMessage({ id: 'download.loading', message: 'Reading transfer…' }),
  'download.unavailable': defineMessage({
    id: 'download.unavailable',
    message: 'Live transfer unavailable',
  }),
  'download.unknown': defineMessage({ id: 'download.unknown', message: 'Not reported' }),
  'download.rate': defineMessage({ id: 'download.rate', message: '{size}/s' }),
  'download.completed': defineMessage({
    id: 'download.completed',
    message: 'Downloaded · awaiting import',
  }),
  'download.failed': defineMessage({ id: 'download.failed', message: 'Transfer failed' }),
  'download.queued': defineMessage({ id: 'download.queued', message: 'Queued / paused' }),
  'download.downloading': defineMessage({
    id: 'download.downloading',
    message: 'Downloading / processing',
  }),
  'download.stalled': defineMessage({ id: 'download.stalled', message: 'Stalled' }),
  'download.progressUnknown': defineMessage({
    id: 'download.progressUnknown',
    message: 'Progress not reported',
  }),
  'download.progress': defineMessage({
    id: 'download.progress',
    message: 'Download progress for {title}',
  }),
  'download.bytes': defineMessage({ id: 'download.bytes', message: '{completed} of {total}' }),
  'download.speed': defineMessage({ id: 'download.speed', message: 'Download: {speed}' }),
  'download.eta': defineMessage({ id: 'download.eta', message: 'ETA: {time}' }),
  'download.duration': defineMessage({
    id: 'download.duration',
    message: '{hours}h {minutes}m {seconds}s',
  }),
  'download.info': defineMessage({ id: 'download.info', message: 'Details for {title}' }),
  'download.info.title': defineMessage({ id: 'download.info.title', message: 'Download details' }),
  'download.info.transfer': defineMessage({ id: 'download.info.transfer', message: 'Transfer' }),
  'list.all': defineMessage({ id: 'list.all', message: 'Show all {count}' }),
  'list.fewer': defineMessage({ id: 'list.fewer', message: 'Show fewer' }),
  'download.files.in': defineMessage({ id: 'download.files.in', message: 'In {folder}' }),
  'download.name': defineMessage({ id: 'download.name', message: 'Client job name' }),
  'download.clientState': defineMessage({ id: 'download.clientState', message: 'Client status' }),
  'download.upload': defineMessage({ id: 'download.upload', message: 'Upload speed' }),
  'download.seedsPeers': defineMessage({
    id: 'download.seedsPeers',
    message: 'Connected seeds / peers',
  }),
  'download.pair': defineMessage({ id: 'download.pair', message: '{seeds} / {peers}' }),
  'download.ratio': defineMessage({ id: 'download.ratio', message: 'Share ratio' }),
  'download.trackers': defineMessage({ id: 'download.trackers', message: 'Tracker hosts' }),
  'download.files': defineMessage({ id: 'download.files', message: 'Files' }),
  'page.queue.title': defineMessage({ id: 'page.queue.title', message: 'Downloads' }),
  'queue.title': defineMessage({ id: 'queue.title', message: 'Downloads' }),
  'queue.description': defineMessage({
    id: 'queue.description',
    message:
      'Solarr-managed downloads in progress or needing attention. Live transfers refresh every five seconds.',
  }),
  'queue.pending': defineMessage({ id: 'queue.pending', message: 'the queue' }),
  'queue.empty': defineMessage({ id: 'queue.empty', message: 'The queue is empty.' }),
  'queue.empty.filtered': defineMessage({
    id: 'queue.empty.filtered',
    message: 'No downloads match this state.',
  }),
  'queue.notice.failed': defineMessage({
    id: 'queue.notice.failed',
    message: '{failed}: {title}',
  }),
  'queue.notice.dismiss': defineMessage({
    id: 'queue.notice.dismiss',
    message: 'Dismiss the result for {title}',
  }),
  'queue.empty.unfinished': defineMessage({
    id: 'queue.empty.unfinished',
    message: 'Nothing is downloading.',
  }),
  'queue.empty.unfinished.description': defineMessage({
    id: 'queue.empty.unfinished.description',
    message:
      'No download is in progress or needs attention. Finished imports are in History; earlier failures are under Failed.',
  }),
  'queue.empty.unfinished.failed': defineMessage({
    id: 'queue.empty.unfinished.failed',
    message: 'Show failed',
  }),
  'queue.empty.unfinished.history': defineMessage({
    id: 'queue.empty.unfinished.history',
    message: 'Open History',
  }),
  'queue.caption': defineMessage({
    id: 'queue.caption',
    message: 'Download entries',
  }),
  'queue.total': defineMessage({
    id: 'queue.total',
    message: '{count, plural, one {# download} other {# downloads}}',
  }),
  'queue.column.title': defineMessage({ id: 'queue.column.title', message: 'Title' }),
  'queue.column.items': defineMessage({ id: 'queue.column.items', message: 'Items' }),
  'queue.column.detail': defineMessage({ id: 'queue.column.detail', message: 'Detail' }),
  'queue.unknownTitle': defineMessage({ id: 'queue.unknownTitle', message: 'Unknown title' }),
  'queue.noRelease': defineMessage({ id: 'queue.noRelease', message: 'No release was chosen' }),
  'page.history.title': defineMessage({ id: 'page.history.title', message: 'History' }),
  'page.system.title': defineMessage({ id: 'page.system.title', message: 'System' }),
  'page.system.status.title': defineMessage({
    id: 'page.system.status.title',
    message: 'System status',
  }),
  'page.system.events.title': defineMessage({
    id: 'page.system.events.title',
    message: 'System events',
  }),
  'system.sectionNavigation': defineMessage({
    id: 'system.sectionNavigation',
    message: 'System sections',
  }),
  'system.section.status': defineMessage({ id: 'system.section.status', message: 'Status' }),
  'system.section.events': defineMessage({ id: 'system.section.events', message: 'Events' }),
  'system.section.parse': defineMessage({
    id: 'system.section.parse',
    message: 'Parse a release',
  }),
  'page.system.parse.title': defineMessage({
    id: 'page.system.parse.title',
    message: 'Parse a release',
  }),
  'updates.title': defineMessage({ id: 'updates.title', message: 'Updates' }),
  'updates.pending': defineMessage({ id: 'updates.pending', message: 'the release check' }),
  'updates.available': defineMessage({ id: 'updates.available', message: 'Update available' }),
  'updates.current': defineMessage({ id: 'updates.current', message: 'Up to date' }),
  'updates.running': defineMessage({ id: 'updates.running', message: 'Running {version}' }),
  'updates.development': defineMessage({
    id: 'updates.development',
    message: 'Development build',
  }),
  'updates.latest': defineMessage({ id: 'updates.latest', message: 'Latest release {version}' }),
  'updates.released': defineMessage({ id: 'updates.released', message: 'Released {date}' }),
  'updates.unknownVersion': defineMessage({
    id: 'updates.unknownVersion',
    message: 'This build does not know its version, so it cannot be compared.',
  }),
  'updates.failed': defineMessage({
    id: 'updates.failed',
    message: "Couldn't check for updates.",
  }),
  'updates.failedSince': defineMessage({
    id: 'updates.failedSince',
    message: "Couldn't check for updates. Last checked {time}.",
  }),
  'updates.off': defineMessage({ id: 'updates.off', message: 'Update checks are off.' }),
  'updates.links': defineMessage({ id: 'updates.links', message: 'Solarr project' }),
  'updates.link.upgrade': defineMessage({
    id: 'updates.link.upgrade',
    message: 'How to upgrade',
  }),
  'updates.link.source': defineMessage({ id: 'updates.link.source', message: 'Source code' }),
  'updates.link.releases': defineMessage({
    id: 'updates.link.releases',
    message: 'All releases',
  }),
  'updates.notes': defineMessage({ id: 'updates.notes', message: "What's new" }),
  'updates.notes.count': defineMessage({
    id: 'updates.notes.count',
    message: '{count, plural, one {# release} other {# releases}}',
  }),
  'updates.notes.empty': defineMessage({
    id: 'updates.notes.empty',
    message: 'This release has no notes.',
  }),
  'updates.check': defineMessage({
    id: 'updates.check',
    message: 'Check GitHub for new releases',
  }),
  'updates.checkFailed': defineMessage({
    id: 'updates.checkFailed',
    message: 'The setting was not saved',
  }),
  'system.credits.description': defineMessage({
    id: 'system.credits.description',
    message: 'The services that supply titles, episodes and artwork.',
  }),
  'system.credits.title': defineMessage({ id: 'system.credits.title', message: 'Credits' }),
  'system.credits.tmdb': defineMessage({
    id: 'system.credits.tmdb',
    message:
      'This application uses TMDB and the TMDB APIs but is not endorsed, certified, or otherwise approved by TMDB.',
  }),
  'system.credits.tvdb': defineMessage({
    id: 'system.credits.tvdb',
    message:
      'Metadata provided by TheTVDB. Please consider adding missing information or subscribing.',
  }),
  'system.credits.tvmaze': defineMessage({
    id: 'system.credits.tvmaze',
    message: 'TV information provided by TVmaze, licensed under CC BY-SA.',
  }),
  'system.credits.thexem': defineMessage({
    id: 'system.credits.thexem',
    message: 'Scene episode numbering provided by TheXEM.',
  }),
  'system.disk.title': defineMessage({ id: 'system.disk.title', message: 'Disk space' }),
  'system.disk.description': defineMessage({
    id: 'system.disk.description',
    message:
      'Free and total space of the data directory and each root folder. Locations on one filesystem share a row.',
  }),
  'system.disk.pending': defineMessage({ id: 'system.disk.pending', message: 'disk space' }),
  'system.disk.column.location': defineMessage({
    id: 'system.disk.column.location',
    message: 'Location',
  }),
  'system.disk.column.space': defineMessage({ id: 'system.disk.column.space', message: 'Space' }),
  'system.disk.space': defineMessage({
    id: 'system.disk.space',
    message: '{free} free of {total}',
  }),
  'system.disk.dataDirectory': defineMessage({
    id: 'system.disk.dataDirectory',
    message: '(data directory)',
  }),
  'system.disk.unreadable': defineMessage({
    id: 'system.disk.unreadable',
    message: 'Could not be read',
  }),
  'system.host.title': defineMessage({ id: 'system.host.title', message: 'About this host' }),
  'system.host.pending': defineMessage({ id: 'system.host.pending', message: 'host details' }),
  'system.host.version': defineMessage({ id: 'system.host.version', message: 'Version' }),
  'system.host.uptime': defineMessage({ id: 'system.host.uptime', message: 'Uptime' }),
  'system.host.uptime.days': defineMessage({
    id: 'system.host.uptime.days',
    message:
      '{days, plural, one {# day} other {# days}}, {hours, plural, one {# hour} other {# hours}}',
  }),
  'system.host.uptime.hours': defineMessage({
    id: 'system.host.uptime.hours',
    message:
      '{hours, plural, one {# hour} other {# hours}}, {minutes, plural, one {# minute} other {# minutes}}',
  }),
  'system.host.uptime.minutes': defineMessage({
    id: 'system.host.uptime.minutes',
    message: '{minutes, plural, one {# minute} other {# minutes}}',
  }),
  'system.host.since': defineMessage({ id: 'system.host.since', message: '(since {time})' }),
  'system.host.dataDirectory': defineMessage({
    id: 'system.host.dataDirectory',
    message: 'Data directory',
  }),
  'system.host.python': defineMessage({ id: 'system.host.python', message: 'Python' }),
  'system.host.sqlite': defineMessage({ id: 'system.host.sqlite', message: 'SQLite' }),
  'nav.system': defineMessage({ id: 'nav.system', message: 'System' }),
  'system.health.title': defineMessage({ id: 'system.health.title', message: 'Health checks' }),
  'system.health.description': defineMessage({
    id: 'system.health.description',
    message: 'Whether the host, its storage and each provider answered when last checked.',
  }),
  'system.health.run': defineMessage({ id: 'system.health.run', message: 'Run checks' }),
  'system.health.running': defineMessage({ id: 'system.health.running', message: 'Checking…' }),
  'system.health.runFailed': defineMessage({
    id: 'system.health.runFailed',
    message: 'The host could not start the checks.',
  }),
  'system.health.pending': defineMessage({ id: 'system.health.pending', message: 'health checks' }),
  'system.health.inProgress': defineMessage({
    id: 'system.health.inProgress',
    message: 'Checks are running. Results update when they finish.',
  }),
  'system.health.never': defineMessage({
    id: 'system.health.never',
    message: 'Checks have not run yet. Run them to see each component’s state.',
  }),
  'system.health.lastChecked': defineMessage({
    id: 'system.health.lastChecked',
    message: 'Last checked {time}.',
  }),
  'system.health.lastRunFailed': defineMessage({
    id: 'system.health.lastRunFailed',
    message: 'The latest run failed: {message}',
  }),
  'system.health.summary.attention': defineMessage({
    id: 'system.health.summary.attention',
    message: '{count, plural, one {# problem needs attention} other {# problems need attention}}',
  }),
  'system.health.summary.passed': defineMessage({
    id: 'system.health.summary.passed',
    message: '{count, plural, one {# check passed} other {# checks passed}}',
  }),
  'system.health.summary.allPassed': defineMessage({
    id: 'system.health.summary.allPassed',
    message: '{count, plural, one {The one check passed} other {All # checks passed}}',
  }),
  'system.health.summary.disabled': defineMessage({
    id: 'system.health.summary.disabled',
    message: '{count} disabled',
  }),
  'system.health.problems': defineMessage({
    id: 'system.health.problems',
    message: 'Problems',
  }),
  'system.health.all': defineMessage({ id: 'system.health.all', message: 'All checks' }),
  'system.health.failing.indexer': defineMessage({
    id: 'system.health.failing.indexer',
    message: '{count, plural, one {# indexer failing} other {# indexers failing}}',
  }),
  'system.health.failing.downloadClient': defineMessage({
    id: 'system.health.failing.downloadClient',
    message: '{count, plural, one {# download client failing} other {# download clients failing}}',
  }),
  'system.health.failing.mediaServer': defineMessage({
    id: 'system.health.failing.mediaServer',
    message: '{count, plural, one {# media server failing} other {# media servers failing}}',
  }),
  'system.health.failing.metadataProvider': defineMessage({
    id: 'system.health.failing.metadataProvider',
    message:
      '{count, plural, one {# metadata provider failing} other {# metadata providers failing}}',
  }),
  'system.health.failing.notifier': defineMessage({
    id: 'system.health.failing.notifier',
    message: '{count, plural, one {# notifier failing} other {# notifiers failing}}',
  }),
  'system.health.failing.details': defineMessage({
    id: 'system.health.failing.details',
    message: 'Details',
  }),
  'system.health.all.hint': defineMessage({
    id: 'system.health.all.hint',
    message: '{count, plural, one {# check} other {# checks}}',
  }),
  'system.overall.running': defineMessage({ id: 'system.overall.running', message: 'Checking' }),
  'system.overall.problems': defineMessage({
    id: 'system.overall.problems',
    message: 'Problems found',
  }),
  'system.overall.attention': defineMessage({
    id: 'system.overall.attention',
    message: 'Needs attention',
  }),
  'system.overall.healthy': defineMessage({ id: 'system.overall.healthy', message: 'Healthy' }),
  'system.category.host': defineMessage({ id: 'system.category.host', message: 'Host' }),
  'system.category.storage': defineMessage({ id: 'system.category.storage', message: 'Storage' }),
  'system.category.provider': defineMessage({
    id: 'system.category.provider',
    message: 'Providers',
  }),
  'system.storage.empty': defineMessage({
    id: 'system.storage.empty',
    message: 'No root folders to check',
  }),
  'system.provider.empty': defineMessage({
    id: 'system.provider.empty',
    message: 'No providers to check',
  }),
  'system.kind.indexer': defineMessage({ id: 'system.kind.indexer', message: 'Indexer' }),
  'system.kind.downloadClient': defineMessage({
    id: 'system.kind.downloadClient',
    message: 'Download client',
  }),
  'system.kind.metadataProvider': defineMessage({
    id: 'system.kind.metadataProvider',
    message: 'Metadata provider',
  }),
  'system.kind.mediaServer': defineMessage({
    id: 'system.kind.mediaServer',
    message: 'Media server',
  }),
  'system.kind.notifier': defineMessage({ id: 'system.kind.notifier', message: 'Notifier' }),
  'system.column.component': defineMessage({ id: 'system.column.component', message: 'Component' }),
  'system.column.status': defineMessage({ id: 'system.column.status', message: 'Status' }),
  'system.column.detail': defineMessage({ id: 'system.column.detail', message: 'Detail' }),
  'system.instances': defineMessage({
    id: 'system.instances',
    message: '{count, plural, one {# instance} other {# instances}}: {keys}',
  }),
  'system.status.ok': defineMessage({ id: 'system.status.ok', message: 'Healthy' }),
  'system.status.warning': defineMessage({ id: 'system.status.warning', message: 'Warning' }),
  'system.status.error': defineMessage({ id: 'system.status.error', message: 'Failing' }),
  'system.status.disabled': defineMessage({ id: 'system.status.disabled', message: 'Disabled' }),
  'system.status.unknown': defineMessage({ id: 'system.status.unknown', message: 'Not checked' }),
  'system.status.stale': defineMessage({ id: 'system.status.stale', message: 'Stale' }),
  'system.status.lastKnown': defineMessage({
    id: 'system.status.lastKnown',
    message: 'Last result: {status}',
  }),
  'system.guidance.providerUnreachable': defineMessage({
    id: 'system.guidance.providerUnreachable',
    message:
      'Check the provider’s address, credentials and that it is running, then test it in settings.',
  }),
  'system.guidance.indexersSharedSource': defineMessage({
    id: 'system.guidance.indexersSharedSource',
    message: 'More than one of these indexers comes from the same Prowlarr, so check it first.',
  }),
  'system.guidance.indexersSharedSource.steps': defineMessage({
    id: 'system.guidance.indexersSharedSource.steps',
    message: 'What to check in Prowlarr',
  }),
  'system.guidance.providerTimeout': defineMessage({
    id: 'system.guidance.providerTimeout',
    message:
      'The provider did not answer in time. Check that it is running and reachable from this host.',
  }),
  'system.guidance.providerUnavailable': defineMessage({
    id: 'system.guidance.providerUnavailable',
    message:
      'Solarr could not start this provider. Check that its plugin is installed and its settings are valid.',
  }),
  'system.guidance.storageMissing': defineMessage({
    id: 'system.guidance.storageMissing',
    message:
      'The folder is missing or its disk is not mounted. Reconnect the disk or update the root folder.',
  }),
  'system.guidance.storagePermissions': defineMessage({
    id: 'system.guidance.storagePermissions',
    message: 'Give the user Solarr runs as read and write access to this folder.',
  }),
  'system.guidance.storageSpace': defineMessage({
    id: 'system.guidance.storageSpace',
    message: 'Free space on this disk, or move the library to a larger one.',
  }),
  'system.guidance.hostDatabase': defineMessage({
    id: 'system.guidance.hostDatabase',
    message: 'Check the disk that holds Solarr’s data directory, then restart Solarr.',
  }),
  'system.guidance.hostSpace': defineMessage({
    id: 'system.guidance.hostSpace',
    message: 'Free space on the disk that holds Solarr’s data directory.',
  }),
  'system.guidance.hostPlugins': defineMessage({
    id: 'system.guidance.hostPlugins',
    message: 'Reinstall or remove the plugins that failed to load, then restart Solarr.',
  }),
  'system.guidance.checkFailed': defineMessage({
    id: 'system.guidance.checkFailed',
    message:
      'The check itself failed. Run the checks again; if it repeats, see the diagnostic log.',
  }),
  'system.guidance.refresh': defineMessage({
    id: 'system.guidance.refresh',
    message: 'This result is not current. Run the checks to refresh it.',
  }),
  'system.guidance.firstRun': defineMessage({
    id: 'system.guidance.firstRun',
    message: 'Not checked yet. Run the checks to see its state.',
  }),
  'system.guidance.openProvider': defineMessage({
    id: 'system.guidance.openProvider',
    message: 'Open settings for {name}',
  }),
  'system.guidance.openIndexers': defineMessage({
    id: 'system.guidance.openIndexers',
    message: 'Open indexer settings',
  }),
  'system.guidance.openRootFolders': defineMessage({
    id: 'system.guidance.openRootFolders',
    message: 'Open root folders',
  }),
  'system.log.title': defineMessage({ id: 'system.log.title', message: 'Diagnostic log' }),
  'system.events.description': defineMessage({
    id: 'system.events.description',
    message:
      'Recent host messages, newest first. The first page refreshes every {seconds} seconds while it is open. Credentials and API keys are removed before a message is kept.',
  }),
  'system.log.refresh': defineMessage({ id: 'system.log.refresh', message: 'Refresh log' }),
  'system.logFiles.title': defineMessage({ id: 'system.logFiles.title', message: 'Log files' }),
  'system.logFiles.description': defineMessage({
    id: 'system.logFiles.description',
    message:
      'Kept in the logs folder of the data directory across restarts, the newest six files of about 1 MB each per log, with credentials removed. Debug also writes solarr.debug.txt, which adds why each release was rejected; the list above stays at Info.',
  }),
  'system.logFiles.pending': defineMessage({
    id: 'system.logFiles.pending',
    message: 'the log files',
  }),
  'system.logFiles.level': defineMessage({ id: 'system.logFiles.level', message: 'Log level' }),
  'system.logFiles.level.info': defineMessage({
    id: 'system.logFiles.level.info',
    message: 'Info',
  }),
  'system.logFiles.level.debug': defineMessage({
    id: 'system.logFiles.level.debug',
    message: 'Debug',
  }),
  'system.logFiles.levelFailed': defineMessage({
    id: 'system.logFiles.levelFailed',
    message: 'The log level could not be saved.',
  }),
  'system.logFiles.column.name': defineMessage({
    id: 'system.logFiles.column.name',
    message: 'File',
  }),
  'system.logFiles.column.size': defineMessage({
    id: 'system.logFiles.column.size',
    message: 'Size',
  }),
  'system.logFiles.column.modified': defineMessage({
    id: 'system.logFiles.column.modified',
    message: 'Last written',
  }),
  'system.logFiles.empty': defineMessage({
    id: 'system.logFiles.empty',
    message: 'No log files',
  }),
  'system.logFiles.empty.description': defineMessage({
    id: 'system.logFiles.empty.description',
    message: 'This host was started without a log folder, so it writes no files.',
  }),
  'system.log.pending': defineMessage({ id: 'system.log.pending', message: 'the diagnostic log' }),
  'system.log.empty': defineMessage({ id: 'system.log.empty', message: 'Nothing logged yet' }),
  'system.log.empty.description': defineMessage({
    id: 'system.log.empty.description',
    message:
      'The host keeps messages from when it last started. Problems found by health checks appear here.',
  }),
  'system.log.empty.filtered': defineMessage({
    id: 'system.log.empty.filtered',
    message: 'No messages match these filters',
  }),
  'system.log.total': defineMessage({
    id: 'system.log.total',
    message:
      '{count, plural, one {# message} other {# messages}} · newest {capacity} kept since the host started',
  }),
  'system.log.filter.level': defineMessage({ id: 'system.log.filter.level', message: 'Level' }),
  'system.log.filter.info': defineMessage({
    id: 'system.log.filter.info',
    message: 'All messages',
  }),
  'system.log.filter.warning': defineMessage({
    id: 'system.log.filter.warning',
    message: 'Warnings and errors',
  }),
  'system.log.filter.error': defineMessage({
    id: 'system.log.filter.error',
    message: 'Errors only',
  }),
  'system.log.filter.component': defineMessage({
    id: 'system.log.filter.component',
    message: 'Component',
  }),
  'system.log.filter.anyComponent': defineMessage({
    id: 'system.log.filter.anyComponent',
    message: 'Any component',
  }),
  'system.level.info': defineMessage({ id: 'system.level.info', message: 'Info' }),
  'system.level.warning': defineMessage({ id: 'system.level.warning', message: 'Warning' }),
  'system.level.error': defineMessage({ id: 'system.level.error', message: 'Error' }),
  'system.log.column.time': defineMessage({ id: 'system.log.column.time', message: 'Time' }),
  'system.log.column.level': defineMessage({ id: 'system.log.column.level', message: 'Level' }),
  'system.log.column.component': defineMessage({
    id: 'system.log.column.component',
    message: 'Component',
  }),
  'system.log.column.message': defineMessage({
    id: 'system.log.column.message',
    message: 'Message',
  }),
  'history.title': defineMessage({ id: 'history.title', message: 'What happened' }),
  'history.description': defineMessage({
    id: 'history.description',
    message:
      'Why a title was grabbed, imported or failed: every event with its release and reason, newest first.',
  }),
  'history.downloads': defineMessage({ id: 'history.downloads', message: 'Open in Downloads' }),
  'history.downloads.label': defineMessage({
    id: 'history.downloads.label',
    message: 'Open in Downloads: {title}',
  }),
  'target.history.title': defineMessage({ id: 'target.history.title', message: 'History' }),
  'target.history.description': defineMessage({
    id: 'target.history.description',
    message: 'What happened to this title: grabs, imports and failures, newest first.',
  }),
  'target.history.pending': defineMessage({
    id: 'target.history.pending',
    message: "this title's history",
  }),
  'target.history.empty': defineMessage({
    id: 'target.history.empty',
    message: 'Nothing has happened to this title yet.',
  }),
  'filter.title': defineMessage({ id: 'filter.title', message: 'Title: {title}' }),
  'filter.title.pending': defineMessage({ id: 'filter.title.pending', message: 'One title' }),
  'filter.title.missing': defineMessage({
    id: 'filter.title.missing',
    message: 'A title no longer in the library',
  }),
  'filter.title.clear': defineMessage({ id: 'filter.title.clear', message: 'Show every title' }),
  'history.pending': defineMessage({ id: 'history.pending', message: 'the history' }),
  'history.empty': defineMessage({ id: 'history.empty', message: 'Nothing has happened yet.' }),
  'history.caption': defineMessage({
    id: 'history.caption',
    message: 'What happened to each download',
  }),
  'history.total': defineMessage({
    id: 'history.total',
    message: '{count, plural, one {# event} other {# events}}',
  }),
  'history.column.position': defineMessage({ id: 'history.column.position', message: 'Event' }),
  'history.removed': defineMessage({
    id: 'history.removed',
    message: 'Removed from Downloads',
  }),
  'history.filter.event': defineMessage({
    id: 'history.filter.event',
    message: 'Event',
  }),
  'history.filter.event.any': defineMessage({
    id: 'history.filter.event.any',
    message: 'Any event',
  }),
  'history.event.grabbed': defineMessage({
    id: 'history.event.grabbed',
    message: 'Grabbed',
  }),
  'history.event.imported': defineMessage({
    id: 'history.event.imported',
    message: 'Imported',
  }),
  'history.event.failed': defineMessage({
    id: 'history.event.failed',
    message: 'Failed',
  }),
  'history.day.unknown': defineMessage({
    id: 'history.day.unknown',
    message: 'Recorded before this host kept times',
  }),
  'history.time.unknown': defineMessage({
    id: 'history.time.unknown',
    message: 'Time unknown',
  }),
  'history.detail': defineMessage({
    id: 'history.detail',
    message: 'Details for {title}: {event}',
  }),
  'history.detail.summary': defineMessage({ id: 'history.detail.summary', message: 'Details' }),
  'longText.more': defineMessage({ id: 'longText.more', message: 'Show full message' }),
  'longText.less': defineMessage({ id: 'longText.less', message: 'Show less' }),
  'history.detail.acquisition': defineMessage({
    id: 'history.detail.acquisition',
    message: 'Download number',
  }),
  'history.detail.items': defineMessage({
    id: 'history.detail.items',
    message: 'Items',
  }),
  'history.detail.message': defineMessage({
    id: 'history.detail.message',
    message: 'What the host said',
  }),
  'history.detail.silent': defineMessage({
    id: 'history.detail.silent',
    message: 'The host added nothing',
  }),
  'nav.add': defineMessage({ id: 'nav.add', message: 'Add' }),
  'nav.import': defineMessage({ id: 'nav.import', message: 'Import' }),
  'page.import.title': defineMessage({ id: 'page.import.title', message: 'Import' }),
  'import.title': defineMessage({ id: 'import.title', message: 'Import existing files' }),
  'import.description': defineMessage({
    id: 'import.description',
    message:
      'Scan a folder on the Solarr server, review what each file is, then import the files you choose. Files are hard-linked or copied into the library: the originals are never moved or changed, and nothing already in the library is replaced.',
  }),
  'import.folder': defineMessage({ id: 'import.folder', message: 'Folder to scan' }),
  'import.folder.hint': defineMessage({
    id: 'import.folder.hint',
    message: 'An absolute path on the Solarr server. Subfolders are scanned too.',
  }),
  'import.browser.description': defineMessage({
    id: 'import.browser.description',
    message: 'Choose a folder of files to review. Solarr only reads this folder.',
  }),
  'import.scan': defineMessage({ id: 'import.scan', message: 'Scan folder' }),
  'import.scanning': defineMessage({ id: 'import.scanning', message: 'Scanning…' }),
  'import.scan.subject': defineMessage({ id: 'import.scan.subject', message: 'the folder scan' }),
  'import.start.title': defineMessage({
    id: 'import.start.title',
    message: 'Choose a folder to review',
  }),
  'import.start.description': defineMessage({
    id: 'import.start.description',
    message: 'Nothing is imported until you review the files and choose which to import.',
  }),
  'import.empty.title': defineMessage({
    id: 'import.empty.title',
    message: 'No media files found',
  }),
  'import.empty.description': defineMessage({
    id: 'import.empty.description',
    message: 'This folder and its subfolders hold no files Solarr can import.',
  }),
  'import.truncated': defineMessage({
    id: 'import.truncated',
    message:
      'Only part of this folder was scanned: it holds more files or deeper folders than one scan reads. Scan a subfolder to review the rest.',
  }),
  'import.review.title': defineMessage({ id: 'import.review.title', message: 'Review files' }),
  'import.review.description': defineMessage({
    id: 'import.review.description',
    message:
      'Files found in {folder}. Check each match and destination; change any match that is wrong.',
  }),
  'import.selectReady': defineMessage({
    id: 'import.selectReady',
    message:
      '{count, plural, =0 {No files ready to import} one {Select the # file ready to import} other {Select all # files ready to import}}',
  }),
  'import.run': defineMessage({
    id: 'import.run',
    message:
      '{count, plural, =0 {Import selected files} one {Import # file} other {Import # files}}',
  }),
  'import.running': defineMessage({ id: 'import.running', message: 'Importing…' }),
  'import.run.subject': defineMessage({ id: 'import.run.subject', message: 'the import' }),
  'import.failed': defineMessage({
    id: 'import.failed',
    message: 'The files could not be imported',
  }),
  'import.outcome': defineMessage({
    id: 'import.outcome',
    message:
      '{imported, plural, one {Imported # file} other {Imported # files}}, already imported {already}, failed {failed}.',
  }),
  'import.select': defineMessage({ id: 'import.select', message: 'Import {path}' }),
  'import.change': defineMessage({ id: 'import.change', message: 'Change match' }),
  'import.change.label': defineMessage({
    id: 'import.change.label',
    message: 'Change match for {path}',
  }),
  'import.change.close': defineMessage({ id: 'import.change.close', message: 'Close' }),
  'import.change.clear': defineMessage({ id: 'import.change.clear', message: 'Clear match' }),
  'import.change.close.label': defineMessage({
    id: 'import.change.close.label',
    message: 'Close match editor for {path}',
  }),
  'import.as': defineMessage({ id: 'import.as', message: 'Import as' }),
  'import.as.ambiguous': defineMessage({
    id: 'import.as.ambiguous',
    message: 'More than one title matches. Choose one.',
  }),
  'import.as.none': defineMessage({
    id: 'import.as.none',
    message: 'No match',
  }),
  'import.destination': defineMessage({ id: 'import.destination', message: 'Destination' }),
  'import.quality': defineMessage({ id: 'import.quality', message: 'Quality' }),
  'import.need.attention': defineMessage({
    id: 'import.need.attention',
    message: 'Needs attention',
  }),
  'import.need.ready': defineMessage({ id: 'import.need.ready', message: 'Ready to import' }),
  'import.need.done': defineMessage({ id: 'import.need.done', message: 'Already imported' }),
  'import.parts': defineMessage({
    id: 'import.parts',
    message: 'Files of {path}',
  }),
  'import.destination.range': defineMessage({
    id: 'import.destination.range',
    message: '{first} to {last}',
  }),
  'import.group.loose': defineMessage({
    id: 'import.group.loose',
    message: 'Loose files',
  }),
  'import.hand.hint': defineMessage({
    id: 'import.hand.hint',
    message: 'Tick the files that make up one title to match them together.',
  }),
  'import.hand.all': defineMessage({
    id: 'import.hand.all',
    message: 'All loose files',
  }),
  'import.hand.tick': defineMessage({
    id: 'import.hand.tick',
    message: 'Group {path}',
  }),
  'import.hand.match': defineMessage({
    id: 'import.hand.match',
    message: '{count, plural, =0 {Match selected files together} other {Match # files together}}',
  }),
  'import.hand.order': defineMessage({
    id: 'import.hand.order',
    message: 'Files in this order',
  }),
  'import.hand.separate': defineMessage({
    id: 'import.hand.separate',
    message: 'Separate these files',
  }),
  'import.group.untitled': defineMessage({
    id: 'import.group.untitled',
    message: 'No title in the file name',
  }),
  'import.group.files': defineMessage({
    id: 'import.group.files',
    message: '{count, plural, one {# file} other {# files}}',
  }),
  'import.group.imported': defineMessage({
    id: 'import.group.imported',
    message: '{count} imported',
  }),
  'import.group.failed': defineMessage({ id: 'import.group.failed', message: '{count} failed' }),
  'import.group.unmatched': defineMessage({
    id: 'import.group.unmatched',
    message: 'Nothing in the library matches. Add the title, or choose one for each file.',
  }),
  'import.group.to': defineMessage({ id: 'import.group.to', message: 'To' }),
  'import.group.more': defineMessage({
    id: 'import.group.more',
    message: '{count, plural, one {Show # more file} other {Show # more files}}',
  }),
  'import.selectGroup': defineMessage({ id: 'import.selectGroup', message: 'Import {group}' }),
  'import.add': defineMessage({ id: 'import.add', message: 'Add this title' }),
  'import.add.any': defineMessage({ id: 'import.add.any', message: 'Add a title' }),
  'import.add.label': defineMessage({ id: 'import.add.label', message: 'Add this title: {title}' }),
  'import.add.title': defineMessage({
    id: 'import.add.title',
    message: 'Add the title these files belong to',
  }),
  'import.add.reading': defineMessage({
    id: 'import.add.reading',
    message: '{title} was added. Reading the folder again…',
  }),
  'import.add.done': defineMessage({ id: 'import.add.done', message: '{title} was added.' }),
  'import.column.select': defineMessage({ id: 'import.column.select', message: 'Import' }),
  'import.column.file': defineMessage({ id: 'import.column.file', message: 'File' }),
  'import.column.size': defineMessage({ id: 'import.column.size', message: 'Size' }),
  'import.details': defineMessage({ id: 'import.details', message: 'Details and match' }),
  'import.details.label': defineMessage({
    id: 'import.details.label',
    message: 'Details and match for {path}',
  }),
  'import.result.imported': defineMessage({ id: 'import.result.imported', message: 'Imported' }),
  'import.result.already': defineMessage({
    id: 'import.result.already',
    message: 'Already imported',
  }),
  'import.result.failed': defineMessage({ id: 'import.result.failed', message: 'Failed' }),
  'import.candidates': defineMessage({
    id: 'import.candidates',
    message: 'Titles that match this file',
  }),
  'import.candidate': defineMessage({ id: 'import.candidate', message: 'Use {title}: {items}' }),
  'import.candidate.folder': defineMessage({
    id: 'import.candidate.folder',
    message: '{label} · {folder}',
  }),
  'import.candidate.title': defineMessage({
    id: 'import.candidate.title',
    message: 'Use {title}',
  }),
  'import.items': defineMessage({
    id: 'import.items',
    message:
      '{count, plural, one {What this file is in {title}} other {What these files are in {title}}}',
  }),
  'import.items.subject': defineMessage({ id: 'import.items.subject', message: 'the items' }),
  'import.apply': defineMessage({ id: 'import.apply', message: 'Use this match' }),
  'import.apply.pending': defineMessage({ id: 'import.apply.pending', message: 'Checking…' }),
  'import.apply.subject': defineMessage({ id: 'import.apply.subject', message: 'the match' }),
  'import.apply.failed': defineMessage({
    id: 'import.apply.failed',
    message: 'The match could not be checked',
  }),
  'import.apply.refused': defineMessage({
    id: 'import.apply.refused',
    message: 'This match cannot be imported: {reason}',
  }),
  'import.search': defineMessage({ id: 'import.search', message: 'Find a library title' }),
  'import.search.placeholder': defineMessage({
    id: 'import.search.placeholder',
    message: 'Type a title',
  }),
  'import.search.pending': defineMessage({ id: 'import.search.pending', message: 'Searching…' }),
  'import.search.failed': defineMessage({
    id: 'import.search.failed',
    message: 'The library could not be searched',
  }),
  'import.search.empty': defineMessage({
    id: 'import.search.empty',
    message: 'No library title matches',
  }),
  'page.add.title': defineMessage({ id: 'page.add.title', message: 'Add' }),
  'add.title': defineMessage({ id: 'add.title', message: 'Find something to add' }),
  'add.description': defineMessage({
    id: 'add.description',
    message: 'Search by title to add it to your library.',
  }),
  'add.form.label': defineMessage({ id: 'add.form.label', message: 'Metadata search' }),
  'add.search': defineMessage({ id: 'add.search', message: 'Title' }),
  'add.search.hint': defineMessage({
    id: 'add.search.hint',
    message: 'Search your configured metadata providers.',
  }),
  'add.search.submit': defineMessage({ id: 'add.search.submit', message: 'Search' }),
  'add.pending': defineMessage({ id: 'add.pending', message: 'matching titles' }),
  'add.prompt': defineMessage({ id: 'add.prompt', message: 'Search for a title' }),
  'add.prompt.description': defineMessage({
    id: 'add.prompt.description',
    message: 'Type what it is called and search.',
  }),
  'add.noResults': defineMessage({
    id: 'add.noResults',
    message: 'Nothing matched “{term}”',
  }),
  'add.noResults.description': defineMessage({
    id: 'add.noResults.description',
    message: 'Try a shorter title, or the original-language title.',
  }),
  'add.resultCount': defineMessage({
    id: 'add.resultCount',
    message: '{count, plural, one {# result} other {# results}}',
  }),
  'add.unavailable.fix': defineMessage({
    id: 'add.unavailable.fix',
    message: 'Configure metadata providers',
  }),
  'add.unavailable': defineMessage({
    id: 'add.unavailable',
    message: '{kind} could not be searched',
  }),
  'add.noSource': defineMessage({
    id: 'add.noSource',
    message: 'No source for {kinds}.',
  }),
  'add.noSource.add': defineMessage({
    id: 'add.noSource.add',
    message: 'Add one',
  }),
  'add.owned': defineMessage({
    id: 'add.owned',
    message: 'In your library',
  }),
  'add.open': defineMessage({
    id: 'add.open',
    message: 'Open',
  }),
  'add.open.label': defineMessage({
    id: 'add.open.label',
    message: 'Open {title}',
  }),
  'add.monitor.all': defineMessage({
    id: 'add.monitor.all',
    message: 'All episodes',
  }),
  'add.monitor.future': defineMessage({
    id: 'add.monitor.future',
    message: 'Future episodes',
  }),
  'add.monitor.recent': defineMessage({
    id: 'add.monitor.recent',
    message: 'Episodes from the last 90 days and later',
  }),
  'add.monitor.firstSeason': defineMessage({
    id: 'add.monitor.firstSeason',
    message: 'The first season',
  }),
  'add.monitor.latestSeason': defineMessage({
    id: 'add.monitor.latestSeason',
    message: 'The latest season',
  }),
  'add.monitor.pilot': defineMessage({
    id: 'add.monitor.pilot',
    message: 'Only the first episode',
  }),
  'add.monitor.none': defineMessage({
    id: 'add.monitor.none',
    message: 'Nothing',
  }),
  'add.monitor.hint': defineMessage({
    id: 'add.monitor.hint',
    message: 'Specials are left out; the title’s page can add them.',
  }),
  'add.search.now': defineMessage({
    id: 'add.search.now',
    message: 'Search for it now',
  }),
  'add.search.now.series': defineMessage({
    id: 'add.search.now.series',
    message: 'Search now for the monitored episodes that are out',
  }),
  'add.outcome.added': defineMessage({
    id: 'add.outcome.added',
    message: 'Added to your library.',
  }),
  'add.outcome.already': defineMessage({
    id: 'add.outcome.already',
    message: 'It was already in your library, so nothing changed.',
  }),
  'add.outcome.starting': defineMessage({
    id: 'add.outcome.starting',
    message: 'Added to your library. Starting the search…',
  }),
  'add.outcome.searching': defineMessage({
    id: 'add.outcome.searching',
    message: 'Added to your library. Searching for it now.',
  }),
  'add.outcome.nothing': defineMessage({
    id: 'add.outcome.nothing',
    message: 'Added to your library. Nothing is out yet to search for.',
  }),
  'add.outcome.searchFailed': defineMessage({
    id: 'add.outcome.searchFailed',
    message: 'Added to your library, but the search did not start: {reason}',
  }),
  'add.choose': defineMessage({ id: 'add.choose', message: 'Add…' }),
  'add.choose.label': defineMessage({ id: 'add.choose.label', message: 'Add {title}' }),
  'add.confirm': defineMessage({ id: 'add.confirm', message: 'Add {title}' }),
  'add.destinations.pending': defineMessage({
    id: 'add.destinations.pending',
    message: 'root folders and profiles',
  }),
  'add.rootFolder': defineMessage({ id: 'add.rootFolder', message: 'Root folder' }),
  'add.profile': defineMessage({ id: 'add.profile', message: 'Quality profile' }),
  'add.monitored': defineMessage({ id: 'add.monitored', message: 'Monitor' }),
  'add.minimumAvailability': defineMessage({
    id: 'add.minimumAvailability',
    message: 'Minimum availability',
  }),
  'add.numbering': defineMessage({ id: 'add.numbering', message: 'Numbering' }),
  'add.numbering.suggested': defineMessage({
    id: 'add.numbering.suggested',
    message: 'As metadata suggests',
  }),
  'add.numbering.hint': defineMessage({
    id: 'add.numbering.hint',
    message: 'Anime for a series listed as one, otherwise Standard.',
  }),
  'add.monitored.yes': defineMessage({ id: 'add.monitored.yes', message: 'Monitor it' }),
  'add.monitored.no': defineMessage({
    id: 'add.monitored.no',
    message: 'Add without monitoring',
  }),
  'add.submit': defineMessage({ id: 'add.submit', message: 'Add to library' }),
  'add.submitting': defineMessage({ id: 'add.submitting', message: 'Adding…' }),
  'add.submitting.subject': defineMessage({
    id: 'add.submitting.subject',
    message: 'the new library entry',
  }),
  'add.cancel': defineMessage({ id: 'add.cancel', message: 'Cancel' }),
  'add.failed': defineMessage({ id: 'add.failed', message: 'The title was not added' }),
  'add.dismiss': defineMessage({ id: 'add.dismiss', message: 'Dismiss' }),
  'add.unconfigured': defineMessage({
    id: 'add.unconfigured',
    message: 'It cannot be added yet',
  }),
  'add.unconfigured.description.profile': defineMessage({
    id: 'add.unconfigured.description.profile',
    message: 'A quality profile is needed first.',
  }),
  'add.unconfigured.description.rootFolder': defineMessage({
    id: 'add.unconfigured.description.rootFolder',
    message: 'A root folder to file it in is needed first.',
  }),
  'add.unconfigured.profile': defineMessage({
    id: 'add.unconfigured.profile',
    message: 'Add a quality profile',
  }),
  'add.unconfigured.rootFolder': defineMessage({
    id: 'add.unconfigured.rootFolder',
    message: 'Add a root folder',
  }),
  'add.unconfigured.description': defineMessage({
    id: 'add.unconfigured.description',
    message: 'A root folder and a quality profile are needed before a title can be added.',
  }),
  'action.cancel': defineMessage({
    id: 'action.cancel',
    message: 'Cancel',
  }),
  'action.dismiss': defineMessage({
    id: 'action.dismiss',
    message: 'Dismiss',
  }),
  'target.column.choose': defineMessage({
    id: 'target.column.choose',
    message: 'Choose',
  }),
  'target.items.choose': defineMessage({
    id: 'target.items.choose',
    message: 'Choose {item}',
  }),
  'target.items.selected': defineMessage({
    id: 'target.items.selected',
    message: '{count, plural, =0 {No items chosen} one {# item chosen} other {# items chosen}}',
  }),
  'target.items.selection': defineMessage({
    id: 'target.items.selection',
    message: 'Chosen items',
  }),
  'target.items.clear': defineMessage({
    id: 'target.items.clear',
    message: 'Clear the selection',
  }),
  'target.items.monitor': defineMessage({
    id: 'target.items.monitor',
    message: 'Monitor',
  }),
  'target.items.unmonitor': defineMessage({
    id: 'target.items.unmonitor',
    message: 'Unmonitor',
  }),
  'target.items.files.remove': defineMessage({
    id: 'target.items.files.remove',
    message: 'Remove files',
  }),
  'target.items.files.remove.question': defineMessage({
    id: 'target.items.files.remove.question',
    message:
      '{count, plural, one {Remove the file recorded for # item?} other {Remove the files recorded for # items?}}',
  }),
  'target.items.files.remove.consequence': defineMessage({
    id: 'target.items.files.remove.consequence',
    message:
      'Solarr will mark these items missing and may download them again. The files stay on disk unless you choose otherwise.',
  }),
  'target.items.files.remove.deleteFiles': defineMessage({
    id: 'target.items.files.remove.deleteFiles',
    message: 'Also delete the files from disk',
  }),
  'target.items.files.remove.confirm': defineMessage({
    id: 'target.items.files.remove.confirm',
    message: '{count, plural, one {Remove # file} other {Remove # files}}',
  }),
  'target.items.files.remove.failed': defineMessage({
    id: 'target.items.files.remove.failed',
    message: 'The files were not removed',
  }),
  'target.items.files.removed': defineMessage({
    id: 'target.items.files.removed',
    message:
      '{count, plural, =0 {No files removed.} one {# file removed.} other {# files removed.}}',
  }),
  'target.items.files.failedItem': defineMessage({
    id: 'target.items.files.failedItem',
    message: '{item}: {error}',
  }),
  'target.monitoring': defineMessage({
    id: 'target.monitoring',
    message: 'Monitor this title',
  }),
  'target.monitoring.off': defineMessage({
    id: 'target.monitoring.off',
    message: 'Unmonitor this title',
  }),
  'target.monitoring.subject': defineMessage({
    id: 'target.monitoring.subject',
    message: 'the monitoring change',
  }),
  'target.monitoring.failed': defineMessage({
    id: 'target.monitoring.failed',
    message: 'Monitoring was not changed',
  }),
  'target.monitoring.preset.label': defineMessage({
    id: 'target.monitoring.preset.label',
    message: 'Monitoring',
  }),
  'target.monitoring.preset.all': defineMessage({
    id: 'target.monitoring.preset.all',
    message: 'All existing items',
  }),
  'target.monitoring.preset.missing': defineMessage({
    id: 'target.monitoring.preset.missing',
    message: 'Missing existing items',
  }),
  'target.monitoring.preset.future': defineMessage({
    id: 'target.monitoring.preset.future',
    message: 'Future episodes',
  }),
  'target.monitoring.preset.none': defineMessage({
    id: 'target.monitoring.preset.none',
    message: 'None',
  }),
  'target.monitoring.custom': defineMessage({
    id: 'target.monitoring.custom',
    message: 'Custom',
  }),
  'target.monitoring.customCount': defineMessage({
    id: 'target.monitoring.customCount',
    message: 'Custom ({monitored} of {total})',
  }),
  'target.monitoring.confirm.title': defineMessage({
    id: 'target.monitoring.confirm.title',
    message: 'Change monitoring?',
  }),
  'target.monitoring.confirm.all': defineMessage({
    id: 'target.monitoring.confirm.all',
    message:
      'Monitor all {count, plural, one {# existing item} other {# existing items}} for {title}. Automatic searches may start for missing items.',
  }),
  'target.monitoring.confirm.missing': defineMessage({
    id: 'target.monitoring.confirm.missing',
    message:
      'Monitor only the {count, plural, one {# missing item} other {# missing items}} for {title} and unmonitor items that already have files.',
  }),
  'target.monitoring.confirm.future': defineMessage({
    id: 'target.monitoring.confirm.future',
    message:
      '{count, plural, =0 {{title} has no upcoming episodes listed. Every existing episode will be unmonitored.} one {Monitor only the # episode of {title} that is still to air or undated. All others will be unmonitored, including specials.} other {Monitor only the # episodes of {title} that are still to air or undated. All others will be unmonitored, including specials.}}',
  }),
  'target.monitoring.confirm.none': defineMessage({
    id: 'target.monitoring.confirm.none',
    message:
      'Unmonitor {title} and all {count, plural, one {# existing item} other {# existing items}}.',
  }),
  'target.monitoring.confirm.apply': defineMessage({
    id: 'target.monitoring.confirm.apply',
    message: 'Apply monitoring',
  }),
  'target.monitoring.saved': defineMessage({
    id: 'target.monitoring.saved',
    message: 'Monitoring saved.',
  }),
  'target.item.monitoring.label': defineMessage({
    id: 'target.item.monitoring.label',
    message: 'Monitor {item}',
  }),
  'target.item.monitoring.failed': defineMessage({
    id: 'target.item.monitoring.failed',
    message: 'Monitoring for {item} was not changed',
  }),
  'target.refresh': defineMessage({
    id: 'target.refresh',
    message: 'Refresh',
  }),
  'target.refresh.subject': defineMessage({
    id: 'target.refresh.subject',
    message: 'the refresh',
  }),
  'target.refresh.failed': defineMessage({
    id: 'target.refresh.failed',
    message: 'The title was not refreshed',
  }),
  'target.refresh.done': defineMessage({
    id: 'target.refresh.done',
    message: 'Refreshed {title}: {added, plural, one {# new item} other {# new items}}.',
  }),
  'target.refresh.retained': defineMessage({
    id: 'target.refresh.retained',
    message:
      '{count, plural, one {# item is} other {# items are}} no longer listed by the provider, kept.',
  }),
  'target.remove': defineMessage({
    id: 'target.remove',
    message: 'Remove',
  }),
  'target.remove.question': defineMessage({
    id: 'target.remove.question',
    message: 'Remove {title} from the library?',
  }),
  'target.remove.consequence': defineMessage({
    id: 'target.remove.consequence',
    message:
      'Solarr will forget this title. Its managed files stay on disk unless you choose otherwise.',
  }),
  'target.remove.deleteFiles': defineMessage({
    id: 'target.remove.deleteFiles',
    message: 'Also delete files from disk',
  }),
  'target.remove.deleteFiles.warning': defineMessage({
    id: 'target.remove.deleteFiles.warning',
    message:
      'Managed library files will be permanently deleted. Download-client data and torrents are not changed.',
  }),
  'target.remove.file.failed': defineMessage({
    id: 'target.remove.file.failed',
    message: '{path}: {error}',
  }),
  'target.remove.confirm': defineMessage({
    id: 'target.remove.confirm',
    message: 'Remove it',
  }),
  'target.remove.subject': defineMessage({
    id: 'target.remove.subject',
    message: 'the removal',
  }),
  'target.remove.failed': defineMessage({
    id: 'target.remove.failed',
    message: 'The title was not removed',
  }),
  'target.file.remove': defineMessage({
    id: 'target.file.remove',
    message: 'Remove file',
  }),
  'target.file.remove.label': defineMessage({
    id: 'target.file.remove.label',
    message: 'Remove file: {item}',
  }),
  'target.file.remove.question': defineMessage({
    id: 'target.file.remove.question',
    message: 'Remove the file recorded for {item}?',
  }),
  'target.file.remove.consequence': defineMessage({
    id: 'target.file.remove.consequence',
    message:
      'Solarr will mark this item missing and may download it again. The file stays on disk unless you choose otherwise.',
  }),
  'target.file.remove.deleteFile': defineMessage({
    id: 'target.file.remove.deleteFile',
    message: 'Also delete file from disk',
  }),
  'target.file.remove.confirm': defineMessage({
    id: 'target.file.remove.confirm',
    message: 'Remove it',
  }),
  'target.file.remove.subject': defineMessage({
    id: 'target.file.remove.subject',
    message: 'the file removal',
  }),
  'target.file.remove.failed': defineMessage({
    id: 'target.file.remove.failed',
    message: 'The file for {item} was not removed',
  }),
  'target.file.remove.outcome.preserved': defineMessage({
    id: 'target.file.remove.outcome.preserved',
    message: 'The file was removed from Solarr. It remains on disk.',
  }),
  'target.file.remove.outcome.deleted': defineMessage({
    id: 'target.file.remove.outcome.deleted',
    message: 'The file was removed and deleted from disk.',
  }),
  'target.file.remove.outcome.already_missing': defineMessage({
    id: 'target.file.remove.outcome.already_missing',
    message: 'The file was already missing. Its record was removed.',
  }),
  'target.file.remove.outcome.failed': defineMessage({
    id: 'target.file.remove.outcome.failed',
    message: 'The file was not removed: {error}',
  }),
  'target.search': defineMessage({
    id: 'target.search',
    message: 'Search',
  }),
  'target.search.subject': defineMessage({
    id: 'target.search.subject',
    message: 'the search',
  }),
  'target.search.failed': defineMessage({
    id: 'target.search.failed',
    message: 'The search did not run',
  }),
  'target.search.running': defineMessage({
    id: 'target.search.running',
    message: '{count, plural, one {# search running} other {# searches running}}',
  }),
  'target.search.outcome': defineMessage({
    id: 'target.search.outcome',
    message: '{state}: {message}',
  }),
  'target.manualSearch': defineMessage({
    id: 'target.manualSearch',
    message: 'Search by hand',
  }),
  'release.search.title': defineMessage({
    id: 'release.search.title',
    message: 'Search by hand for {title}',
  }),
  'release.caption': defineMessage({
    id: 'release.caption',
    message: 'Releases found for {title}',
  }),
  'release.pending': defineMessage({
    id: 'release.pending',
    message: 'the releases',
  }),
  'release.empty': defineMessage({
    id: 'release.empty',
    message: 'No indexer returned anything',
  }),
  'release.empty.description': defineMessage({
    id: 'release.empty.description',
    message: 'Nothing was found for these items. Check that an indexer is configured and enabled.',
  }),
  'release.count': defineMessage({
    id: 'release.count',
    message: '{count, plural, one {# release} other {# releases}}',
  }),
  'release.column.release': defineMessage({
    id: 'release.column.release',
    message: 'Release',
  }),
  'release.column.quality': defineMessage({
    id: 'release.column.quality',
    message: 'Quality',
  }),
  'release.column.size': defineMessage({
    id: 'release.column.size',
    message: 'Size',
  }),
  'release.column.seeders': defineMessage({
    id: 'release.column.seeders',
    message: 'Seeders',
  }),
  'release.column.verdict': defineMessage({
    id: 'release.column.verdict',
    message: 'Verdict',
  }),
  'release.languages.unstated': defineMessage({
    id: 'release.languages.unstated',
    message: 'Not stated',
  }),
  'release.hideRefused': defineMessage({
    id: 'release.hideRefused',
    message: 'Hide {count, plural, one {# refused} other {# refused}}',
  }),
  'release.filter.label': defineMessage({
    id: 'release.filter.label',
    message: 'Filter releases',
  }),
  'release.filter.placeholder': defineMessage({
    id: 'release.filter.placeholder',
    message: 'Filter by title, HDR, group, indexer…',
  }),
  'release.filter.allQualities': defineMessage({
    id: 'release.filter.allQualities',
    message: 'All qualities',
  }),
  'release.filter.empty': defineMessage({
    id: 'release.filter.empty',
    message: 'No releases match the current filter.',
  }),
  'release.column.languages': defineMessage({
    id: 'release.column.languages',
    message: 'Languages',
  }),
  'release.column.score': defineMessage({
    id: 'release.column.score',
    message: 'Score',
  }),
  'release.column.age': defineMessage({
    id: 'release.column.age',
    message: 'Age',
  }),
  'release.details': defineMessage({
    id: 'release.details',
    message: 'Why, and more',
  }),
  'release.details.label': defineMessage({
    id: 'release.details.label',
    message: 'Details for {title}',
  }),
  'release.fact.seeders': defineMessage({
    id: 'release.fact.seeders',
    message: '{count, plural, one {# seeder} other {# seeders}}',
  }),
  'release.fact.languages': defineMessage({
    id: 'release.fact.languages',
    message: 'Languages: {languages}',
  }),
  'release.fact.score': defineMessage({
    id: 'release.fact.score',
    message: 'Score {score, number}',
  }),
  'release.fact.formats': defineMessage({
    id: 'release.fact.formats',
    message: 'Custom formats: {formats}',
  }),
  'release.fact.published': defineMessage({
    id: 'release.fact.published',
    message: 'Posted {date}',
  }),
  'release.refused.downloading': defineMessage({
    id: 'release.refused.downloading',
    message: 'Already downloading',
  }),
  'release.refused.formatScore': defineMessage({
    id: 'release.refused.formatScore',
    message: 'Score too low',
  }),
  'release.refused.language': defineMessage({
    id: 'release.refused.language',
    message: 'Wrong language',
  }),
  'release.refused.mismatch': defineMessage({
    id: 'release.refused.mismatch',
    message: 'Not what was asked for',
  }),
  'release.refused.notUpgrade': defineMessage({
    id: 'release.refused.notUpgrade',
    message: 'Not an upgrade',
  }),
  'release.refused.quality': defineMessage({
    id: 'release.refused.quality',
    message: 'Quality not in the profile',
  }),
  'release.refused.seeders': defineMessage({
    id: 'release.refused.seeders',
    message: 'Too few seeders',
  }),
  'release.refused.size': defineMessage({
    id: 'release.refused.size',
    message: 'Outside the size limits',
  }),
  'release.column.action': defineMessage({
    id: 'release.column.action',
    message: 'Action',
  }),
  'release.accepted': defineMessage({
    id: 'release.accepted',
    message: 'Accepted',
  }),
  'release.refused': defineMessage({
    id: 'release.refused',
    message: 'Refused',
  }),
  'release.unpickable': defineMessage({
    id: 'release.unpickable',
    message: 'Not this title',
  }),
  'release.foreign': defineMessage({
    id: 'release.foreign',
    message:
      '{count, plural, one {# release for another title} other {# releases for other titles}}',
  }),
  'release.foreign.hint': defineMessage({
    id: 'release.foreign.hint',
    message: 'Their names do not match this title, so they cannot be grabbed.',
  }),
  'release.foreign.caption': defineMessage({
    id: 'release.foreign.caption',
    message: 'Releases for other titles found by the search for {title}',
  }),
  'release.grab': defineMessage({
    id: 'release.grab',
    message: 'Grab',
  }),
  'release.grab.label': defineMessage({
    id: 'release.grab.label',
    message: 'Grab {title}',
  }),
  'release.grab.subject': defineMessage({
    id: 'release.grab.subject',
    message: 'the grab',
  }),
  'release.grab.failed': defineMessage({
    id: 'release.grab.failed',
    message: 'The release was not grabbed',
  }),
  'release.grabbed': defineMessage({
    id: 'release.grabbed',
    message: '{state}: {message}',
  }),
  'queue.column.actions': defineMessage({
    id: 'queue.column.actions',
    message: 'Actions',
  }),
  'queue.rejections.category.mismatch': defineMessage({
    id: 'queue.rejections.category.mismatch',
    message: '{count, plural, one {# not what was asked for} other {# not what was asked for}}',
  }),
  'queue.rejections.category.quality': defineMessage({
    id: 'queue.rejections.category.quality',
    message:
      '{count, plural, one {# quality not in the profile} other {# quality not in the profile}}',
  }),
  'queue.rejections.category.language': defineMessage({
    id: 'queue.rejections.category.language',
    message: '{count, plural, one {# wrong language} other {# wrong language}}',
  }),
  'queue.rejections.category.format_score': defineMessage({
    id: 'queue.rejections.category.format_score',
    message: '{count, plural, one {# below the format score} other {# below the format score}}',
  }),
  'queue.rejections.category.not_upgrade': defineMessage({
    id: 'queue.rejections.category.not_upgrade',
    message: '{count, plural, one {# not an upgrade} other {# not an upgrade}}',
  }),
  'queue.rejections.category.size': defineMessage({
    id: 'queue.rejections.category.size',
    message: '{count, plural, one {# outside the size limits} other {# outside the size limits}}',
  }),
  'queue.rejections.category.seeders': defineMessage({
    id: 'queue.rejections.category.seeders',
    message:
      '{count, plural, one {# below the minimum seeders} other {# below the minimum seeders}}',
  }),
  'queue.rejections.category.blocklisted': defineMessage({
    id: 'queue.rejections.category.blocklisted',
    message: '{count, plural, one {# blocklisted} other {# blocklisted}}',
  }),
  'queue.rejections.category.downloading': defineMessage({
    id: 'queue.rejections.category.downloading',
    message: '{count, plural, one {# already downloading} other {# already downloading}}',
  }),
  'queue.rejections.category.other': defineMessage({
    id: 'queue.rejections.category.other',
    message: '{count, plural, one {# other reason} other {# other reasons}}',
  }),
  'queue.rejections.times': defineMessage({
    id: 'queue.rejections.times',
    message: '{count}×',
  }),
  'queue.rejections.title': defineMessage({
    id: 'queue.rejections.title',
    message: 'Refused releases',
  }),
  'queue.rejections.profiles': defineMessage({
    id: 'queue.rejections.profiles',
    message: 'Review quality profiles',
  }),
  'queue.rejections.sizes': defineMessage({
    id: 'queue.rejections.sizes',
    message: 'Review quality sizes',
  }),
  'queue.rejections.blocklist': defineMessage({
    id: 'queue.rejections.blocklist',
    message: 'Open the blocklist',
  }),
  'queue.import': defineMessage({
    id: 'queue.import',
    message: 'Import',
  }),
  'queue.import.label': defineMessage({
    id: 'queue.import.label',
    message: 'Import {title}',
  }),
  'queue.importAgain': defineMessage({
    id: 'queue.importAgain',
    message: 'Try the import again',
  }),
  'queue.importAgain.label': defineMessage({
    id: 'queue.importAgain.label',
    message: 'Try importing {title} again',
  }),
  'queue.importWaiting': defineMessage({
    id: 'queue.importWaiting',
    message: 'Import waiting',
  }),
  'queue.importWaiting.client': defineMessage({
    id: 'queue.importWaiting.client',
    message: 'Download client settings',
  }),
  'queue.import.subject': defineMessage({
    id: 'queue.import.subject',
    message: 'the import',
  }),
  'queue.import.failed': defineMessage({
    id: 'queue.import.failed',
    message: 'The import did not run',
  }),
  'queue.import.outcome': defineMessage({
    id: 'queue.import.outcome',
    message: '{state}: {message}',
  }),
  'queue.retry': defineMessage({
    id: 'queue.retry',
    message: 'Retry',
  }),
  'queue.retry.label': defineMessage({
    id: 'queue.retry.label',
    message: 'Retry {title}',
  }),
  'queue.retry.subject': defineMessage({
    id: 'queue.retry.subject',
    message: 'the retry',
  }),
  'queue.retry.failed': defineMessage({
    id: 'queue.retry.failed',
    message: 'The retry did not run',
  }),
  'queue.retry.outcome': defineMessage({
    id: 'queue.retry.outcome',
    message: 'Started again as a new download ({state}).',
  }),
  'queue.remove': defineMessage({
    id: 'queue.remove',
    message: 'Remove',
  }),
  'queue.remove.label': defineMessage({
    id: 'queue.remove.label',
    message: 'Remove {title}',
  }),
  'queue.remove.confirm': defineMessage({
    id: 'queue.remove.confirm',
    message: 'Remove it',
  }),
  'queue.remove.question': defineMessage({
    id: 'queue.remove.question',
    message: 'Remove {title} from the queue?',
  }),
  'queue.remove.question.withData': defineMessage({
    id: 'queue.remove.question.withData',
    message: 'Remove {title} from the queue and delete its downloaded data?',
  }),
  'queue.remove.keepsData': defineMessage({
    id: 'queue.remove.keepsData',
    message: 'The downloaded data is left alone.',
  }),
  'queue.remove.deleteData': defineMessage({
    id: 'queue.remove.deleteData',
    message: 'Delete the downloaded data as well',
  }),
  'seeding.checking': defineMessage({
    id: 'seeding.checking',
    message: 'Checking whether the download client has finished seeding it…',
  }),
  'seeding.notMet': defineMessage({
    id: 'seeding.notMet',
    message:
      'The download client is still seeding it. Deleting the data now stops that, and a private tracker may count it against you.',
  }),
  'seeding.unknown': defineMessage({
    id: 'seeding.unknown',
    message:
      'Solarr cannot tell whether the download client has finished seeding it. Deleting the data may stop seeding a private tracker still expects.',
  }),
  'seeding.selection': defineMessage({
    id: 'seeding.selection',
    message:
      'Imported and failed entries lose their transfer in the download client too, even while it is still seeding.',
  }),
  'queue.remove.subject': defineMessage({
    id: 'queue.remove.subject',
    message: 'the removal',
  }),
  'queue.remove.failed': defineMessage({
    id: 'queue.remove.failed',
    message: 'The download was not removed',
  }),
  'queue.removed': defineMessage({
    id: 'queue.removed',
    message: '{title} was removed from the queue.',
  }),
  'queue.removed.withData': defineMessage({
    id: 'queue.removed.withData',
    message: '{title} was removed and its downloaded data deleted.',
  }),
  'queue.removed.leftBehind': defineMessage({
    id: 'queue.removed.leftBehind',
    message: "Check the title's folder: {reason}",
  }),
  'queue.removed.detached': defineMessage({
    id: 'queue.removed.detached',
    message: 'The download client was not told: {reason}',
  }),
  'queue.selection.column': defineMessage({
    id: 'queue.selection.column',
    message: 'Selected',
  }),
  'queue.selection.select': defineMessage({
    id: 'queue.selection.select',
    message: 'Select {title}',
  }),
  'queue.selection.selectAll': defineMessage({
    id: 'queue.selection.selectAll',
    message: 'Select every entry on this page',
  }),
  'queue.selection.title': defineMessage({
    id: 'queue.selection.title',
    message: 'Clear the selected entries',
  }),
  'queue.selection.description': defineMessage({
    id: 'queue.selection.description',
    message:
      'Each entry is cleared on its own and reports its own outcome. History is never touched.',
  }),
  'queue.selection.count': defineMessage({
    id: 'queue.selection.count',
    message: '{count, plural, one {# entry selected} other {# entries selected}}',
  }),
  'queue.selection.clear': defineMessage({
    id: 'queue.selection.clear',
    message: 'Clear the selection',
  }),
  'queue.selection.remove': defineMessage({
    id: 'queue.selection.remove',
    message:
      '{count, plural, one {Remove the selected entry} other {Remove the # selected entries}}',
  }),
  'queue.selection.question': defineMessage({
    id: 'queue.selection.question',
    message:
      'Remove {count, plural, one {# entry} other {# entries}} from the queue? The downloaded data is left alone.',
  }),
  'queue.selection.question.withData': defineMessage({
    id: 'queue.selection.question.withData',
    message:
      'Remove {count, plural, one {# entry} other {# entries}} from the queue and delete the downloaded data?',
  }),
  'queue.selection.deleteData': defineMessage({
    id: 'queue.selection.deleteData',
    message: 'Delete the downloaded data as well',
  }),
  'queue.selection.confirm': defineMessage({
    id: 'queue.selection.confirm',
    message: 'Remove them',
  }),
  'queue.selection.subject': defineMessage({
    id: 'queue.selection.subject',
    message: 'the removals',
  }),
  'queue.selection.failed': defineMessage({
    id: 'queue.selection.failed',
    message: 'The removals did not run',
  }),
  'queue.selection.unexplained': defineMessage({
    id: 'queue.selection.unexplained',
    message: 'the host gave no reason',
  }),
  'queue.selection.applied': defineMessage({
    id: 'queue.selection.applied',
    message: '{removed} of {total} entries were removed.',
  }),
  'queue.selection.outcome.failed': defineMessage({
    id: 'queue.selection.outcome.failed',
    message: '{title}: {error}',
  }),
  'queue.selection.outcome.leftBehind': defineMessage({
    id: 'queue.selection.outcome.leftBehind',
    message: "{title}: check the title's folder: {reason}",
  }),
  'queue.selection.outcome.detached': defineMessage({
    id: 'queue.selection.outcome.detached',
    message: '{title}: the download client was not told: {reason}',
  }),
  'page.componentStates.confirmations': defineMessage({
    id: 'page.componentStates.confirmations',
    message: 'Confirmations',
  }),
  'page.settings.title': defineMessage({
    id: 'page.settings.title',
    message: 'Settings',
  }),
  'page.settings.profiles.title': defineMessage({
    id: 'page.settings.profiles.title',
    message: 'Quality profiles',
  }),
  'page.settings.formats.title': defineMessage({
    id: 'page.settings.formats.title',
    message: 'Custom formats',
  }),
  'settings.allSections': defineMessage({ id: 'settings.allSections', message: 'All settings' }),
  'settings.groupNavigation': defineMessage({
    id: 'settings.groupNavigation',
    message: 'Settings groups',
  }),
  'settings.tabTitle': defineMessage({
    id: 'settings.tabTitle',
    message: '{section} · {group}',
  }),
  'settings.sectionNavigation': defineMessage({
    id: 'settings.sectionNavigation',
    message: 'Configuration sections',
  }),
  'page.settings.mediaManagement.title': defineMessage({
    id: 'page.settings.mediaManagement.title',
    message: 'Media management',
  }),
  'settings.section.mediaManagement': defineMessage({
    id: 'settings.section.mediaManagement',
    message: 'Media management',
  }),
  'settings.section.mediaManagement.description': defineMessage({
    id: 'settings.section.mediaManagement.description',
    message: 'Where content is filed, and how new folders and imported files are named.',
  }),
  'settings.group.media': defineMessage({
    id: 'settings.group.media',
    message: 'Media',
  }),
  'settings.group.media.description': defineMessage({
    id: 'settings.group.media.description',
    message: 'Where titles are stored, how files are named and matched, and tags.',
  }),
  'settings.group.acquisition': defineMessage({
    id: 'settings.group.acquisition',
    message: 'Acquisition',
  }),
  'settings.group.acquisition.description': defineMessage({
    id: 'settings.group.acquisition.description',
    message: 'Indexers, automatic search schedules, and download clients.',
  }),
  'settings.group.quality': defineMessage({
    id: 'settings.group.quality',
    message: 'Quality',
  }),
  'settings.group.quality.description': defineMessage({
    id: 'settings.group.quality.description',
    message:
      'Which releases are acceptable, how they are scored, and how large each quality may be.',
  }),
  'settings.group.household': defineMessage({
    id: 'settings.group.household',
    message: 'Household',
  }),
  'settings.group.household.description': defineMessage({
    id: 'settings.group.household.description',
    message: 'Household requests, default limits, add destinations, and who may sign in.',
  }),
  'settings.group.integrations': defineMessage({
    id: 'settings.group.integrations',
    message: 'Integrations',
  }),
  'settings.group.integrations.description': defineMessage({
    id: 'settings.group.integrations.description',
    message: 'Media servers Solarr reads and other apps notified about grabs and imports.',
  }),
  'settings.group.general': defineMessage({
    id: 'settings.group.general',
    message: 'General',
  }),
  'settings.group.general.description': defineMessage({
    id: 'settings.group.general.description',
    message: 'Optional media shelves and the host API key.',
  }),
  'settings.section.requests': defineMessage({
    id: 'settings.section.requests',
    message: 'Requests',
  }),
  'settings.section.requests.description': defineMessage({
    id: 'settings.section.requests.description',
    message: 'Household requests switch, default weekly limits, and default add destinations.',
  }),
  'page.settings.requests.title': defineMessage({
    id: 'page.settings.requests.title',
    message: 'Requests',
  }),
  'settings.section.profiles': defineMessage({
    id: 'settings.section.profiles',
    message: 'Quality profiles',
  }),
  'settings.section.profiles.description': defineMessage({
    id: 'settings.section.profiles.description',
    message: 'Which qualities are acceptable, in what order, and when to stop upgrading.',
  }),
  'settings.section.formats': defineMessage({
    id: 'settings.section.formats',
    message: 'Custom formats',
  }),
  'settings.section.formats.description': defineMessage({
    id: 'settings.section.formats.description',
    message: 'Named tests over releases, scored per profile — and a place to try one.',
  }),
  'searchSweep.title': defineMessage({
    id: 'searchSweep.title',
    message: 'Automatic search',
  }),
  'searchSweep.description': defineMessage({
    id: 'searchSweep.description',
    message:
      'Solarr searches monitored items that are missing or below cutoff on a schedule, waiting longer (1, 3, 7 days, then weekly) after each search that finds nothing.',
  }),
  'searchSweep.pending': defineMessage({
    id: 'searchSweep.pending',
    message: 'automatic search settings',
  }),
  'searchSweep.enabled': defineMessage({
    id: 'searchSweep.enabled',
    message: 'Search automatically',
  }),
  'searchSweep.interval': defineMessage({
    id: 'searchSweep.interval',
    message: 'Every (hours)',
  }),
  'searchSweep.interval.description': defineMessage({
    id: 'searchSweep.interval.description',
    message: 'How often a pass starts, from 1 to 168 hours.',
  }),
  'searchSweep.intervalValue': defineMessage({
    id: 'searchSweep.intervalValue',
    message: 'Every {hours} hours',
  }),
  'searchSweep.budget': defineMessage({
    id: 'searchSweep.budget',
    message: 'Items per pass',
  }),
  'searchSweep.budget.description': defineMessage({
    id: 'searchSweep.budget.description',
    message: 'The most items one pass searches, from 1 to 500.',
  }),
  'searchSweep.save': defineMessage({
    id: 'searchSweep.save',
    message: 'Save',
  }),
  'searchSweep.save.subject': defineMessage({
    id: 'searchSweep.save.subject',
    message: 'automatic search settings',
  }),
  'searchSweep.save.failed': defineMessage({
    id: 'searchSweep.save.failed',
    message: 'Could not save automatic search settings',
  }),
  'searchSweep.saved': defineMessage({
    id: 'searchSweep.saved',
    message: 'Automatic search settings saved.',
  }),
  'searchSweep.status': defineMessage({
    id: 'searchSweep.status',
    message: 'Status',
  }),
  'searchSweep.lastPass': defineMessage({
    id: 'searchSweep.lastPass',
    message: 'Last pass',
  }),
  'searchSweep.never': defineMessage({
    id: 'searchSweep.never',
    message: 'No pass has run yet',
  }),
  'searchSweep.nextPass': defineMessage({
    id: 'searchSweep.nextPass',
    message: 'Next pass',
  }),
  'searchSweep.notRunning': defineMessage({
    id: 'searchSweep.notRunning',
    message:
      'This host does not run scheduled tasks, so no pass starts on its own. Only a host started with solarr serve searches automatically.',
  }),
  'rssSync.title': defineMessage({
    id: 'rssSync.title',
    message: 'RSS sync',
  }),
  'rssSync.description': defineMessage({
    id: 'rssSync.description',
    message:
      "Solarr reads each indexer's newest releases on a schedule and grabs any release that a monitored item, missing or below cutoff, needs.",
  }),
  'rssSync.pending': defineMessage({
    id: 'rssSync.pending',
    message: 'RSS sync settings',
  }),
  'rssSync.enabled': defineMessage({
    id: 'rssSync.enabled',
    message: 'Read indexer feeds',
  }),
  'rssSync.interval': defineMessage({
    id: 'rssSync.interval',
    message: 'Every (minutes)',
  }),
  'rssSync.interval.description': defineMessage({
    id: 'rssSync.interval.description',
    message: 'How often the feeds are read, from 10 to 120 minutes.',
  }),
  'rssSync.intervalValue': defineMessage({
    id: 'rssSync.intervalValue',
    message: 'Every {minutes} minutes',
  }),
  'rssSync.notRunning': defineMessage({
    id: 'rssSync.notRunning',
    message:
      'This host does not run scheduled tasks, so no feed is read on its own. Only a host started with solarr serve reads indexer feeds.',
  }),
  'rssSync.save': defineMessage({
    id: 'rssSync.save',
    message: 'Save RSS sync',
  }),
  'rssSync.save.subject': defineMessage({
    id: 'rssSync.save.subject',
    message: 'RSS sync settings',
  }),
  'rssSync.save.failed': defineMessage({
    id: 'rssSync.save.failed',
    message: 'Could not save RSS sync settings',
  }),
  'rssSync.saved': defineMessage({
    id: 'rssSync.saved',
    message: 'RSS sync settings saved.',
  }),
  'completedDownloads.title': defineMessage({
    id: 'completedDownloads.title',
    message: 'Completed downloads',
  }),
  'completedDownloads.description': defineMessage({
    id: 'completedDownloads.description',
    message:
      'Solarr can remove an imported download from its client, with its data, once the client is done with it: a torrent qBittorrent stopped at its share limit, or a finished Usenet job. The library keeps its own file. A client needs a category set, so Solarr only touches its own downloads.',
  }),
  'completedDownloads.pending': defineMessage({
    id: 'completedDownloads.pending',
    message: 'Completed download settings',
  }),
  'completedDownloads.remove': defineMessage({
    id: 'completedDownloads.remove',
    message: 'Remove imported downloads once the client is done seeding',
  }),
  'completedDownloads.save': defineMessage({
    id: 'completedDownloads.save',
    message: 'Save completed download settings',
  }),
  'completedDownloads.save.subject': defineMessage({
    id: 'completedDownloads.save.subject',
    message: 'Completed download settings',
  }),
  'completedDownloads.save.failed': defineMessage({
    id: 'completedDownloads.save.failed',
    message: 'Could not save completed download settings',
  }),
  'completedDownloads.saved': defineMessage({
    id: 'completedDownloads.saved',
    message: 'Completed download settings saved.',
  }),
  'stalledDownloads.title': defineMessage({
    id: 'stalledDownloads.title',
    message: 'Stalled downloads',
  }),
  'stalledDownloads.description': defineMessage({
    id: 'stalledDownloads.description',
    message:
      'A download with no connections, or whose metadata never arrives, is marked Stalled in Downloads. Solarr can also fail it after a while: the release is blocklisted, the download and its partial data removed, and a search started for the same items. When every download on one client is stalled, Solarr suspects the connection and fails none of them.',
  }),
  'stalledDownloads.pending': defineMessage({
    id: 'stalledDownloads.pending',
    message: 'Stalled download settings',
  }),
  'stalledDownloads.enabled': defineMessage({
    id: 'stalledDownloads.enabled',
    message: 'Fail and replace stalled downloads',
  }),
  'stalledDownloads.timeout': defineMessage({
    id: 'stalledDownloads.timeout',
    message: 'After (minutes) without progress',
  }),
  'stalledDownloads.timeout.description': defineMessage({
    id: 'stalledDownloads.timeout.description',
    message:
      'From 15 to 1440 minutes, counted from the first check after this is turned on. Any downloaded data restarts the wait, and so does restarting Solarr.',
  }),
  'stalledDownloads.timeoutValue': defineMessage({
    id: 'stalledDownloads.timeoutValue',
    message: '{minutes} minutes',
  }),
  'stalledDownloads.save': defineMessage({
    id: 'stalledDownloads.save',
    message: 'Save stalled download settings',
  }),
  'stalledDownloads.save.subject': defineMessage({
    id: 'stalledDownloads.save.subject',
    message: 'Stalled download settings',
  }),
  'stalledDownloads.save.failed': defineMessage({
    id: 'stalledDownloads.save.failed',
    message: 'Could not save stalled download settings',
  }),
  'stalledDownloads.saved': defineMessage({
    id: 'stalledDownloads.saved',
    message: 'Stalled download settings saved.',
  }),
  'extraFiles.title': defineMessage({
    id: 'extraFiles.title',
    message: 'Importing',
  }),
  'extraFiles.description': defineMessage({
    id: 'extraFiles.description',
    message:
      'When a download or a reviewed import brings subtitle files, Solarr can place them beside the video, named after it with their language and tags (such as .en.forced.srt). Subtitle files already beside a video, including ones Bazarr wrote, are renamed with it when it is organized and deleted with it when it is deleted or replaced.',
  }),
  'extraFiles.pending': defineMessage({
    id: 'extraFiles.pending',
    message: 'Import settings',
  }),
  'extraFiles.import': defineMessage({
    id: 'extraFiles.import',
    message: 'Import subtitle files',
  }),
  'extraFiles.extensions': defineMessage({
    id: 'extraFiles.extensions',
    message: 'Subtitle extensions',
  }),
  'extraFiles.extensions.description': defineMessage({
    id: 'extraFiles.extensions.description',
    message: 'Comma separated, such as srt, ass. Only subtitle extensions can be imported.',
  }),
  'extraFiles.save': defineMessage({
    id: 'extraFiles.save',
    message: 'Save import settings',
  }),
  'extraFiles.save.subject': defineMessage({
    id: 'extraFiles.save.subject',
    message: 'Import settings',
  }),
  'extraFiles.save.failed': defineMessage({
    id: 'extraFiles.save.failed',
    message: 'Could not save import settings',
  }),
  'extraFiles.saved': defineMessage({
    id: 'extraFiles.saved',
    message: 'Import settings saved.',
  }),
  'seasonPacks.title': defineMessage({
    id: 'seasonPacks.title',
    message: 'Season packs',
  }),
  'seasonPacks.description': defineMessage({
    id: 'seasonPacks.description',
    message:
      'How much of a season pack must be new or better before Solarr grabs it on its own. An episode without a file counts as new. Files that are already better than the pack are kept.',
  }),
  'seasonPacks.pending': defineMessage({
    id: 'seasonPacks.pending',
    message: 'Season pack settings',
  }),
  'seasonPacks.upgrade': defineMessage({
    id: 'seasonPacks.upgrade',
    message: 'Grab a season pack when it improves',
  }),
  'seasonPacks.upgrade.all': defineMessage({
    id: 'seasonPacks.upgrade.all',
    message: 'Every episode',
  }),
  'seasonPacks.upgrade.threshold': defineMessage({
    id: 'seasonPacks.upgrade.threshold',
    message: 'A share',
  }),
  'seasonPacks.upgrade.any': defineMessage({
    id: 'seasonPacks.upgrade.any',
    message: 'Any episode',
  }),
  'seasonPacks.upgrade.all.description': defineMessage({
    id: 'seasonPacks.upgrade.all.description',
    message:
      'A pack is refused if even one of its episodes is already good enough. Best for avoiding wasted downloads.',
  }),
  'seasonPacks.upgrade.threshold.description': defineMessage({
    id: 'seasonPacks.upgrade.threshold.description',
    message: 'The pack is grabbed once the share below is new or better.',
  }),
  'seasonPacks.upgrade.any.description': defineMessage({
    id: 'seasonPacks.upgrade.any.description',
    message: 'One missing episode is enough, so a whole season may be downloaded for it.',
  }),
  'seasonPacks.threshold': defineMessage({
    id: 'seasonPacks.threshold',
    message: 'Share of episodes (%)',
  }),
  'seasonPacks.threshold.description': defineMessage({
    id: 'seasonPacks.threshold.description',
    message:
      'In a 10-episode season, at least {needed} must be missing or improved. Up to {spare} may be downloaded for nothing. 70 is a good start.',
  }),
  'seasonPacks.threshold.value': defineMessage({
    id: 'seasonPacks.threshold.value',
    message: '{percent}%',
  }),
  'seasonPacks.save': defineMessage({
    id: 'seasonPacks.save',
    message: 'Save season pack settings',
  }),
  'seasonPacks.save.subject': defineMessage({
    id: 'seasonPacks.save.subject',
    message: 'Season pack settings',
  }),
  'seasonPacks.save.failed': defineMessage({
    id: 'seasonPacks.save.failed',
    message: 'Could not save season pack settings',
  }),
  'seasonPacks.saved': defineMessage({
    id: 'seasonPacks.saved',
    message: 'Season pack settings saved.',
  }),
  'unmonitorDeleted.title': defineMessage({
    id: 'unmonitorDeleted.title',
    message: 'Deleted files',
  }),
  'unmonitorDeleted.description': defineMessage({
    id: 'unmonitorDeleted.description',
    message:
      'When a refresh finds that a file was deleted outside Solarr, Solarr removes its record and lists the item as missing. Turned on, it is also unmonitored, so it is not downloaded again. Nothing is checked while a root folder is missing or empty, in case its drive is not mounted.',
  }),
  'unmonitorDeleted.pending': defineMessage({
    id: 'unmonitorDeleted.pending',
    message: 'Deleted file settings',
  }),
  'unmonitorDeleted.enabled': defineMessage({
    id: 'unmonitorDeleted.enabled',
    message: 'Unmonitor deleted items',
  }),
  'unmonitorDeleted.save': defineMessage({
    id: 'unmonitorDeleted.save',
    message: 'Save deleted files',
  }),
  'unmonitorDeleted.save.subject': defineMessage({
    id: 'unmonitorDeleted.save.subject',
    message: 'Deleted file settings',
  }),
  'unmonitorDeleted.save.failed': defineMessage({
    id: 'unmonitorDeleted.save.failed',
    message: 'Could not save deleted file settings',
  }),
  'unmonitorDeleted.saved': defineMessage({
    id: 'unmonitorDeleted.saved',
    message: 'Deleted files saved.',
  }),
  'sceneNumbering.title': defineMessage({
    id: 'sceneNumbering.title',
    message: 'Scene numbering (TheXEM)',
  }),
  'sceneNumbering.description': defineMessage({
    id: 'sceneNumbering.description',
    message:
      'Fetch scene episode numbering from TheXEM when TVDB-numbered series are added or refreshed, so anime and split seasons match release names automatically. Manually entered episode numbers are kept.',
  }),
  'sceneNumbering.pending': defineMessage({
    id: 'sceneNumbering.pending',
    message: 'Scene numbering settings',
  }),
  'sceneNumbering.enabled': defineMessage({
    id: 'sceneNumbering.enabled',
    message: 'Fetch scene numbering from TheXEM',
  }),
  'sceneNumbering.save': defineMessage({
    id: 'sceneNumbering.save',
    message: 'Save scene numbering',
  }),
  'sceneNumbering.save.subject': defineMessage({
    id: 'sceneNumbering.save.subject',
    message: 'Scene numbering settings',
  }),
  'sceneNumbering.save.failed': defineMessage({
    id: 'sceneNumbering.save.failed',
    message: 'Could not save scene numbering settings',
  }),
  'sceneNumbering.saved': defineMessage({
    id: 'sceneNumbering.saved',
    message: 'Scene numbering saved.',
  }),
  'mediaAnalysis.title': defineMessage({
    id: 'mediaAnalysis.title',
    message: 'File analysis',
  }),
  'mediaAnalysis.description': defineMessage({
    id: 'mediaAnalysis.description',
    message:
      'Solarr reads each imported file with ffprobe to learn its resolution, codecs, HDR format and audio and subtitle languages. Title pages show what it found, and Bazarr reads the audio languages to choose subtitles. Existing files are read by an hourly task.',
  }),
  'mediaAnalysis.pending': defineMessage({
    id: 'mediaAnalysis.pending',
    message: 'File analysis settings',
  }),
  'mediaAnalysis.enabled': defineMessage({
    id: 'mediaAnalysis.enabled',
    message: 'Analyse video files',
  }),
  'mediaAnalysis.ffprobe': defineMessage({
    id: 'mediaAnalysis.ffprobe',
    message: 'ffprobe',
  }),
  'mediaAnalysis.ffprobe.found': defineMessage({
    id: 'mediaAnalysis.ffprobe.found',
    message: 'Files are read with {path}.',
  }),
  'mediaAnalysis.ffprobe.missing': defineMessage({
    id: 'mediaAnalysis.ffprobe.missing',
    message:
      'ffprobe was not found on this host, so no file is read. Install ffmpeg, or set SOLARR_FFPROBE to its path.',
  }),
  'mediaAnalysis.save': defineMessage({
    id: 'mediaAnalysis.save',
    message: 'Save file analysis',
  }),
  'mediaAnalysis.save.subject': defineMessage({
    id: 'mediaAnalysis.save.subject',
    message: 'File analysis settings',
  }),
  'mediaAnalysis.save.failed': defineMessage({
    id: 'mediaAnalysis.save.failed',
    message: 'Could not save file analysis',
  }),
  'mediaAnalysis.saved': defineMessage({
    id: 'mediaAnalysis.saved',
    message: 'File analysis saved.',
  }),
  'target.media.audio': defineMessage({
    id: 'target.media.audio',
    message: 'Audio: {languages}',
  }),
  'target.media.subtitles': defineMessage({
    id: 'target.media.subtitles',
    message: 'Subtitles: {languages}',
  }),
  'target.media.unreadable': defineMessage({
    id: 'target.media.unreadable',
    message: 'ffprobe could not read this file',
  }),
  'system.guidance.hostFfprobe': defineMessage({
    id: 'system.guidance.hostFfprobe',
    message:
      'Install ffmpeg on this host, or set SOLARR_FFPROBE to the path of ffprobe, then run the checks again. Turn file analysis off on Media management if it is not wanted.',
  }),
  'settings.on': defineMessage({
    id: 'settings.on',
    message: 'On',
  }),
  'settings.off': defineMessage({
    id: 'settings.off',
    message: 'Off',
  }),
  'settings.error.range': defineMessage({
    id: 'settings.error.range',
    message: 'Enter a whole number from {min} to {max}.',
  }),
  'rootFolders.title': defineMessage({
    id: 'rootFolders.title',
    message: 'Root folders',
  }),
  'rootFolders.description': defineMessage({
    id: 'rootFolders.description',
    message:
      'Where content is filed. Removing one forgets the location; it never touches the files.',
  }),
  'rootFolders.pending': defineMessage({
    id: 'rootFolders.pending',
    message: 'the root folders',
  }),
  'rootFolders.empty': defineMessage({
    id: 'rootFolders.empty',
    message: 'No root folder yet',
  }),
  'rootFolders.empty.description': defineMessage({
    id: 'rootFolders.empty.description',
    message: 'Nothing can be added to the library until content has somewhere to live.',
  }),
  'rootFolders.caption': defineMessage({
    id: 'rootFolders.caption',
    message: 'Configured root folders',
  }),
  'rootFolders.column.folder': defineMessage({
    id: 'rootFolders.column.folder',
    message: 'Folder',
  }),
  'rootFolders.column.actions': defineMessage({
    id: 'rootFolders.column.actions',
    message: 'Actions',
  }),
  'rootFolders.add': defineMessage({
    id: 'rootFolders.add',
    message: 'Add a root folder',
  }),
  'rootFolders.add.submit': defineMessage({
    id: 'rootFolders.add.submit',
    message: 'Add',
  }),
  'rootFolders.path': defineMessage({
    id: 'rootFolders.path',
    message: 'Path',
  }),
  'rootFolders.path.hint': defineMessage({
    id: 'rootFolders.path.hint',
    message: 'An absolute path this host can write to.',
  }),
  'rootFolders.label': defineMessage({
    id: 'rootFolders.label',
    message: '{name} — {path}',
  }),
  'rootFolders.name': defineMessage({
    id: 'rootFolders.name',
    message: 'Name',
  }),
  'rootFolders.name.hint': defineMessage({
    id: 'rootFolders.name.hint',
    message: 'Optional. A label shown beside the path.',
  }),
  'rootFolders.rename': defineMessage({
    id: 'rootFolders.rename',
    message: 'Rename',
  }),
  'rootFolders.rename.label': defineMessage({
    id: 'rootFolders.rename.label',
    message: 'Rename {folder}',
  }),
  'rootFolders.rename.description': defineMessage({
    id: 'rootFolders.rename.description',
    message: 'The path is the folder and stays as it is; the name is only a label.',
  }),
  'rootFolders.rename.save': defineMessage({
    id: 'rootFolders.rename.save',
    message: 'Save name',
  }),
  'rootFolders.rename.subject': defineMessage({
    id: 'rootFolders.rename.subject',
    message: 'the name',
  }),
  'rootFolders.rename.failed': defineMessage({
    id: 'rootFolders.rename.failed',
    message: 'The name was not saved',
  }),
  'rootFolders.adding': defineMessage({
    id: 'rootFolders.adding',
    message: 'the root folder',
  }),
  'rootFolders.add.failed': defineMessage({
    id: 'rootFolders.add.failed',
    message: 'The root folder was not added',
  }),
  'rootFolders.add.exists': defineMessage({
    id: 'rootFolders.add.exists',
    message: 'That folder is already a root folder.',
  }),
  'rootFolders.added': defineMessage({
    id: 'rootFolders.added',
    message: '{path} is now a root folder.',
  }),
  'rootFolders.remove': defineMessage({
    id: 'rootFolders.remove',
    message: 'Forget',
  }),
  'rootFolders.remove.question': defineMessage({
    id: 'rootFolders.remove.question',
    message: 'Forget {folder}? The files stay where they are.',
  }),
  'rootFolders.remove.confirm': defineMessage({
    id: 'rootFolders.remove.confirm',
    message: 'Forget it',
  }),
  'rootFolders.remove.subject': defineMessage({
    id: 'rootFolders.remove.subject',
    message: 'the removal',
  }),
  'rootFolders.remove.failed': defineMessage({
    id: 'rootFolders.remove.failed',
    message: 'The root folder was not removed',
  }),
  'rootFolders.removed': defineMessage({
    id: 'rootFolders.removed',
    message: '{path} is no longer a root folder.',
  }),
  'profiles.add': defineMessage({
    id: 'profiles.add',
    message: 'Add a profile',
  }),
  'profiles.cancel': defineMessage({
    id: 'profiles.cancel',
    message: 'Cancel',
  }),
  'profiles.caption': defineMessage({
    id: 'profiles.caption',
    message: 'Configured quality profiles',
  }),
  'profiles.card.cutoff': defineMessage({
    id: 'profiles.card.cutoff',
    message: '(upgrades stop here)',
  }),
  'profiles.card.minScore': defineMessage({
    id: 'profiles.card.minScore',
    message: 'Minimum score {score}',
  }),
  'profiles.card.qualities': defineMessage({
    id: 'profiles.card.qualities',
    message: 'Qualities {name} accepts, best first',
  }),
  'profiles.card.upgradesUntil': defineMessage({
    id: 'profiles.card.upgradesUntil',
    message: 'Upgrades until {name}',
  }),
  'profiles.clone': defineMessage({
    id: 'profiles.clone',
    message: 'Clone',
  }),
  'profiles.clone.name': defineMessage({
    id: 'profiles.clone.name',
    message: '{name} copy',
  }),
  'profiles.cutoff': defineMessage({
    id: 'profiles.cutoff',
    message: 'Upgrade until',
  }),
  'profiles.cutoff.any': defineMessage({
    id: 'profiles.cutoff.any',
    message: 'Nothing — keep upgrading',
  }),
  'profiles.cutoff.choose': defineMessage({
    id: 'profiles.cutoff.choose',
    message: 'Choose where upgrading stops',
  }),
  'profiles.cutoff.dropped': defineMessage({
    id: 'profiles.cutoff.dropped',
    message:
      'The quality upgrading stopped at is no longer accepted, so where it stops must be chosen again.',
  }),
  'profiles.cutoff.hint': defineMessage({
    id: 'profiles.cutoff.hint',
    message: 'Once a file reaches this quality, the host stops looking for anything better.',
  }),
  'profiles.cutoff.inactive': defineMessage({
    id: 'profiles.cutoff.inactive',
    message: 'Upgrades are off, so nothing is cut off. Allow upgrades to choose where they stop.',
  }),
  'profiles.cutoff.none': defineMessage({
    id: 'profiles.cutoff.none',
    message: 'Upgrades to the best it can',
  }),
  'profiles.cutoff.required': defineMessage({
    id: 'profiles.cutoff.required',
    message:
      'Choose where upgrading stops before saving. Leaving it as it is would commit this profile to whatever quality happens to be selected.',
  }),
  'profiles.cutoffFormatScore': defineMessage({
    id: 'profiles.cutoffFormatScore',
    message: 'Upgrade until score',
  }),
  'profiles.cutoffFormatScore.hint': defineMessage({
    id: 'profiles.cutoffFormatScore.hint',
    message: 'Upgrading for custom formats stops once a file reaches this score.',
  }),
  'profiles.definitions.caption': defineMessage({
    id: 'profiles.definitions.caption',
    message: 'Quality definitions',
  }),
  'profiles.definitions.column.modifier': defineMessage({
    id: 'profiles.definitions.column.modifier',
    message: 'Modifier',
  }),
  'profiles.definitions.column.name': defineMessage({
    id: 'profiles.definitions.column.name',
    message: 'Quality',
  }),
  'profiles.definitions.column.resolutions': defineMessage({
    id: 'profiles.definitions.column.resolutions',
    message: 'Resolutions',
  }),
  'profiles.definitions.column.source': defineMessage({
    id: 'profiles.definitions.column.source',
    message: 'Source',
  }),
  'profiles.definitions.description': defineMessage({
    id: 'profiles.definitions.description',
    message: 'The fixed vocabulary profiles are built from. It is not editable.',
  }),
  'profiles.definitions.pending': defineMessage({
    id: 'profiles.definitions.pending',
    message: 'the quality definitions',
  }),
  'profiles.definitions.resolution': defineMessage({
    id: 'profiles.definitions.resolution',
    message: '{value}p',
  }),
  'profiles.definitions.title': defineMessage({
    id: 'profiles.definitions.title',
    message: 'Qualities this host knows',
  }),
  'profiles.description': defineMessage({
    id: 'profiles.description',
    message: 'What a release has to be to be worth grabbing, and what is worth upgrading to.',
  }),
  'profiles.edit': defineMessage({
    id: 'profiles.edit',
    message: 'Edit',
  }),
  'profiles.edit.label': defineMessage({
    id: 'profiles.edit.label',
    message: 'Edit {name}',
  }),
  'profiles.editor.clone': defineMessage({
    id: 'profiles.editor.clone',
    message: 'Copying the terms of {name}.',
  }),
  'profiles.editor.existing': defineMessage({
    id: 'profiles.editor.existing',
    message: 'Editing {name}',
  }),
  'profiles.editor.new': defineMessage({
    id: 'profiles.editor.new',
    message: 'New profile',
  }),
  'profiles.empty': defineMessage({
    id: 'profiles.empty',
    message: 'No quality profile yet',
  }),
  'profiles.empty.description': defineMessage({
    id: 'profiles.empty.description',
    message: 'A title needs one before it can be added. Start from one of these, or add your own.',
  }),
  'profiles.start': defineMessage({
    id: 'profiles.start',
    message: 'Start from',
  }),
  'profiles.start.any': defineMessage({
    id: 'profiles.start.any',
    message: 'Any',
  }),
  'profiles.start.hd': defineMessage({
    id: 'profiles.start.hd',
    message: 'HD-720p/1080p',
  }),
  'profiles.start.hd1080': defineMessage({
    id: 'profiles.start.hd1080',
    message: 'HD-1080p',
  }),
  'profiles.start.hint': defineMessage({
    id: 'profiles.start.hint',
    message: 'Fills in the form below, replacing what it holds. Upgrades start off.',
  }),
  'profiles.start.uhd': defineMessage({
    id: 'profiles.start.uhd',
    message: 'Ultra-HD',
  }),
  'profiles.formatScores': defineMessage({
    id: 'profiles.formatScores',
    message: 'Custom formats',
  }),
  'profiles.formatScores.hint': defineMessage({
    id: 'profiles.formatScores.hint',
    message:
      'What matching each custom format is worth. Positive scores prefer a release, negative scores avoid it, 0 ignores the format.',
  }),
  'profiles.formatScores.none': defineMessage({
    id: 'profiles.formatScores.none',
    message: 'No custom format applies here. Add one under Custom formats to score releases.',
  }),
  'profiles.minFormatScore': defineMessage({
    id: 'profiles.minFormatScore',
    message: 'Minimum score',
  }),
  'profiles.minFormatScore.hint': defineMessage({
    id: 'profiles.minFormatScore.hint',
    message: 'A release scoring less is never grabbed.',
  }),
  'profiles.minUpgradeFormatScore': defineMessage({
    id: 'profiles.minUpgradeFormatScore',
    message: 'Minimum improvement',
  }),
  'profiles.minUpgradeFormatScore.hint': defineMessage({
    id: 'profiles.minUpgradeFormatScore.hint',
    message: 'An upgrade must raise the score by at least this much.',
  }),
  'profiles.name': defineMessage({
    id: 'profiles.name',
    message: 'Name',
  }),
  'profiles.name.required': defineMessage({
    id: 'profiles.name.required',
    message: 'Give the profile a name.',
  }),
  'profiles.name.taken': defineMessage({
    id: 'profiles.name.taken',
    message: 'Another profile is already called {name}.',
  }),
  'profiles.pending': defineMessage({
    id: 'profiles.pending',
    message: 'the quality profiles',
  }),
  'profiles.qualities': defineMessage({
    id: 'profiles.qualities',
    message: 'Qualities',
  }),
  'profiles.qualities.allowed': defineMessage({
    id: 'profiles.qualities.allowed',
    message: '{name} is now accepted.',
  }),
  'profiles.qualities.cutoffMark': defineMessage({
    id: 'profiles.qualities.cutoffMark',
    message: 'Upgrade target',
  }),
  'profiles.qualities.down': defineMessage({
    id: 'profiles.qualities.down',
    message: 'Move down',
  }),
  'profiles.qualities.drop': defineMessage({
    id: 'profiles.qualities.drop',
    message: 'Stop accepting',
  }),
  'profiles.qualities.dropped': defineMessage({
    id: 'profiles.qualities.dropped',
    message: '{name} is no longer accepted.',
  }),
  'profiles.qualities.empty': defineMessage({
    id: 'profiles.qualities.empty',
    message:
      'Nothing is accepted yet, so this profile would never grab anything. Tick qualities below.',
  }),
  'profiles.qualities.hint': defineMessage({
    id: 'profiles.qualities.hint',
    message:
      'Ticked qualities are accepted. Higher in the list is preferred: drag an entry, or use its menu to move it or to rank it equally with a neighbour.',
  }),
  'profiles.qualities.member.more': defineMessage({
    id: 'profiles.qualities.member.more',
    message: 'Options for {name} in this group',
  }),
  'profiles.qualities.merge': defineMessage({
    id: 'profiles.qualities.merge',
    message: 'Rank equally with {other}',
  }),
  'profiles.qualities.merged': defineMessage({
    id: 'profiles.qualities.merged',
    message: '{name} now ranks equally with {other}.',
  }),
  'profiles.qualities.more': defineMessage({
    id: 'profiles.qualities.more',
    message: 'Options for {name}',
  }),
  'profiles.qualities.moved': defineMessage({
    id: 'profiles.qualities.moved',
    message: '{name} moved to position {position} of {total}.',
  }),
  'profiles.qualities.none': defineMessage({
    id: 'profiles.qualities.none',
    message: 'Accepts nothing yet',
  }),
  'profiles.qualities.other': defineMessage({
    id: 'profiles.qualities.other',
    message: 'Other qualities',
  }),
  'profiles.qualities.other.hint': defineMessage({
    id: 'profiles.qualities.other.hint',
    message: '{count, plural, one {# not accepted} other {# not accepted}}',
  }),
  'profiles.qualities.split': defineMessage({
    id: 'profiles.qualities.split',
    message: 'Rank on its own',
  }),
  'profiles.qualities.split.done': defineMessage({
    id: 'profiles.qualities.split.done',
    message: '{name} now ranks on its own.',
  }),
  'profiles.qualities.ungroup': defineMessage({
    id: 'profiles.qualities.ungroup',
    message: 'Ungroup',
  }),
  'profiles.qualities.ungrouped': defineMessage({
    id: 'profiles.qualities.ungrouped',
    message: '{name} now rank separately.',
  }),
  'profiles.qualities.up': defineMessage({
    id: 'profiles.qualities.up',
    message: 'Move up',
  }),
  'profiles.remove': defineMessage({
    id: 'profiles.remove',
    message: 'Remove',
  }),
  'profiles.remove.confirm': defineMessage({
    id: 'profiles.remove.confirm',
    message: 'Remove it',
  }),
  'profiles.remove.failed': defineMessage({
    id: 'profiles.remove.failed',
    message: 'The profile was not removed',
  }),
  'profiles.remove.question': defineMessage({
    id: 'profiles.remove.question',
    message: 'Remove {name}? A profile assigned to a title cannot be removed.',
  }),
  'profiles.remove.subject': defineMessage({
    id: 'profiles.remove.subject',
    message: 'the removal',
  }),
  'profiles.removed': defineMessage({
    id: 'profiles.removed',
    message: '{name} was removed.',
  }),
  'profiles.save': defineMessage({
    id: 'profiles.save',
    message: 'Save profile',
  }),
  'profiles.save.failed': defineMessage({
    id: 'profiles.save.failed',
    message: 'The profile was not saved',
  }),
  'profiles.saving': defineMessage({
    id: 'profiles.saving',
    message: 'the profile',
  }),
  'profiles.scores.count': defineMessage({
    id: 'profiles.scores.count',
    message: '{count, plural, one {# custom format scored} other {# custom formats scored}}',
  }),
  'profiles.scores.none': defineMessage({
    id: 'profiles.scores.none',
    message: 'No custom format scored',
  }),
  'profiles.title': defineMessage({
    id: 'profiles.title',
    message: 'Quality profiles',
  }),
  'profiles.upgradeAllowed': defineMessage({
    id: 'profiles.upgradeAllowed',
    message: 'Allow upgrades',
  }),
  'profiles.upgrades': defineMessage({
    id: 'profiles.upgrades',
    message: 'Upgrades',
  }),
  'profiles.upgrades.hint': defineMessage({
    id: 'profiles.upgrades.hint',
    message:
      'Whether a file already in the library is replaced when a better release appears, and when that stops.',
  }),
  'profiles.upgrades.off': defineMessage({
    id: 'profiles.upgrades.off',
    message: 'Upgrades off',
  }),
  'library.selection.title': defineMessage({
    id: 'library.selection.title',
    message: 'Edit the selected titles',
  }),
  'library.selection.count': defineMessage({
    id: 'library.selection.count',
    message: '{count, plural, one {# title selected} other {# titles selected}}',
  }),
  'library.selection.select': defineMessage({
    id: 'library.selection.select',
    message: 'Select {title}',
  }),
  'library.selection.boxHint': defineMessage({
    id: 'library.selection.boxHint',
    message: 'Space selects the title; Enter opens it.',
  }),
  'library.selection.clickHint': defineMessage({
    id: 'library.selection.clickHint',
    message:
      'Click titles to add or remove them; Shift-click selects a range. The name, or Enter on a title’s box, opens the title.',
  }),
  'library.selection.selectAll': defineMessage({
    id: 'library.selection.selectAll',
    message: 'Select every title shown',
  }),
  'library.selection.clear': defineMessage({
    id: 'library.selection.clear',
    message: 'Clear the selection',
  }),
  'library.selection.column': defineMessage({
    id: 'library.selection.column',
    message: 'Selected',
  }),
  'library.selection.monitoring': defineMessage({
    id: 'library.selection.monitoring',
    message: 'Monitoring',
  }),
  'library.selection.monitoring.unchanged': defineMessage({
    id: 'library.selection.monitoring.unchanged',
    message: 'Leave monitoring alone',
  }),
  'library.selection.monitoring.on': defineMessage({
    id: 'library.selection.monitoring.on',
    message: 'Monitor them',
  }),
  'library.selection.monitoring.off': defineMessage({
    id: 'library.selection.monitoring.off',
    message: 'Stop monitoring them',
  }),
  'library.selection.profile': defineMessage({
    id: 'library.selection.profile',
    message: 'Quality profile',
  }),
  'library.selection.profile.unchanged': defineMessage({
    id: 'library.selection.profile.unchanged',
    message: 'Leave the profile alone',
  }),
  'library.selection.profile.default': defineMessage({
    id: 'library.selection.profile.default',
    message: 'Use the default profile',
  }),
  'library.selection.numbering': defineMessage({
    id: 'library.selection.numbering',
    message: 'Numbering',
  }),
  'library.selection.numbering.unchanged': defineMessage({
    id: 'library.selection.numbering.unchanged',
    message: 'Leave the numbering alone',
  }),
  'library.selection.numbering.hint': defineMessage({
    id: 'library.selection.numbering.hint',
    message: 'New files are named by it. Files you have keep their names until you organize them.',
  }),
  'library.selection.numbering.mixed': defineMessage({
    id: 'library.selection.numbering.mixed',
    message: 'Select only series to change the numbering.',
  }),
  'library.selection.preview': defineMessage({
    id: 'library.selection.preview',
    message: 'Review the change',
  }),
  'library.selection.preview.title': defineMessage({
    id: 'library.selection.preview.title',
    message: 'These titles will change',
  }),
  'library.selection.preview.nothing': defineMessage({
    id: 'library.selection.preview.nothing',
    message: 'Choose a change to apply first.',
  }),
  'library.selection.apply': defineMessage({
    id: 'library.selection.apply',
    message: 'Apply to {count} titles',
  }),
  'library.selection.cancel': defineMessage({
    id: 'library.selection.cancel',
    message: 'Back',
  }),
  'library.selection.applying': defineMessage({
    id: 'library.selection.applying',
    message: 'the bulk edit',
  }),
  'library.selection.failed': defineMessage({
    id: 'library.selection.failed',
    message: 'The bulk edit did not run',
  }),
  'library.selection.applied': defineMessage({
    id: 'library.selection.applied',
    message: '{applied} of {total} titles were edited.',
  }),
  'library.selection.outcome.failed': defineMessage({
    id: 'library.selection.outcome.failed',
    message: '{title}: {error}',
  }),
  'library.selection.remove': defineMessage({
    id: 'library.selection.remove',
    message: 'Remove selected',
  }),
  'library.selection.remove.question': defineMessage({
    id: 'library.selection.remove.question',
    message:
      '{count, plural, one {Remove this title from the library?} other {Remove these # titles from the library?}}',
  }),
  'library.selection.remove.confirm': defineMessage({
    id: 'library.selection.remove.confirm',
    message: '{count, plural, one {Remove the title} other {Remove # titles}}',
  }),
  'library.selection.remove.consequence': defineMessage({
    id: 'library.selection.remove.consequence',
    message:
      'Solarr will forget the named titles. Their managed files stay on disk unless you choose otherwise.',
  }),
  'library.selection.remove.deleteFiles': defineMessage({
    id: 'library.selection.remove.deleteFiles',
    message: 'Also delete files from disk',
  }),
  'library.selection.remove.warning': defineMessage({
    id: 'library.selection.remove.warning',
    message:
      'Managed library files will be permanently deleted. Download-client data and torrents are not changed.',
  }),
  'library.selection.remove.subject': defineMessage({
    id: 'library.selection.remove.subject',
    message: 'the title removal',
  }),
  'library.selection.remove.failed': defineMessage({
    id: 'library.selection.remove.failed',
    message: 'The selected titles were not removed',
  }),
  'library.selection.remove.outcome': defineMessage({
    id: 'library.selection.remove.outcome',
    message: '{removed} of {total} titles were removed.',
  }),
  'removals.running': defineMessage({
    id: 'removals.running',
    message: 'Removing {current} of {total} titles',
  }),
  'removals.running.one': defineMessage({
    id: 'removals.running.one',
    message: 'Removing {title}',
  }),
  'removals.waiting': defineMessage({
    id: 'removals.waiting',
    message: '{count, plural, one {Waiting to remove # title} other {Waiting to remove # titles}}',
  }),
  'removals.waiting.one': defineMessage({
    id: 'removals.waiting.one',
    message: 'Waiting to remove {title}',
  }),
  'removals.files': defineMessage({
    id: 'removals.files',
    message: '{done} of {total} files deleted',
  }),
  'removals.files.of': defineMessage({
    id: 'removals.files.of',
    message: '{title}: {done} of {total} files deleted',
  }),
  'removals.removed.one': defineMessage({
    id: 'removals.removed.one',
    message: '{title} was removed.',
  }),
  'removals.failed.one': defineMessage({
    id: 'removals.failed.one',
    message: '{title} was not removed.',
  }),
  'removals.stopped': defineMessage({
    id: 'removals.stopped',
    message:
      'The removal stopped because Solarr restarted. Titles still in your library were not removed.',
  }),
  'removals.removing': defineMessage({
    id: 'removals.removing',
    message: 'Removing…',
  }),
  'formats.cancel': defineMessage({ id: 'formats.cancel', message: 'Cancel' }),
  'formats.clone': defineMessage({ id: 'formats.clone', message: 'Clone' }),
  'formats.clone.name': defineMessage({ id: 'formats.clone.name', message: '{name} copy' }),
  'formats.column.flags': defineMessage({ id: 'formats.column.flags', message: 'Flags' }),
  'formats.column.format': defineMessage({ id: 'formats.column.format', message: 'Format' }),
  'formats.column.kind': defineMessage({ id: 'formats.column.kind', message: 'Kind' }),
  'formats.column.label': defineMessage({ id: 'formats.column.label', message: 'Label' }),
  'formats.column.parameters': defineMessage({
    id: 'formats.column.parameters',
    message: 'Parameters',
  }),
  'formats.column.score': defineMessage({ id: 'formats.column.score', message: 'Score' }),
  'formats.column.specifications': defineMessage({
    id: 'formats.column.specifications',
    message: 'Specifications',
  }),
  'formats.column.verdict': defineMessage({ id: 'formats.column.verdict', message: 'Verdict' }),
  'formats.count': defineMessage({
    id: 'formats.count',
    message: '{count, plural, one {# custom format} other {# custom formats}}',
  }),
  'formats.create': defineMessage({ id: 'formats.create', message: 'Add a custom format' }),
  'formats.description': defineMessage({
    id: 'formats.description',
    message:
      'Named tests over a release. A profile scores the formats it names, and every stored format is tried against every release of the kinds it applies to.',
  }),
  'formats.disabled': defineMessage({ id: 'formats.disabled', message: 'Disabled' }),
  'formats.edit': defineMessage({ id: 'formats.edit', message: 'Edit' }),
  'formats.edit.label': defineMessage({ id: 'formats.edit.label', message: 'Edit {name}' }),
  'formats.editor.clone': defineMessage({
    id: 'formats.editor.clone',
    message: 'Clone of {name}',
  }),
  'formats.editor.description': defineMessage({
    id: 'formats.editor.description',
    message:
      'A format matches when every kind of test it carries is satisfied. Several tests of one kind are alternatives.',
  }),
  'formats.editor.existing': defineMessage({
    id: 'formats.editor.existing',
    message: 'Edit {name}',
  }),
  'formats.editor.new': defineMessage({ id: 'formats.editor.new', message: 'New custom format' }),
  'formats.empty': defineMessage({ id: 'formats.empty', message: 'No custom formats yet' }),
  'formats.empty.description': defineMessage({
    id: 'formats.empty.description',
    message: 'Nothing scores a release beyond its quality until a format says what to look for.',
  }),
  'formats.enabled': defineMessage({ id: 'formats.enabled', message: 'Enabled' }),
  'formats.export.all': defineMessage({ id: 'formats.export.all', message: 'Select every format' }),
  'formats.export.build': defineMessage({
    id: 'formats.export.build',
    message: 'Build the document',
  }),
  'formats.export.clear': defineMessage({
    id: 'formats.export.clear',
    message: 'Clear the selection',
  }),
  'formats.export.document': defineMessage({
    id: 'formats.export.document',
    message: 'The exported document',
  }),
  'formats.export.download': defineMessage({ id: 'formats.export.download', message: 'Download' }),
  'formats.export.empty': defineMessage({
    id: 'formats.export.empty',
    message: 'Select at least one format to export.',
  }),
  'formats.export.failed': defineMessage({
    id: 'formats.export.failed',
    message: 'The document was not built',
  }),
  'formats.export.hint': defineMessage({
    id: 'formats.export.hint',
    message:
      'The upstream shape holds a name and its conditions and nothing else, so a key and whether a format is enabled are chosen again on import.',
  }),
  'formats.export.omitted': defineMessage({
    id: 'formats.export.omitted',
    message: 'Conditions left out of the document',
  }),
  'formats.export.subject': defineMessage({
    id: 'formats.export.subject',
    message: 'the document',
  }),
  'formats.export.select': defineMessage({
    id: 'formats.export.select',
    message: 'Export {name}',
  }),
  'formats.export.selected': defineMessage({
    id: 'formats.export.selected',
    message: '{count, plural, one {# format selected} other {# formats selected}}',
  }),
  'formats.export.title': defineMessage({ id: 'formats.export.title', message: 'Export' }),
  'formats.import.conflict': defineMessage({
    id: 'formats.import.conflict',
    message:
      '{name} was not imported: {slug} is already stored. Tick the overwrite box to replace it.',
  }),
  'formats.import.created': defineMessage({
    id: 'formats.import.created',
    message: '{name} was imported as {slug}.',
  }),
  'formats.import.disabled': defineMessage({
    id: 'formats.import.disabled',
    message: 'Imported disabled, because not every condition in it could be expressed.',
  }),
  'formats.import.document': defineMessage({
    id: 'formats.import.document',
    message: 'Document',
  }),
  'formats.import.document.hint': defineMessage({
    id: 'formats.import.document.hint',
    message: 'One custom format, or an array of them.',
  }),
  'formats.import.empty': defineMessage({
    id: 'formats.import.empty',
    message: 'The document holds no custom format.',
  }),
  'formats.import.failed': defineMessage({
    id: 'formats.import.failed',
    message: 'The document was not imported',
  }),
  'formats.import.file': defineMessage({ id: 'formats.import.file', message: 'Or choose a file' }),
  'formats.import.malformed': defineMessage({
    id: 'formats.import.malformed',
    message: 'That is not JSON: {detail}',
  }),
  'formats.import.nameless': defineMessage({
    id: 'formats.import.nameless',
    message: 'A document with no name was skipped.',
  }),
  'formats.import.notes': defineMessage({
    id: 'formats.import.notes',
    message: 'Conditions this host could not express',
  }),
  'formats.import.refused': defineMessage({
    id: 'formats.import.refused',
    message: 'The host refused {name}: {detail}',
  }),
  'formats.import.replace': defineMessage({
    id: 'formats.import.replace',
    message: 'Overwrite a stored format whose key matches',
  }),
  'formats.import.replaced': defineMessage({
    id: 'formats.import.replaced',
    message: '{slug} was replaced by {name}.',
  }),
  'formats.import.report': defineMessage({ id: 'formats.import.report', message: 'Import report' }),
  'formats.import.shape': defineMessage({
    id: 'formats.import.shape',
    message: 'A custom format document is an object, or an array of them.',
  }),
  'formats.import.skipped': defineMessage({
    id: 'formats.import.skipped',
    message: '{name} was not imported: no condition in it can be expressed here.',
  }),
  'formats.import.subject': defineMessage({
    id: 'formats.import.subject',
    message: 'the import',
  }),
  'formats.import.submit': defineMessage({
    id: 'formats.import.submit',
    message: 'Import the document',
  }),
  'formats.import.summary': defineMessage({
    id: 'formats.import.summary',
    message:
      '{stored, plural, one {# format stored} other {# formats stored}}, {skipped, plural, one {# skipped} other {# skipped}}.',
  }),
  'formats.import.title': defineMessage({ id: 'formats.import.title', message: 'Import' }),
  'formats.exporting': defineMessage({ id: 'formats.exporting', message: 'Building…' }),
  'formats.importing': defineMessage({ id: 'formats.importing', message: 'Importing…' }),
  'formats.includeWhenRenaming': defineMessage({
    id: 'formats.includeWhenRenaming',
    message: 'Include when renaming',
  }),
  'formats.mediaKinds': defineMessage({ id: 'formats.mediaKinds', message: 'Applies to' }),
  'formats.mediaKinds.hint': defineMessage({
    id: 'formats.mediaKinds.hint',
    message: 'Releases of a kind left unticked are never judged by this format.',
  }),
  'formats.mediaKinds.only': defineMessage({
    id: 'formats.mediaKinds.only',
    message: '{kinds} only',
  }),
  'formats.kind': defineMessage({ id: 'formats.kind', message: 'Kind' }),
  'formats.kind.edition': defineMessage({ id: 'formats.kind.edition', message: 'Edition' }),
  'formats.kind.language': defineMessage({ id: 'formats.kind.language', message: 'Language' }),
  'formats.kind.quality-modifier': defineMessage({
    id: 'formats.kind.quality-modifier',
    message: 'Quality modifier',
  }),
  'formats.kind.release-group': defineMessage({
    id: 'formats.kind.release-group',
    message: 'Release group',
  }),
  'formats.kind.release-title': defineMessage({
    id: 'formats.kind.release-title',
    message: 'Release title',
  }),
  'formats.kind.resolution': defineMessage({
    id: 'formats.kind.resolution',
    message: 'Resolution',
  }),
  'formats.kind.size': defineMessage({ id: 'formats.kind.size', message: 'Size' }),
  'formats.kind.source': defineMessage({ id: 'formats.kind.source', message: 'Source' }),
  'formats.kind.subtitle-language': defineMessage({
    id: 'formats.kind.subtitle-language',
    message: 'Subtitle language',
  }),
  'formats.label': defineMessage({ id: 'formats.label', message: 'Label' }),
  'formats.name': defineMessage({ id: 'formats.name', message: 'Name' }),
  'formats.name.taken': defineMessage({
    id: 'formats.name.taken',
    message: 'Another format is already called {name}.',
  }),
  'formats.negate': defineMessage({ id: 'formats.negate', message: 'Negate' }),
  'formats.parameter.language': defineMessage({
    id: 'formats.parameter.language',
    message: 'Language',
  }),
  'formats.parameter.maximum': defineMessage({
    id: 'formats.parameter.maximum',
    message: 'Maximum bytes',
  }),
  'formats.parameter.minimum': defineMessage({
    id: 'formats.parameter.minimum',
    message: 'Minimum bytes',
  }),
  'formats.parameter.modifier': defineMessage({
    id: 'formats.parameter.modifier',
    message: 'Modifier',
  }),
  'formats.parameter.others_only': defineMessage({
    id: 'formats.parameter.others_only',
    message: 'Only other languages',
  }),
  'formats.parameter.pattern': defineMessage({
    id: 'formats.parameter.pattern',
    message: 'Pattern',
  }),
  'formats.parameter.resolution': defineMessage({
    id: 'formats.parameter.resolution',
    message: 'Resolution',
  }),
  'formats.parameter.source': defineMessage({ id: 'formats.parameter.source', message: 'Source' }),
  'formats.pending': defineMessage({ id: 'formats.pending', message: 'the custom formats' }),
  'formats.release.edition': defineMessage({ id: 'formats.release.edition', message: 'Edition' }),
  'formats.release.group': defineMessage({ id: 'formats.release.group', message: 'Release group' }),
  'formats.release.languages': defineMessage({
    id: 'formats.release.languages',
    message: 'Languages',
  }),
  'formats.release.languages.assumed': defineMessage({
    id: 'formats.release.languages.assumed',
    message: '{language} (the original language of {title}; the name states none)',
  }),
  'formats.release.modifier': defineMessage({
    id: 'formats.release.modifier',
    message: 'Modifier',
  }),
  'formats.release.resolution': defineMessage({
    id: 'formats.release.resolution',
    message: 'Resolution',
  }),
  'formats.release.source': defineMessage({ id: 'formats.release.source', message: 'Source' }),
  'formats.release.subtitleLanguages': defineMessage({
    id: 'formats.release.subtitleLanguages',
    message: 'Subtitle languages',
  }),
  'formats.release.title': defineMessage({ id: 'formats.release.title', message: 'Title' }),
  'formats.release.year': defineMessage({ id: 'formats.release.year', message: 'Year' }),
  'formats.remove': defineMessage({ id: 'formats.remove', message: 'Remove' }),
  'formats.remove.confirm': defineMessage({
    id: 'formats.remove.confirm',
    message: 'Remove the format',
  }),
  'formats.remove.failed': defineMessage({
    id: 'formats.remove.failed',
    message: 'The format was not removed',
  }),
  'formats.remove.question': defineMessage({
    id: 'formats.remove.question',
    message: 'Remove {name}? Every profile that scores it stops scoring it.',
  }),
  'formats.remove.subject': defineMessage({ id: 'formats.remove.subject', message: 'the removal' }),
  'formats.required': defineMessage({ id: 'formats.required', message: 'Required' }),
  'formats.save': defineMessage({ id: 'formats.save', message: 'Save the format' }),
  'formats.save.failed': defineMessage({
    id: 'formats.save.failed',
    message: 'The format was not saved',
  }),
  'formats.save.subject': defineMessage({ id: 'formats.save.subject', message: 'the format' }),
  'formats.saved': defineMessage({ id: 'formats.saved', message: '{name} was saved.' }),
  'formats.saving': defineMessage({ id: 'formats.saving', message: 'Saving…' }),
  'formats.specification.add': defineMessage({
    id: 'formats.specification.add',
    message: 'Add a specification',
  }),
  'formats.specification.position': defineMessage({
    id: 'formats.specification.position',
    message: 'Specification {position}',
  }),
  'formats.specification.remove': defineMessage({
    id: 'formats.specification.remove',
    message: 'Remove',
  }),
  'formats.specification.remove.label': defineMessage({
    id: 'formats.specification.remove.label',
    message: 'Remove specification {position}',
  }),
  'formats.specifications': defineMessage({
    id: 'formats.specifications',
    message: 'Specifications',
  }),
  'formats.specifications.caption': defineMessage({
    id: 'formats.specifications.caption',
    message: 'The tests inside {name}',
  }),
  'formats.specifications.count': defineMessage({
    id: 'formats.specifications.count',
    message: '{count, plural, =0 {No tests} one {# test} other {# tests}}',
  }),
  'formats.specifications.empty': defineMessage({
    id: 'formats.specifications.empty',
    message: 'This format carries no tests, so it claims nothing.',
  }),
  'formats.test.caption': defineMessage({
    id: 'formats.test.caption',
    message: 'What each stored format said about {title}',
  }),
  'formats.test.description': defineMessage({
    id: 'formats.test.description',
    message:
      'Ask the host what the stored formats say about one release. Nothing is stored by a test.',
  }),
  'formats.test.empty': defineMessage({
    id: 'formats.test.empty',
    message: 'No custom formats are stored, so nothing was tried.',
  }),
  'formats.test.failed': defineMessage({
    id: 'formats.test.failed',
    message: 'The release was not tested',
  }),
  'formats.test.matched': defineMessage({ id: 'formats.test.matched', message: 'Matched' }),
  'formats.test.noScore': defineMessage({ id: 'formats.test.noScore', message: 'Not scored' }),
  'formats.test.parsed': defineMessage({
    id: 'formats.test.parsed',
    message: 'How the title parsed',
  }),
  'formats.test.profile': defineMessage({
    id: 'formats.test.profile',
    message: 'Quality profile',
  }),
  'formats.test.profile.none': defineMessage({
    id: 'formats.test.profile.none',
    message: 'No profile',
  }),
  'formats.test.mediaKind': defineMessage({ id: 'formats.test.mediaKind', message: 'Media kind' }),
  'formats.test.mediaKind.every': defineMessage({
    id: 'formats.test.mediaKind.every',
    message: 'Every kind',
  }),
  'formats.test.mediaKind.hint': defineMessage({
    id: 'formats.test.mediaKind.hint',
    message: 'Explain only the formats a title of this kind is judged by.',
  }),
  'formats.test.profile.pending': defineMessage({
    id: 'formats.test.profile.pending',
    message: 'the quality profiles',
  }),
  'formats.test.release': defineMessage({ id: 'formats.test.release', message: 'Release title' }),
  'formats.test.release.hint': defineMessage({
    id: 'formats.test.release.hint',
    message: 'The title as an indexer would send it.',
  }),
  'formats.test.score': defineMessage({
    id: 'formats.test.score',
    message: 'Total score: {score}',
  }),
  'formats.test.score.none': defineMessage({
    id: 'formats.test.score.none',
    message: 'No profile scored this release.',
  }),
  'formats.test.size': defineMessage({ id: 'formats.test.size', message: 'Size in bytes' }),
  'formats.test.size.hint': defineMessage({
    id: 'formats.test.size.hint',
    message: 'Optional. A title alone cannot answer a size specification.',
  }),
  'formats.test.subject': defineMessage({ id: 'formats.test.subject', message: 'the test' }),
  'formats.test.submit': defineMessage({ id: 'formats.test.submit', message: 'Test the release' }),
  'formats.test.title': defineMessage({ id: 'formats.test.title', message: 'Test a release' }),
  'formats.test.unmatched': defineMessage({ id: 'formats.test.unmatched', message: 'No match' }),
  'formats.testing': defineMessage({ id: 'formats.testing', message: 'Testing…' }),
  'parse.title': defineMessage({ id: 'parse.title', message: 'Read a release' }),
  'parse.description': defineMessage({
    id: 'parse.description',
    message:
      'Paste a release title or a path and the host answers with the reading it would use itself. Nothing is written, searched for or imported.',
  }),
  'parse.mode': defineMessage({ id: 'parse.mode', message: 'What you are pasting' }),
  'parse.mode.name': defineMessage({ id: 'parse.mode.name', message: 'A release title' }),
  'parse.mode.path': defineMessage({ id: 'parse.mode.path', message: 'A file path' }),
  'parse.input.name': defineMessage({ id: 'parse.input.name', message: 'Release title' }),
  'parse.input.name.hint': defineMessage({
    id: 'parse.input.name.hint',
    message: 'The name exactly as an indexer or a download client reports it.',
  }),
  'parse.input.path': defineMessage({ id: 'parse.input.path', message: 'File path' }),
  'parse.input.path.hint': defineMessage({
    id: 'parse.input.path.hint',
    message: 'A full path. The folders around the file are part of how the host reads it.',
  }),
  'parse.submit': defineMessage({ id: 'parse.submit', message: 'Read it' }),
  'parse.submitting': defineMessage({ id: 'parse.submitting', message: 'Reading…' }),
  'parse.subject': defineMessage({ id: 'parse.subject', message: 'the reading' }),
  'parse.failed': defineMessage({ id: 'parse.failed', message: 'The host could not read that' }),
  'parse.scope': defineMessage({ id: 'parse.scope', message: 'Ask about one target' }),
  'parse.scope.hint': defineMessage({
    id: 'parse.scope.hint',
    message: 'Leave this empty to ask the whole library. Each target you add narrows the question.',
  }),
  'parse.scope.placeholder': defineMessage({
    id: 'parse.scope.placeholder',
    message: 'Search the library',
  }),
  'parse.scope.pending': defineMessage({
    id: 'parse.scope.pending',
    message: 'Searching the library…',
  }),
  'parse.scope.failed': defineMessage({
    id: 'parse.scope.failed',
    message: 'The library could not be searched.',
  }),
  'parse.scope.empty': defineMessage({
    id: 'parse.scope.empty',
    message: 'No stored target matches that text.',
  }),
  'parse.scope.results': defineMessage({
    id: 'parse.scope.results',
    message: '{count, plural, one {# target matches} other {# targets match}}',
  }),
  'parse.scope.chosen': defineMessage({ id: 'parse.scope.chosen', message: 'Asking about' }),
  'parse.scope.none': defineMessage({
    id: 'parse.scope.none',
    message: 'Asking the whole library.',
  }),
  'parse.scope.remove': defineMessage({
    id: 'parse.scope.remove',
    message: 'Stop asking about {title}',
  }),
  'parse.answer.input': defineMessage({ id: 'parse.answer.input', message: 'What was read' }),
  'parse.answer.mode': defineMessage({ id: 'parse.answer.mode', message: 'Read as' }),
  'parse.answer.mode.name': defineMessage({
    id: 'parse.answer.mode.name',
    message: 'a release title',
  }),
  'parse.answer.mode.path': defineMessage({ id: 'parse.answer.mode.path', message: 'a path' }),
  'parse.unparsed.title': defineMessage({
    id: 'parse.unparsed.title',
    message: 'This did not parse.',
  }),
  'parse.unparsed.description': defineMessage({
    id: 'parse.unparsed.description',
    message:
      'The host found no reading of that text at all, so there was nothing to match a target against. That is a different answer from a release that parsed and matched nothing.',
  }),
  'parse.claims.title': defineMessage({ id: 'parse.claims.title', message: 'What it claimed' }),
  'parse.claims.count': defineMessage({
    id: 'parse.claims.count',
    message: '{count, plural, one {# target claimed it} other {# targets claimed it}}',
  }),
  'parse.claims.none.title': defineMessage({
    id: 'parse.claims.none.title',
    message: 'This parsed, and nothing in your library matches it.',
  }),
  'parse.claims.none.description': defineMessage({
    id: 'parse.claims.none.description',
    message:
      'The reading below is what the host got, so the text itself is fine. No stored target answers to it, which is why a download of this name would arrive unclaimed.',
  }),
  'parse.claim.target': defineMessage({
    id: 'parse.claim.target',
    message: 'Title',
  }),
  'parse.claim.items': defineMessage({ id: 'parse.claim.items', message: 'Items claimed' }),
  'parse.claim.items.none': defineMessage({
    id: 'parse.claim.items.none',
    message: 'The target, with no single item named.',
  }),
  'parse.claim.reading': defineMessage({
    id: 'parse.claim.reading',
    message: 'The reading that claimed it',
  }),
  'parse.readings.title': defineMessage({ id: 'parse.readings.title', message: 'How it reads' }),
  'parse.readings.count': defineMessage({
    id: 'parse.readings.count',
    message:
      '{count, plural, one {# reading} other {# readings, in the order the host ranks them}}',
  }),
  'parse.reading.nth': defineMessage({ id: 'parse.reading.nth', message: 'Reading {index}' }),
  'parse.field.releaseTitle': defineMessage({
    id: 'parse.field.releaseTitle',
    message: 'Release title',
  }),
  'parse.field.title': defineMessage({ id: 'parse.field.title', message: 'Title' }),
  'parse.field.titleWithoutYear': defineMessage({
    id: 'parse.field.titleWithoutYear',
    message: 'Title without the year',
  }),
  'parse.field.normalizedTitle': defineMessage({
    id: 'parse.field.normalizedTitle',
    message: 'Normalized title',
  }),
  'parse.field.allTitles': defineMessage({
    id: 'parse.field.allTitles',
    message: 'Every title read',
  }),
  'parse.field.year': defineMessage({ id: 'parse.field.year', message: 'Year' }),
  'parse.field.source': defineMessage({ id: 'parse.field.source', message: 'Source' }),
  'parse.field.sourceDetection': defineMessage({
    id: 'parse.field.sourceDetection',
    message: 'Source, how it was decided',
  }),
  'parse.field.resolution': defineMessage({ id: 'parse.field.resolution', message: 'Resolution' }),
  'parse.field.resolutionDetection': defineMessage({
    id: 'parse.field.resolutionDetection',
    message: 'Resolution, how it was decided',
  }),
  'parse.field.modifier': defineMessage({ id: 'parse.field.modifier', message: 'Modifier' }),
  'parse.field.revision': defineMessage({ id: 'parse.field.revision', message: 'Revision' }),
  'parse.field.languages': defineMessage({ id: 'parse.field.languages', message: 'Languages' }),
  'parse.field.releaseGroup': defineMessage({
    id: 'parse.field.releaseGroup',
    message: 'Release group',
  }),
  'parse.field.releaseHash': defineMessage({
    id: 'parse.field.releaseHash',
    message: 'Release hash',
  }),
  'parse.field.edition': defineMessage({ id: 'parse.field.edition', message: 'Edition' }),
  'parse.field.tmdbId': defineMessage({ id: 'parse.field.tmdbId', message: 'TMDB id' }),
  'parse.field.imdbId': defineMessage({ id: 'parse.field.imdbId', message: 'IMDb id' }),
  'parse.field.hardcodedSubs': defineMessage({
    id: 'parse.field.hardcodedSubs',
    message: 'Hardcoded subtitle tag',
  }),
  'parse.field.subtitleLanguages': defineMessage({
    id: 'parse.field.subtitleLanguages',
    message: 'Subtitle languages',
  }),
  'parse.field.seasons': defineMessage({ id: 'parse.field.seasons', message: 'Seasons' }),
  'parse.field.numbers': defineMessage({ id: 'parse.field.numbers', message: 'Episode numbers' }),
  'parse.field.absoluteNumbers': defineMessage({
    id: 'parse.field.absoluteNumbers',
    message: 'Absolute numbers',
  }),
  'parse.field.specialAbsoluteNumbers': defineMessage({
    id: 'parse.field.specialAbsoluteNumbers',
    message: 'Special absolute numbers',
  }),
  'parse.field.airDate': defineMessage({ id: 'parse.field.airDate', message: 'Air date' }),
  'parse.field.seasonPart': defineMessage({
    id: 'parse.field.seasonPart',
    message: 'Season part',
  }),
  'parse.field.dailyPart': defineMessage({ id: 'parse.field.dailyPart', message: 'Daily part' }),
  'parse.field.flags': defineMessage({ id: 'parse.field.flags', message: 'Also read as' }),
  'parse.quality.title': defineMessage({ id: 'parse.quality.title', message: 'Quality' }),
  'parse.episodes.title': defineMessage({ id: 'parse.episodes.title', message: 'Numbering' }),
  'parse.episodes.none': defineMessage({
    id: 'parse.episodes.none',
    message: 'No episode numbering was read from this.',
  }),
  'parse.part.whole': defineMessage({
    id: 'parse.part.whole',
    message: 'Not a partial pack',
  }),
  'parse.revision': defineMessage({
    id: 'parse.revision',
    message: 'Version {version}, real {real}',
  }),
  'parse.flag.repack': defineMessage({ id: 'parse.flag.repack', message: 'Repack' }),
  'parse.flag.fullSeason': defineMessage({
    id: 'parse.flag.fullSeason',
    message: 'Full season',
  }),
  'parse.flag.miniSeries': defineMessage({
    id: 'parse.flag.miniSeries',
    message: 'Mini-series',
  }),
  'parse.flag.seasonExtra': defineMessage({
    id: 'parse.flag.seasonExtra',
    message: 'Season extra',
  }),
  'parse.flag.seasonTitle': defineMessage({
    id: 'parse.flag.seasonTitle',
    message: 'Named by season title',
  }),
  'parse.flag.special': defineMessage({ id: 'parse.flag.special', message: 'Special' }),
  'parse.flag.splitEpisode': defineMessage({
    id: 'parse.flag.splitEpisode',
    message: 'Split episode',
  }),
  'formats.title': defineMessage({ id: 'formats.title', message: 'Custom formats' }),
  'formats.transfer.description': defineMessage({
    id: 'formats.transfer.description',
    message:
      'Custom formats travel as the JSON Sonarr and Radarr exchange — the document the TRaSH guides publish and this host accepts. Every condition that cannot be expressed here is named rather than dropped.',
  }),
  'formats.transfer.loss.invalid': defineMessage({
    id: 'formats.transfer.loss.invalid',
    message: '{implementation} states a value this host will not accept.',
  }),
  'formats.transfer.loss.native-only': defineMessage({
    id: 'formats.transfer.loss.native-only',
    message: '{implementation} has no equivalent in {surface}.',
  }),
  'formats.transfer.loss.unknown': defineMessage({
    id: 'formats.transfer.loss.unknown',
    message: '{implementation} has no equivalent here.',
  }),
  'formats.transfer.loss.unmappable': defineMessage({
    id: 'formats.transfer.loss.unmappable',
    message: '{implementation} carries a value this host cannot map.',
  }),
  'formats.transfer.loss.unnamed': defineMessage({
    id: 'formats.transfer.loss.unnamed',
    message: 'A condition that does not name its implementation has no equivalent here.',
  }),
  'formats.transfer.loss.unnumbered': defineMessage({
    id: 'formats.transfer.loss.unnumbered',
    message: '{implementation} names a value {surface} has no number for.',
  }),
  'formats.transfer.loss.unrecognised': defineMessage({
    id: 'formats.transfer.loss.unrecognised',
    message: '{implementation} was not carried, for a reason this page does not know: {reason}.',
  }),
  'formats.transfer.surface': defineMessage({
    id: 'formats.transfer.surface',
    message: 'Written for',
  }),
  'formats.transfer.surface.hint': defineMessage({
    id: 'formats.transfer.surface.hint',
    message:
      'Sonarr and Radarr number their sources differently, so a source condition needs this.',
  }),
  'formats.import.mediaKind': defineMessage({
    id: 'formats.import.mediaKind',
    message: 'Import for',
  }),
  'formats.import.mediaKind.every': defineMessage({
    id: 'formats.import.mediaKind.every',
    message: 'Movies and series',
  }),
  'formats.import.mediaKind.hint': defineMessage({
    id: 'formats.import.mediaKind.hint',
    message: "Choose one kind to keep each application's guide formats apart under the same names.",
  }),
  'formats.transfer.surface.radarr': defineMessage({
    id: 'formats.transfer.surface.radarr',
    message: 'Radarr',
  }),
  'formats.transfer.surface.sonarr': defineMessage({
    id: 'formats.transfer.surface.sonarr',
    message: 'Sonarr',
  }),
  'formats.transfer.title': defineMessage({
    id: 'formats.transfer.title',
    message: 'Import and export',
  }),
  'providers.add.indexer': defineMessage({
    id: 'providers.add.indexer',
    message: 'Add an indexer',
  }),
  'providers.add.downloadClient': defineMessage({
    id: 'providers.add.downloadClient',
    message: 'Add a download client',
  }),
  'providers.add.notifier': defineMessage({
    id: 'providers.add.notifier',
    message: 'Add a connection',
  }),
  'providers.add.mediaServer': defineMessage({
    id: 'providers.add.mediaServer',
    message: 'Add a media server',
  }),
  'providers.add.metadataProvider': defineMessage({
    id: 'providers.add.metadataProvider',
    message: 'Add a metadata source',
  }),
  'providers.cancel': defineMessage({ id: 'providers.cancel', message: 'Cancel' }),
  'schemaForm.default': defineMessage({
    id: 'schemaForm.default',
    message: 'Leave blank to use {value}.',
  }),
  'schemaForm.example': defineMessage({ id: 'schemaForm.example', message: 'e.g. {value}' }),
  'schemaForm.integer': defineMessage({
    id: 'schemaForm.integer',
    message: 'Enter a whole number.',
  }),
  'schemaForm.maximum': defineMessage({ id: 'schemaForm.maximum', message: 'At most {value}.' }),
  'schemaForm.minimum': defineMessage({ id: 'schemaForm.minimum', message: 'At least {value}.' }),
  'schemaForm.minLength': defineMessage({
    id: 'schemaForm.minLength',
    message: 'At least {value} characters.',
  }),
  'schemaForm.number': defineMessage({ id: 'schemaForm.number', message: 'Enter a number.' }),
  'schemaForm.optional': defineMessage({ id: 'schemaForm.optional', message: 'Optional.' }),
  'schemaForm.pattern': defineMessage({
    id: 'schemaForm.pattern',
    message: 'This is not in the expected form.',
  }),
  'schemaForm.required': defineMessage({ id: 'schemaForm.required', message: 'Required.' }),
  'schemaForm.unsupported': defineMessage({
    id: 'schemaForm.unsupported',
    message: '{label} cannot be changed here.',
  }),
  'providers.back': defineMessage({ id: 'providers.back', message: 'Back' }),
  'providers.caption': defineMessage({
    id: 'providers.caption',
    message: 'Configured providers of this kind',
  }),
  'providers.column.actions': defineMessage({ id: 'providers.column.actions', message: 'Actions' }),
  'providers.column.name': defineMessage({ id: 'providers.column.name', message: 'Name' }),
  'providers.column.plugin': defineMessage({ id: 'providers.column.plugin', message: 'Plugin' }),
  'providers.column.status': defineMessage({ id: 'providers.column.status', message: 'Status' }),
  'providers.disabled': defineMessage({ id: 'providers.disabled', message: 'Disabled' }),
  'providers.status.available': defineMessage({
    id: 'providers.status.available',
    message: 'Available',
  }),
  'providers.status.unavailable': defineMessage({
    id: 'providers.status.unavailable',
    message: 'Unavailable',
  }),
  'providers.edit': defineMessage({ id: 'providers.edit', message: 'Edit' }),
  'providers.edit.label': defineMessage({ id: 'providers.edit.label', message: 'Edit {name}' }),
  'providers.editor.plugin': defineMessage({
    id: 'providers.editor.plugin',
    message: 'Uses the {plugin} plugin.',
  }),
  'providers.editor.existing': defineMessage({
    id: 'providers.editor.existing',
    message: 'Edit {name}',
  }),
  'providers.editor.new': defineMessage({
    id: 'providers.editor.new',
    message: 'Add {plugin}',
  }),
  'providers.empty.downloadClient': defineMessage({
    id: 'providers.empty.downloadClient',
    message: 'No download clients yet',
  }),
  'providers.empty.indexer': defineMessage({
    id: 'providers.empty.indexer',
    message: 'No indexers yet',
  }),
  'providers.empty.mediaServer': defineMessage({
    id: 'providers.empty.mediaServer',
    message: 'No media servers yet',
  }),
  'providers.empty.metadataProvider': defineMessage({
    id: 'providers.empty.metadataProvider',
    message: 'No metadata sources yet',
  }),
  'providers.empty.notifier': defineMessage({
    id: 'providers.empty.notifier',
    message: 'No connections yet',
  }),
  'providers.empty.description': defineMessage({
    id: 'providers.empty.description',
    message: 'Add one from the plugins installed on this host.',
  }),
  'providers.field.label.apiKey': defineMessage({
    id: 'providers.field.label.apiKey',
    message: 'API key',
  }),
  'providers.field.label.minimumSeeders': defineMessage({
    id: 'providers.field.label.minimumSeeders',
    message: 'Minimum seeders',
  }),
  'providers.field.label.apiPath': defineMessage({
    id: 'providers.field.label.apiPath',
    message: 'API path',
  }),
  'providers.field.label.apiToken': defineMessage({
    id: 'providers.field.label.apiToken',
    message: 'API token',
  }),
  'providers.field.label.baseUrl': defineMessage({
    id: 'providers.field.label.baseUrl',
    message: 'Base URL',
  }),
  'providers.field.label.category': defineMessage({
    id: 'providers.field.label.category',
    message: 'Category',
  }),
  'providers.field.label.header': defineMessage({
    id: 'providers.field.label.header',
    message: 'Secret header',
  }),
  'providers.field.label.imageBaseUrl': defineMessage({
    id: 'providers.field.label.imageBaseUrl',
    message: 'Image base URL',
  }),
  'providers.field.label.password': defineMessage({
    id: 'providers.field.label.password',
    message: 'Password',
  }),
  'providers.field.label.pin': defineMessage({
    id: 'providers.field.label.pin',
    message: 'PIN',
  }),
  'providers.field.label.secret': defineMessage({
    id: 'providers.field.label.secret',
    message: 'Secret',
  }),
  'providers.field.label.surface': defineMessage({
    id: 'providers.field.label.surface',
    message: 'Payload format',
  }),
  'providers.field.label.timeout': defineMessage({
    id: 'providers.field.label.timeout',
    message: 'Timeout (seconds)',
  }),
  'providers.field.label.url': defineMessage({
    id: 'providers.field.label.url',
    message: 'URL',
  }),
  'providers.field.label.username': defineMessage({
    id: 'providers.field.label.username',
    message: 'Username',
  }),
  'providers.field.secret': defineMessage({
    id: 'providers.field.secret',
    message: 'Stored by this host and never shown again.',
  }),
  'providers.field.secret.stored': defineMessage({
    id: 'providers.field.secret.stored',
    message: 'A secret is already stored. Type a replacement or choose whether to keep it.',
  }),
  'providers.field.secret.retain': defineMessage({
    id: 'providers.field.secret.retain',
    message: 'Use saved value',
  }),
  'providers.instanceEnabled': defineMessage({
    id: 'providers.instanceEnabled',
    message: 'Enabled',
  }),
  'providers.kind.downloadClient': defineMessage({
    id: 'providers.kind.downloadClient',
    message: 'Download clients',
  }),
  'providers.kind.indexer': defineMessage({ id: 'providers.kind.indexer', message: 'Indexers' }),
  'providers.kind.metadataProvider': defineMessage({
    id: 'providers.kind.metadataProvider',
    message: 'Metadata sources',
  }),
  'providers.kind.mediaServer': defineMessage({
    id: 'providers.kind.mediaServer',
    message: 'Media servers',
  }),
  'providers.kind.notifier': defineMessage({ id: 'providers.kind.notifier', message: 'Connect' }),
  'providers.kind.indexer.description': defineMessage({
    id: 'providers.kind.indexer.description',
    message:
      'Where releases are searched for, such as Newznab and Torznab indexers, and when they are read and searched automatically.',
  }),
  'providers.kind.downloadClient.description': defineMessage({
    id: 'providers.kind.downloadClient.description',
    message:
      'What fetches grabbed releases, such as usenet and torrent download clients, and what happens to a download that stalls.',
  }),
  'providers.kind.notifier.description': defineMessage({
    id: 'providers.kind.notifier.description',
    message:
      'Notifications to other apps and services, such as a webhook, when releases are grabbed or imported.',
  }),
  'providers.kind.mediaServer.description': defineMessage({
    id: 'providers.kind.mediaServer.description',
    message:
      'Media servers, such as Jellyfin, that report what has been watched or played, for cleanup review.',
  }),
  'providers.kind.metadataProvider.description': defineMessage({
    id: 'providers.kind.metadataProvider.description',
    message: 'Where titles, episodes and artwork are looked up, such as TMDB or TVDB.',
  }),
  'providers.name': defineMessage({ id: 'providers.name', message: 'Name' }),
  'providers.pending': defineMessage({
    id: 'providers.pending',
    message: 'the configured providers',
  }),
  'providers.name.required': defineMessage({
    id: 'providers.name.required',
    message: 'Give it a name.',
  }),
  'providers.name.taken.downloadClient': defineMessage({
    id: 'providers.name.taken.downloadClient',
    message: 'Another download client is already called {name}.',
  }),
  'providers.name.taken.indexer': defineMessage({
    id: 'providers.name.taken.indexer',
    message: 'Another indexer is already called {name}.',
  }),
  'providers.name.taken.mediaServer': defineMessage({
    id: 'providers.name.taken.mediaServer',
    message: 'Another media server is already called {name}.',
  }),
  'providers.name.taken.metadataProvider': defineMessage({
    id: 'providers.name.taken.metadataProvider',
    message: 'Another metadata source is already called {name}.',
  }),
  'providers.name.taken.notifier': defineMessage({
    id: 'providers.name.taken.notifier',
    message: 'Another connection is already called {name}.',
  }),
  'providers.picker.label': defineMessage({
    id: 'providers.picker.label',
    message: 'Installed plugins',
  }),
  'providers.picker.prompt': defineMessage({
    id: 'providers.picker.prompt',
    message: 'Choose which one to set up.',
  }),
  'providers.plugin.missing': defineMessage({
    id: 'providers.plugin.missing',
    message: 'Its plugin is not installed',
  }),
  'providers.plugin.missing.description': defineMessage({
    id: 'providers.plugin.missing.description',
    message:
      'This host has no {plugin} plugin, so this cannot be edited. Reinstall the plugin, or remove this from the list.',
  }),
  'providers.plugins.empty': defineMessage({
    id: 'providers.plugins.empty',
    message: 'No plugin of this kind is installed',
  }),
  'providers.plugins.empty.description': defineMessage({
    id: 'providers.plugins.empty.description',
    message: 'This host has nothing of this kind to configure yet.',
  }),
  'providers.plugins.pending': defineMessage({
    id: 'providers.plugins.pending',
    message: 'the installed plugins',
  }),
  'providers.remove': defineMessage({ id: 'providers.remove', message: 'Remove' }),
  'providers.remove.confirm': defineMessage({
    id: 'providers.remove.confirm',
    message: 'Remove it',
  }),
  'providers.remove.failed': defineMessage({
    id: 'providers.remove.failed',
    message: 'The provider was not removed',
  }),
  'providers.remove.label': defineMessage({
    id: 'providers.remove.label',
    message: 'Remove {name}',
  }),
  'providers.remove.question': defineMessage({
    id: 'providers.remove.question',
    message: 'Remove {name}? This host stops using it and forgets its configuration.',
  }),
  'providers.remove.subject': defineMessage({
    id: 'providers.remove.subject',
    message: 'the removal',
  }),
  'providers.save': defineMessage({ id: 'providers.save', message: 'Save' }),
  'providers.save.failed': defineMessage({
    id: 'providers.save.failed',
    message: 'The provider was not saved',
  }),
  'providers.save.subject': defineMessage({
    id: 'providers.save.subject',
    message: 'the provider',
  }),
  'providers.saving': defineMessage({ id: 'providers.saving', message: 'Saving…' }),
  'providers.test': defineMessage({ id: 'providers.test', message: 'Test' }),
  'providers.test.failed': defineMessage({
    id: 'providers.test.failed',
    message: 'The test did not run',
  }),
  'providers.test.notOk': defineMessage({
    id: 'providers.test.notOk',
    message: 'Did not reach it',
  }),
  'providers.test.ok': defineMessage({ id: 'providers.test.ok', message: 'Reached it' }),
  'providers.test.subject': defineMessage({ id: 'providers.test.subject', message: 'the test' }),
  'target.metadata.details': defineMessage({
    id: 'target.metadata.details',
    message: 'Details',
  }),
  'table.sort.ascending': defineMessage({ id: 'table.sort.ascending', message: 'Ascending' }),
  'table.sort.descending': defineMessage({ id: 'table.sort.descending', message: 'Descending' }),
  'table.sort.none': defineMessage({ id: 'table.sort.none', message: 'Not sorted' }),
  'library.files': defineMessage({ id: 'library.files', message: 'Files' }),
  'library.files.any': defineMessage({ id: 'library.files.any', message: 'Any files' }),
  'library.files.missing': defineMessage({
    id: 'library.files.missing',
    message: 'Missing files',
  }),
  'library.files.cutoff': defineMessage({
    id: 'library.files.cutoff',
    message: 'Below cutoff',
  }),
  'library.files.both': defineMessage({
    id: 'library.files.both',
    message: 'Missing and below cutoff',
  }),
  'providers.events.title': defineMessage({
    id: 'providers.events.title',
    message: 'Notification events',
  }),
  'providers.events.hint': defineMessage({
    id: 'providers.events.hint',
    message: 'Choose the events to send. Clear every event to send no notifications.',
  }),
  'providers.events.all': defineMessage({
    id: 'providers.events.all',
    message: 'All events, including future events',
  }),
  'providers.events.imported': defineMessage({
    id: 'providers.events.imported',
    message: 'File imported or upgraded',
  }),
  'settings.section.qualitySizes': defineMessage({
    id: 'settings.section.qualitySizes',
    message: 'Quality sizes',
  }),
  'settings.section.qualitySizes.description': defineMessage({
    id: 'settings.section.qualitySizes.description',
    message: 'Set the smallest and largest release each quality may be, per minute of runtime.',
  }),
  'page.settings.qualitySizes.title': defineMessage({
    id: 'page.settings.qualitySizes.title',
    message: 'Quality sizes',
  }),
  'qualitySizes.title': defineMessage({
    id: 'qualitySizes.title',
    message: 'Quality sizes',
  }),
  'qualitySizes.description': defineMessage({
    id: 'qualitySizes.description',
    message:
      'Releases outside these limits are refused by automatic search and explained in manual results. Limits are in MB per minute of runtime, so a season pack is judged against every episode it covers; the hourly figure is MB/min × 60 in GB of 1024 MB. Among otherwise equal releases, the one closest to the preferred size wins, or the largest with no preference. Titles without a known runtime are not size checked.',
  }),
  'qualitySizes.pending': defineMessage({
    id: 'qualitySizes.pending',
    message: 'size limits',
  }),
  'qualitySizes.kind.tv': defineMessage({
    id: 'qualitySizes.kind.tv',
    message: 'Series',
  }),
  'qualitySizes.kind.movie': defineMessage({
    id: 'qualitySizes.kind.movie',
    message: 'Movies',
  }),
  'qualitySizes.unlimited': defineMessage({
    id: 'qualitySizes.unlimited',
    message: 'No limit',
  }),
  'qualitySizes.editor.title': defineMessage({
    id: 'qualitySizes.editor.title',
    message: '{kind}: {quality}',
  }),
  'qualitySizes.editor.description': defineMessage({
    id: 'qualitySizes.editor.description',
    message: 'MB per minute of runtime. A release exactly at a limit is accepted.',
  }),
  'qualitySizes.minimum': defineMessage({
    id: 'qualitySizes.minimum',
    message: 'Minimum (MB/min)',
  }),
  'qualitySizes.minimum.description': defineMessage({
    id: 'qualitySizes.minimum.description',
    message: '0 accepts any size from below.',
  }),
  'qualitySizes.maximum': defineMessage({
    id: 'qualitySizes.maximum',
    message: 'Maximum (MB/min)',
  }),
  'qualitySizes.maximum.description': defineMessage({
    id: 'qualitySizes.maximum.description',
    message: 'Leave empty for no maximum.',
  }),
  'qualitySizes.error.number': defineMessage({
    id: 'qualitySizes.error.number',
    message: 'Enter a number of 0 or more.',
  }),
  'qualitySizes.error.order': defineMessage({
    id: 'qualitySizes.error.order',
    message: 'The maximum must not be below the minimum.',
  }),
  'qualitySizes.disable': defineMessage({
    id: 'qualitySizes.disable',
    message: 'Remove limits',
  }),
  'qualitySizes.save': defineMessage({
    id: 'qualitySizes.save',
    message: 'Save changes',
  }),
  'qualitySizes.save.failed': defineMessage({
    id: 'qualitySizes.save.failed',
    message: 'The changes were not saved',
  }),
  'qualitySizes.save.subject': defineMessage({
    id: 'qualitySizes.save.subject',
    message: 'the size changes',
  }),
  'qualitySizes.state.changed': defineMessage({
    id: 'qualitySizes.state.changed',
    message: 'Changed',
  }),
  // The quality's name is spoken right after: "Minimum for WEBDL-1080p".
  'qualitySizes.thumb.minimum': defineMessage({
    id: 'qualitySizes.thumb.minimum',
    message: 'Minimum for',
  }),
  // The quality's name is spoken right after: "Minimum for WEBDL-1080p".
  'qualitySizes.thumb.maximum': defineMessage({
    id: 'qualitySizes.thumb.maximum',
    message: 'Maximum for',
  }),
  'qualitySizes.thumb.value': defineMessage({
    id: 'qualitySizes.thumb.value',
    message: '{size} MB/min, about {hourly} GB per hour',
  }),
  'qualitySizes.more': defineMessage({
    id: 'qualitySizes.more',
    message: 'More actions for {quality}',
  }),
  'qualitySizes.more.tooltip': defineMessage({
    id: 'qualitySizes.more.tooltip',
    message: 'More actions',
  }),
  'qualitySizes.exact': defineMessage({
    id: 'qualitySizes.exact',
    message: 'Enter exact values…',
  }),
  'qualitySizes.reset': defineMessage({
    id: 'qualitySizes.reset',
    message: 'Reset to default',
  }),
  'qualitySizes.reset.failed': defineMessage({
    id: 'qualitySizes.reset.failed',
    message: 'The limit was not reset',
  }),
  'qualitySizes.reset.subject': defineMessage({
    id: 'qualitySizes.reset.subject',
    message: 'the reset',
  }),
  'qualitySizes.apply': defineMessage({
    id: 'qualitySizes.apply',
    message: 'Apply',
  }),
  'qualitySizes.discard': defineMessage({
    id: 'qualitySizes.discard',
    message: 'Discard changes',
  }),
  'qualitySizes.unsaved': defineMessage({
    id: 'qualitySizes.unsaved',
    message: '{count, plural, one {# unsaved change} other {# unsaved changes}}',
  }),
  'qualitySizes.perMinute': defineMessage({
    id: 'qualitySizes.perMinute',
    message: '{size} MB/min',
  }),
  'qualitySizes.perHour': defineMessage({
    id: 'qualitySizes.perHour',
    message: '≈ {size} GB/h',
  }),
  'qualitySizes.noMinimum': defineMessage({
    id: 'qualitySizes.noMinimum',
    message: 'No minimum',
  }),
  'qualitySizes.reset.atDefault': defineMessage({
    id: 'qualitySizes.reset.atDefault',
    message: 'Already the default',
  }),
  'qualitySizes.range.between': defineMessage({
    id: 'qualitySizes.range.between',
    message: '{minimum}–{maximum} MB/min',
  }),
  'qualitySizes.range.atLeast': defineMessage({
    id: 'qualitySizes.range.atLeast',
    message: 'at least {minimum} MB/min',
  }),
  'qualitySizes.range.upTo': defineMessage({
    id: 'qualitySizes.range.upTo',
    message: 'up to {maximum} MB/min',
  }),
  'qualitySizes.range.none': defineMessage({
    id: 'qualitySizes.range.none',
    message: 'no limits',
  }),
  'qualitySizes.reset.question': defineMessage({
    id: 'qualitySizes.reset.question',
    message: 'Reset {quality} to {range}?',
  }),
  'qualitySizes.reset.consequence': defineMessage({
    id: 'qualitySizes.reset.consequence',
    message:
      'The stored limits are forgotten, and clients using the Sonarr or Radarr API read the default again.',
  }),
  'qualitySizes.thumb.preferred': defineMessage({
    id: 'qualitySizes.thumb.preferred',
    message: 'Preferred size for',
  }),
  'qualitySizes.preferredValue': defineMessage({
    id: 'qualitySizes.preferredValue',
    message: 'Preferred {size} MB/min',
  }),
  'qualitySizes.preferLargest': defineMessage({
    id: 'qualitySizes.preferLargest',
    message: 'Prefer largest',
  }),
  'qualitySizes.preferred': defineMessage({
    id: 'qualitySizes.preferred',
    message: 'Preferred (MB/min)',
  }),
  'qualitySizes.preferred.description': defineMessage({
    id: 'qualitySizes.preferred.description',
    message:
      'Among otherwise equal releases, the one closest to this size wins. Leave empty to prefer the largest.',
  }),
  'qualitySizes.error.preferred': defineMessage({
    id: 'qualitySizes.error.preferred',
    message: 'The preferred size must lie between the minimum and the maximum.',
  }),
  'qualitySizes.resetAll': defineMessage({
    id: 'qualitySizes.resetAll',
    message: 'Reset all to defaults',
  }),
  'qualitySizes.resetAll.question': defineMessage({
    id: 'qualitySizes.resetAll.question',
    message: 'Reset every quality size to its default?',
  }),
  'qualitySizes.resetAll.consequence': defineMessage({
    id: 'qualitySizes.resetAll.consequence',
    message:
      'Every stored limit, for series and movies, is forgotten in one step, and unsaved changes are discarded. Clients using the Sonarr or Radarr API read the defaults again.',
  }),
  'qualitySizes.resetAll.failed': defineMessage({
    id: 'qualitySizes.resetAll.failed',
    message: 'The limits were not reset',
  }),
  'qualitySizes.leave.question': defineMessage({
    id: 'qualitySizes.leave.question',
    message:
      '{count, plural, one {Leave without saving # change?} other {Leave without saving # changes?}}',
  }),
  'qualitySizes.leave.consequence': defineMessage({
    id: 'qualitySizes.leave.consequence',
    message: 'Unsaved quality size changes are lost when you leave this page.',
  }),
  'qualitySizes.leave.saving': defineMessage({
    id: 'qualitySizes.leave.saving',
    message: 'Saving your changes',
  }),
  'qualitySizes.leave.saving.consequence': defineMessage({
    id: 'qualitySizes.leave.saving.consequence',
    message: 'You leave this page as soon as they are saved.',
  }),
  'qualitySizes.leave.stay': defineMessage({
    id: 'qualitySizes.leave.stay',
    message: 'Stay on this page',
  }),
  'qualitySizes.leave.confirm': defineMessage({
    id: 'qualitySizes.leave.confirm',
    message: 'Leave without saving',
  }),
  'settings.section.tags': defineMessage({ id: 'settings.section.tags', message: 'Tags' }),
  'settings.section.tags.description': defineMessage({
    id: 'settings.section.tags.description',
    message: 'Name reusable labels for library organization and indexer scope.',
  }),
  'page.settings.tags.title': defineMessage({ id: 'page.settings.tags.title', message: 'Tags' }),
  'tags.title': defineMessage({ id: 'tags.title', message: 'Tags' }),
  'tags.description': defineMessage({
    id: 'tags.description',
    message: 'Create labels to organize titles and choose which indexers search for them.',
  }),
  'tags.pending': defineMessage({ id: 'tags.pending', message: 'tags' }),
  'tags.add': defineMessage({ id: 'tags.add', message: 'Add a tag' }),
  'tags.empty': defineMessage({ id: 'tags.empty', message: 'No tags yet' }),
  'tags.empty.description': defineMessage({
    id: 'tags.empty.description',
    message: 'Add a tag, then assign it from a title in the library.',
  }),
  'tags.caption': defineMessage({ id: 'tags.caption', message: 'Configured tags' }),
  'tags.column.label': defineMessage({ id: 'tags.column.label', message: 'Label and ID' }),
  'tags.column.actions': defineMessage({ id: 'tags.column.actions', message: 'Actions' }),
  'tags.edit': defineMessage({ id: 'tags.edit', message: 'Rename' }),
  'tags.edit.label': defineMessage({
    id: 'tags.edit.label',
    message: 'Rename {label}',
  }),
  'tags.duplicate': defineMessage({
    id: 'tags.duplicate',
    message: '{label} (#{number})',
  }),
  'tags.editor.description': defineMessage({
    id: 'tags.editor.description',
    message: 'Renaming a tag keeps it on every title and indexer that has it.',
  }),
  'tags.editor.new': defineMessage({ id: 'tags.editor.new', message: 'New tag' }),
  'tags.editor.existing': defineMessage({
    id: 'tags.editor.existing',
    message: 'Rename {label}',
  }),
  'tags.label': defineMessage({ id: 'tags.label', message: 'Label' }),
  'tags.save': defineMessage({ id: 'tags.save', message: 'Save tag' }),
  'tags.save.failed': defineMessage({ id: 'tags.save.failed', message: 'The tag was not saved' }),
  'tags.save.subject': defineMessage({ id: 'tags.save.subject', message: 'the tag' }),
  'tags.remove': defineMessage({ id: 'tags.remove', message: 'Delete' }),
  'tags.remove.label': defineMessage({
    id: 'tags.remove.label',
    message: 'Delete {label}',
  }),
  'tags.remove.question': defineMessage({
    id: 'tags.remove.question',
    message: 'Delete {label}? A tag in use must be unassigned first.',
  }),
  'tags.remove.confirm': defineMessage({ id: 'tags.remove.confirm', message: 'Delete tag' }),
  'tags.remove.failed': defineMessage({
    id: 'tags.remove.failed',
    message: 'The tag was not deleted',
  }),
  'tags.remove.subject': defineMessage({ id: 'tags.remove.subject', message: 'the deletion' }),
  'tags.save.taken': defineMessage({
    id: 'tags.save.taken',
    message: 'Another tag already has this label. Choose a different one.',
  }),
  'tags.remove.referenced': defineMessage({
    id: 'tags.remove.referenced',
    message:
      'This tag is still on {titles, plural, one {# title} other {# titles}} and {indexers, plural, one {# indexer} other {# indexers}}. Remove it from them first, then delete it.',
  }),
  'tags.remove.referenced.titles': defineMessage({
    id: 'tags.remove.referenced.titles',
    message:
      'This tag is still on {titles, plural, one {# title} other {# titles}}. Remove it from them first, then delete it.',
  }),
  'tags.remove.referenced.indexers': defineMessage({
    id: 'tags.remove.referenced.indexers',
    message:
      'This tag is still on {indexers, plural, one {# indexer} other {# indexers}}. Remove it from them first, then delete it.',
  }),
  'library.tags': defineMessage({ id: 'library.tags', message: 'Tags' }),
  'library.tags.one': defineMessage({ id: 'library.tags.one', message: 'Tags: {label}' }),
  'library.tags.count': defineMessage({
    id: 'library.tags.count',
    message: 'Tags: {count} selected',
  }),
  'library.tags.title': defineMessage({
    id: 'library.tags.title',
    message: 'Titles with any of these tags',
  }),
  'library.tags.find': defineMessage({ id: 'library.tags.find', message: 'Find a tag' }),
  'library.tags.none': defineMessage({
    id: 'library.tags.none',
    message: 'No tag has this in its name.',
  }),
  'library.tags.clear': defineMessage({ id: 'library.tags.clear', message: 'Clear tag filter' }),
  'target.tags': defineMessage({ id: 'target.tags', message: 'Tags' }),
  'target.tags.empty': defineMessage({
    id: 'target.tags.empty',
    message: 'There are no tags yet.',
  }),
  'target.tags.create': defineMessage({
    id: 'target.tags.create',
    message: 'Create a tag',
  }),
  'target.tags.add': defineMessage({
    id: 'target.tags.add',
    message: 'Add tags',
  }),
  'target.tags.read': defineMessage({
    id: 'target.tags.read',
    message: 'Tags: {tags}',
  }),
  'target.tags.save': defineMessage({ id: 'target.tags.save', message: 'Save tags' }),
  'target.tags.failed': defineMessage({
    id: 'target.tags.failed',
    message: 'The tags were not saved',
  }),
  'target.tags.subject': defineMessage({
    id: 'target.tags.subject',
    message: 'the tag assignment',
  }),
  'providers.tags.title': defineMessage({ id: 'providers.tags.title', message: 'Tag scope' }),
  'providers.tags.hint': defineMessage({
    id: 'providers.tags.hint',
    message: 'Use this indexer only for titles with any selected tag. Select none for every title.',
  }),
  'providers.tags.none': defineMessage({
    id: 'providers.tags.none',
    message: 'No tags exist, so this indexer is unrestricted.',
  }),
  'providers.provenance.sonarr': defineMessage({
    id: 'providers.provenance.sonarr',
    message: 'Synced as Sonarr',
  }),
  'providers.provenance.radarr': defineMessage({
    id: 'providers.provenance.radarr',
    message: 'Synced as Radarr',
  }),
  'providers.provenance.readarr': defineMessage({
    id: 'providers.provenance.readarr',
    message: 'Synced as Readarr',
  }),
  'providers.subject.synced': defineMessage({
    id: 'providers.subject.synced',
    message: '{name} ({source})',
  }),
  'providers.tags.unrestricted': defineMessage({
    id: 'providers.tags.unrestricted',
    message: 'All titles',
  }),
  'providers.tags.count': defineMessage({
    id: 'providers.tags.count',
    message: '{count, plural, one {# tag} other {# tags}}',
  }),
  'searchOperation.more': defineMessage({
    id: 'searchOperation.more',
    message:
      '{count, plural, one {# more search is waiting.} other {# more searches are waiting.}}',
  }),
  'searchOperation.pending': defineMessage({
    id: 'searchOperation.pending',
    message: 'Reading automatic search status…',
  }),
  'searchOperation.unavailable': defineMessage({
    id: 'searchOperation.unavailable',
    message: 'Automatic search status unavailable',
  }),
  'searchOperation.unavailable.description': defineMessage({
    id: 'searchOperation.unavailable.description',
    message:
      'Solarr could not confirm whether a search is already running. Try again before starting one.',
  }),
  'searchOperation.refreshing.description': defineMessage({
    id: 'searchOperation.refreshing.description',
    message: 'Confirming the current status with the host. Last known status remains below.',
  }),
  'searchOperation.title': defineMessage({
    id: 'searchOperation.title',
    message: 'Automatic search status',
  }),
  'searchOperation.navigation': defineMessage({
    id: 'searchOperation.navigation',
    message: 'Searches continue on the host when you leave this page.',
  }),
  'searchOperation.state.queued': defineMessage({
    id: 'searchOperation.state.queued',
    message: 'Waiting to search',
  }),
  'searchOperation.state.running': defineMessage({
    id: 'searchOperation.state.running',
    message: 'Searching',
  }),
  'searchOperation.state.finishing': defineMessage({
    id: 'searchOperation.state.finishing',
    message: 'Finishing download request',
  }),
  'searchOperation.outcome.cancelled': defineMessage({
    id: 'searchOperation.outcome.cancelled',
    message: 'Search cancelled',
  }),
  'searchOperation.outcome.completed': defineMessage({
    id: 'searchOperation.outcome.completed',
    message: 'Download started',
  }),
  'searchOperation.outcome.downloadAlreadyStarted': defineMessage({
    id: 'searchOperation.outcome.downloadAlreadyStarted',
    message: 'Download already started',
  }),
  'searchOperation.outcome.failed': defineMessage({
    id: 'searchOperation.outcome.failed',
    message: 'Search failed',
  }),
  'searchOperation.outcome.finished': defineMessage({
    id: 'searchOperation.outcome.finished',
    message: 'Search finished',
  }),
  'searchOperation.outcome.interrupted': defineMessage({
    id: 'searchOperation.outcome.interrupted',
    message: 'Search interrupted',
  }),
  'searchOperation.outcome.noResult': defineMessage({
    id: 'searchOperation.outcome.noResult',
    message: 'No matching download started',
  }),
  'searchOperation.outcome.reused': defineMessage({
    id: 'searchOperation.outcome.reused',
    message: 'Existing download reused',
  }),
  'searchOperation.outcome.timeout': defineMessage({
    id: 'searchOperation.outcome.timeout',
    message: 'Search timed out',
  }),
  'searchOperation.outcome.uncertain': defineMessage({
    id: 'searchOperation.outcome.uncertain',
    message: 'Download status unknown',
  }),
  'searchOperation.lastKnown': defineMessage({
    id: 'searchOperation.lastKnown',
    message: 'Last known status',
  }),
  'searchOperation.unlistedTitle': defineMessage({
    id: 'searchOperation.unlistedTitle',
    message: 'A title no longer in the library',
  }),
  'searchOperation.progress': defineMessage({
    id: 'searchOperation.progress',
    message: 'Automatic search for {subject}',
  }),
  'searchOperation.dismiss': defineMessage({
    id: 'searchOperation.dismiss',
    message: 'Dismiss {subject}',
  }),
  'searchOperation.cancel': defineMessage({
    id: 'searchOperation.cancel',
    message: 'Cancel search',
  }),
  'searchOperation.cancel.requested': defineMessage({
    id: 'searchOperation.cancel.requested',
    message: 'Cancellation requested',
  }),
  'searchOperation.cancel.failed': defineMessage({
    id: 'searchOperation.cancel.failed',
    message: 'The search was not cancelled',
  }),
  'searchOperation.cancel.subject': defineMessage({
    id: 'searchOperation.cancel.subject',
    message: 'the cancellation',
  }),
  'searchOperation.download': defineMessage({
    id: 'searchOperation.download',
    message: 'Open the download',
  }),
  'searchOperation.download.late': defineMessage({
    id: 'searchOperation.download.late',
    message: 'Open the download discovered later',
  }),
  'filter.toggle': defineMessage({ id: 'filter.toggle', message: 'Filters' }),
  'filter.toggle.active': defineMessage({
    id: 'filter.toggle.active',
    message: '{count} active',
  }),
  'target.group.choose.short': defineMessage({
    id: 'target.group.choose.short',
    message: 'Choose all',
  }),
  'target.group.monitoring.all': defineMessage({
    id: 'target.group.monitoring.all',
    message: 'All monitored',
  }),
  'target.group.monitoring.some': defineMessage({
    id: 'target.group.monitoring.some',
    message: '{monitored}/{items} monitored',
  }),
  'target.group.search.short': defineMessage({
    id: 'target.group.search.short',
    message: 'Search monitored',
  }),
  'setup.title': defineMessage({
    id: 'setup.title',
    message: 'Finish setting up',
  }),
  'setup.description': defineMessage({
    id: 'setup.description',
    message: 'Solarr needs each of these before it can add and download titles.',
  }),
  'setup.rootFolder': defineMessage({
    id: 'setup.rootFolder',
    message: 'A root folder to file titles in',
  }),
  'setup.qualityProfile': defineMessage({
    id: 'setup.qualityProfile',
    message: 'A quality profile, to say which releases to take',
  }),
  'setup.metadata': defineMessage({
    id: 'setup.metadata',
    message: 'An enabled metadata provider, to find titles',
  }),
  'setup.indexer': defineMessage({
    id: 'setup.indexer',
    message: 'An enabled indexer, to find releases',
  }),
  'setup.downloadClient': defineMessage({
    id: 'setup.downloadClient',
    message: 'An enabled download client, to fetch releases',
  }),
  'setup.done': defineMessage({
    id: 'setup.done',
    message: 'done',
  }),
  'setup.notDone': defineMessage({ id: 'setup.notDone', message: 'not done yet' }),
  'add.setup.title': defineMessage({
    id: 'add.setup.title',
    message: 'Add a metadata provider to search',
  }),
  'add.setup.description': defineMessage({
    id: 'add.setup.description',
    message: 'Finding a title asks a metadata provider, and none is enabled on this host.',
  }),
  'add.setup.action': defineMessage({
    id: 'add.setup.action',
    message: 'Set up a metadata provider',
  }),
  'parse.empty.toggle': defineMessage({
    id: 'parse.empty.toggle',
    message: '{count, plural, one {# field was empty} other {# fields were empty}}',
  }),
  'shell.collapseSidebar': defineMessage({
    id: 'shell.collapseSidebar',
    message: 'Collapse sidebar',
  }),
  'shell.expandSidebar': defineMessage({ id: 'shell.expandSidebar', message: 'Expand sidebar' }),

  'nav.blocklist': defineMessage({ id: 'nav.blocklist', message: 'Blocklist' }),
  'nav.unusedDownloads': defineMessage({
    id: 'nav.unusedDownloads',
    message: 'Unused downloads',
  }),
  'page.unusedDownloads.title': defineMessage({
    id: 'page.unusedDownloads.title',
    message: 'Unused downloads',
  }),
  'unusedDownloads.title': defineMessage({
    id: 'unusedDownloads.title',
    message: 'Unused downloads',
  }),
  'unusedDownloads.description': defineMessage({
    id: 'unusedDownloads.description',
    message:
      "Finished downloads in each client's own category that no library file uses: a release an upgrade replaced or a block rejected, a copied import, or one never imported. Removing one deletes its data from the download client. A download the library hardlinks is in use and not listed.",
  }),
  'unusedDownloads.pending': defineMessage({
    id: 'unusedDownloads.pending',
    message: 'Unused downloads',
  }),
  'unusedDownloads.empty': defineMessage({
    id: 'unusedDownloads.empty',
    message: 'Every finished download is in use by the library.',
  }),
  'unusedDownloads.total': defineMessage({
    id: 'unusedDownloads.total',
    message: '{count, plural, one {# unused download} other {# unused downloads}}',
  }),
  'unusedDownloads.unlisted': defineMessage({
    id: 'unusedDownloads.unlisted',
    message: '{client} could not be checked: {reason}',
  }),
  'unusedDownloads.caption': defineMessage({
    id: 'unusedDownloads.caption',
    message: 'Unused downloads',
  }),
  'unusedDownloads.column.select': defineMessage({
    id: 'unusedDownloads.column.select',
    message: 'Select',
  }),
  'unusedDownloads.column.download': defineMessage({
    id: 'unusedDownloads.column.download',
    message: 'Download',
  }),
  'unusedDownloads.column.size': defineMessage({
    id: 'unusedDownloads.column.size',
    message: 'Size',
  }),
  'unusedDownloads.column.ratio': defineMessage({
    id: 'unusedDownloads.column.ratio',
    message: 'Ratio',
  }),
  'unusedDownloads.column.seeding': defineMessage({
    id: 'unusedDownloads.column.seeding',
    message: 'Seeding',
  }),
  'unusedDownloads.column.actions': defineMessage({
    id: 'unusedDownloads.column.actions',
    message: 'Actions',
  }),
  'unusedDownloads.seeding.done': defineMessage({
    id: 'unusedDownloads.seeding.done',
    message: 'Done',
  }),
  'unusedDownloads.seeding.active': defineMessage({
    id: 'unusedDownloads.seeding.active',
    message: 'Still seeding',
  }),
  'unusedDownloads.selection.title': defineMessage({
    id: 'unusedDownloads.selection.title',
    message: 'Selected downloads',
  }),
  'unusedDownloads.selection.selectAll': defineMessage({
    id: 'unusedDownloads.selection.selectAll',
    message: 'Select every unused download',
  }),
  'unusedDownloads.selection.select': defineMessage({
    id: 'unusedDownloads.selection.select',
    message: 'Select {name}',
  }),
  'unusedDownloads.selection.count': defineMessage({
    id: 'unusedDownloads.selection.count',
    message: '{count, plural, one {# download selected} other {# downloads selected}}',
  }),
  'unusedDownloads.selection.clear': defineMessage({
    id: 'unusedDownloads.selection.clear',
    message: 'Clear selection',
  }),
  'unusedDownloads.selection.remove': defineMessage({
    id: 'unusedDownloads.selection.remove',
    message: 'Remove them',
  }),
  'unusedDownloads.selection.question': defineMessage({
    id: 'unusedDownloads.selection.question',
    message:
      'Remove {count, plural, one {# download} other {# downloads}} from the download client and delete the data?',
  }),
  'unusedDownloads.remove': defineMessage({
    id: 'unusedDownloads.remove',
    message: 'Remove',
  }),
  'unusedDownloads.remove.label': defineMessage({
    id: 'unusedDownloads.remove.label',
    message: 'Remove {name}',
  }),
  'unusedDownloads.remove.confirm': defineMessage({
    id: 'unusedDownloads.remove.confirm',
    message: 'Remove with data',
  }),
  'unusedDownloads.remove.question': defineMessage({
    id: 'unusedDownloads.remove.question',
    message: 'Remove {name} from the download client and delete its data?',
  }),
  'unusedDownloads.remove.subject': defineMessage({
    id: 'unusedDownloads.remove.subject',
    message: 'Removing unused downloads',
  }),
  'unusedDownloads.remove.failed': defineMessage({
    id: 'unusedDownloads.remove.failed',
    message: 'Could not remove the downloads',
  }),
  'unusedDownloads.remove.outcome': defineMessage({
    id: 'unusedDownloads.remove.outcome',
    message: 'Removed {removed} of {total} with their data.',
  }),
  'unusedDownloads.remove.left': defineMessage({
    id: 'unusedDownloads.remove.left',
    message: '{name} was left in the download client: {reason}',
  }),
  'page.blocklist.title': defineMessage({ id: 'page.blocklist.title', message: 'Blocklist' }),
  'release.blocklisted': defineMessage({ id: 'release.blocklisted', message: 'Blocklisted' }),
  'blocklist.title': defineMessage({ id: 'blocklist.title', message: 'Blocked releases' }),
  'blocklist.description': defineMessage({
    id: 'blocklist.description',
    message:
      'Automatic search, retry and upgrades skip these releases. A search by hand still lists them with the reason.',
  }),
  'blocklist.pending': defineMessage({ id: 'blocklist.pending', message: 'blocked releases' }),
  'blocklist.empty': defineMessage({
    id: 'blocklist.empty',
    message: 'No releases are blocked. Block a bad release from Downloads or History.',
  }),
  'blocklist.total': defineMessage({
    id: 'blocklist.total',
    message: '{count, plural, one {# blocked release} other {# blocked releases}}',
  }),
  'blocklist.caption': defineMessage({ id: 'blocklist.caption', message: 'Blocked releases' }),
  'blocklist.column.select': defineMessage({ id: 'blocklist.column.select', message: 'Select' }),
  'blocklist.column.identity': defineMessage({
    id: 'blocklist.column.identity',
    message: 'Details',
  }),
  'blocklist.column.release': defineMessage({
    id: 'blocklist.column.release',
    message: 'Release',
  }),
  'blocklist.column.reason': defineMessage({ id: 'blocklist.column.reason', message: 'Reason' }),
  'blocklist.column.date': defineMessage({ id: 'blocklist.column.date', message: 'Blocked' }),
  'blocklist.column.actions': defineMessage({
    id: 'blocklist.column.actions',
    message: 'Actions',
  }),
  'blocklist.forgotten': defineMessage({ id: 'blocklist.forgotten', message: 'Removed title' }),
  'blocklist.unblock': defineMessage({ id: 'blocklist.unblock', message: 'Unblock' }),
  'blocklist.unblock.label': defineMessage({
    id: 'blocklist.unblock.label',
    message: 'Unblock {release}',
  }),
  'blocklist.unblock.question': defineMessage({
    id: 'blocklist.unblock.question',
    message: 'Unblock {release}? Automatic search may choose it again.',
  }),
  'blocklist.unblock.subject': defineMessage({
    id: 'blocklist.unblock.subject',
    message: 'the unblock',
  }),
  'blocklist.unblock.failed': defineMessage({
    id: 'blocklist.unblock.failed',
    message: 'Unblock failed',
  }),
  'blocklist.unblock.outcome': defineMessage({
    id: 'blocklist.unblock.outcome',
    message: '{count, plural, one {# release unblocked.} other {# releases unblocked.}}',
  }),
  'blocklist.unblock.missing': defineMessage({
    id: 'blocklist.unblock.missing',
    message:
      '{count, plural, one {# entry was already gone.} other {# entries were already gone.}}',
  }),
  'blocklist.selection.title': defineMessage({
    id: 'blocklist.selection.title',
    message: 'Selected blocked releases',
  }),
  'blocklist.selection.count': defineMessage({
    id: 'blocklist.selection.count',
    message: '{count, plural, one {# release selected} other {# releases selected}}',
  }),
  'blocklist.selection.select': defineMessage({
    id: 'blocklist.selection.select',
    message: 'Select {release}',
  }),
  'blocklist.selection.selectAll': defineMessage({
    id: 'blocklist.selection.selectAll',
    message: 'Select all on this page',
  }),
  'blocklist.selection.clear': defineMessage({
    id: 'blocklist.selection.clear',
    message: 'Clear selection',
  }),
  'blocklist.selection.unblock': defineMessage({
    id: 'blocklist.selection.unblock',
    message: 'Unblock selected',
  }),
  'blocklist.selection.question': defineMessage({
    id: 'blocklist.selection.question',
    message:
      '{count, plural, one {Unblock # release? Automatic search may choose it again.} other {Unblock # releases? Automatic search may choose them again.}}',
  }),

  'block.action': defineMessage({ id: 'block.action', message: 'Block release' }),
  'block.action.label': defineMessage({
    id: 'block.action.label',
    message: 'Block release: {title}',
  }),
  'block.selection.action': defineMessage({
    id: 'block.selection.action',
    message: 'Block selected',
  }),
  'block.question': defineMessage({
    id: 'block.question',
    message: '{count, plural, one {Block # release?} other {Block # releases?}}',
  }),
  'block.explain': defineMessage({
    id: 'block.explain',
    message:
      'Automatic search, retry and upgrades will skip it for this title. Blocking alone leaves the download client and every file untouched.',
  }),
  'block.reason': defineMessage({ id: 'block.reason', message: 'Reason (optional)' }),
  'block.remove': defineMessage({
    id: 'block.remove',
    message: 'Also remove from Downloads and cancel the transfer',
  }),
  'block.deleteData': defineMessage({
    id: 'block.deleteData',
    message: 'Also delete the downloaded data',
  }),
  'block.deleteData.needsRemove': defineMessage({
    id: 'block.deleteData.needsRemove',
    message: 'Deleting data needs the entry to be removed as well.',
  }),
  'block.confirm': defineMessage({ id: 'block.confirm', message: 'Block' }),
  'block.confirmSearch': defineMessage({ id: 'block.confirmSearch', message: 'Block and search' }),
  'block.subject': defineMessage({ id: 'block.subject', message: 'the block' }),
  'block.failed': defineMessage({ id: 'block.failed', message: 'Block failed' }),
  'block.unknownRelease': defineMessage({
    id: 'block.unknownRelease',
    message: 'An unnamed release',
  }),
  'block.outcome': defineMessage({
    id: 'block.outcome',
    message: 'Blocked {blocked} of {total}.',
  }),
  'block.outcome.error': defineMessage({
    id: 'block.outcome.error',
    message: '{release} was not blocked: {error}',
  }),
  'block.outcome.existing': defineMessage({
    id: 'block.outcome.existing',
    message: '{release} was already blocked.',
  }),
  'block.outcome.removed': defineMessage({
    id: 'block.outcome.removed',
    message: '{release} was removed from Downloads.',
  }),
  'block.outcome.removedWithData': defineMessage({
    id: 'block.outcome.removedWithData',
    message: '{release} was removed and its downloaded data deleted.',
  }),
  'block.outcome.leftBehind': defineMessage({
    id: 'block.outcome.leftBehind',
    message: "{release}: check the title's folder: {reason}",
  }),
  'block.outcome.detached': defineMessage({
    id: 'block.outcome.detached',
    message: '{release} was removed, but the download client was not told: {reason}',
  }),
  'block.outcome.removalFailed': defineMessage({
    id: 'block.outcome.removalFailed',
    message: '{release} was blocked but not removed: {error}',
  }),
  'block.outcome.search': defineMessage({
    id: 'block.outcome.search',
    message: 'A search started for the items of {release}.',
  }),
  'block.outcome.searchFailed': defineMessage({
    id: 'block.outcome.searchFailed',
    message: '{release} was blocked, but the search did not start: {error}',
  }),
  'naming.title': defineMessage({
    id: 'naming.title',
    message: 'Media naming',
  }),
  'naming.description': defineMessage({
    id: 'naming.description',
    message:
      'Templates for the folders and files of future imports. Saving never renames or moves anything already in your library.',
  }),
  'naming.pending': defineMessage({
    id: 'naming.pending',
    message: 'the naming settings',
  }),
  'naming.scheme.movie': defineMessage({
    id: 'naming.scheme.movie',
    message: 'Movies',
  }),
  'naming.scheme.tv': defineMessage({
    id: 'naming.scheme.tv',
    message: 'Series',
  }),
  'naming.scheme.other': defineMessage({
    id: 'naming.scheme.other',
    message: 'Scheme {number}',
  }),
  'naming.scheme.description': defineMessage({
    id: 'naming.scheme.description',
    message: 'Destinations are relative to the root folder a title is filed under.',
  }),
  'naming.form.label': defineMessage({
    id: 'naming.form.label',
    message: '{scheme} naming',
  }),
  'naming.field.movie_folder': defineMessage({
    id: 'naming.field.movie_folder',
    message: 'Movie folder',
  }),
  'naming.field.movie_file': defineMessage({
    id: 'naming.field.movie_file',
    message: 'Movie file',
  }),
  'naming.field.other': defineMessage({
    id: 'naming.field.other',
    message: 'Setting {number}',
  }),
  'naming.field.series_folder': defineMessage({
    id: 'naming.field.series_folder',
    message: 'Series folder',
  }),
  'naming.field.season_folder': defineMessage({
    id: 'naming.field.season_folder',
    message: 'Season folder',
  }),
  'naming.field.specials_folder': defineMessage({
    id: 'naming.field.specials_folder',
    message: 'Specials folder',
  }),
  'naming.field.standard_episode': defineMessage({
    id: 'naming.field.standard_episode',
    message: 'Episode file',
  }),
  'naming.field.daily_episode': defineMessage({
    id: 'naming.field.daily_episode',
    message: 'Daily episode file',
  }),
  'naming.field.anime_episode': defineMessage({
    id: 'naming.field.anime_episode',
    message: 'Absolute-numbered episode file',
  }),
  'naming.field.multi_episode_style': defineMessage({
    id: 'naming.field.multi_episode_style',
    message: 'Multi-episode style',
  }),
  'naming.style.extend': defineMessage({
    id: 'naming.style.extend',
    message: 'Extend (S01E01-02-03)',
  }),
  'naming.style.duplicate': defineMessage({
    id: 'naming.style.duplicate',
    message: 'Duplicate (S01E01 - S01E02 - S01E03)',
  }),
  'naming.style.repeat': defineMessage({
    id: 'naming.style.repeat',
    message: 'Repeat (S01E01E02E03)',
  }),
  'naming.style.other': defineMessage({
    id: 'naming.style.other',
    message: 'Option {number}',
  }),
  'naming.style.scene': defineMessage({
    id: 'naming.style.scene',
    message: 'Scene (S01E01-E02-E03)',
  }),
  'naming.style.range': defineMessage({
    id: 'naming.style.range',
    message: 'Range (S01E01-03)',
  }),
  'naming.style.prefixed_range': defineMessage({
    id: 'naming.style.prefixed_range',
    message: 'Prefixed range (S01E01-E03)',
  }),
  'naming.field.replace_illegal_characters': defineMessage({
    id: 'naming.field.replace_illegal_characters',
    message: 'Replace illegal characters',
  }),
  'naming.field.colon_replacement': defineMessage({
    id: 'naming.field.colon_replacement',
    message: 'Colon replacement',
  }),
  'naming.choice.no': defineMessage({
    id: 'naming.choice.no',
    message: 'No — remove them',
  }),
  'naming.choice.yes': defineMessage({
    id: 'naming.choice.yes',
    message: 'Yes — substitute them (? becomes !, / becomes +)',
  }),
  'naming.choice.delete': defineMessage({
    id: 'naming.choice.delete',
    message: 'Delete',
  }),
  'naming.choice.dash': defineMessage({
    id: 'naming.choice.dash',
    message: 'Dash (Title-Part)',
  }),
  'naming.choice.space_dash': defineMessage({
    id: 'naming.choice.space_dash',
    message: 'Space dash (Title -Part)',
  }),
  'naming.choice.space_dash_space': defineMessage({
    id: 'naming.choice.space_dash_space',
    message: 'Space dash space (Title - Part)',
  }),
  'naming.choice.smart': defineMessage({
    id: 'naming.choice.smart',
    message: 'Smart (Title - Part, 10-30)',
  }),
  'naming.tokens': defineMessage({
    id: 'naming.tokens',
    message: 'Tokens you can use',
  }),
  'naming.tokens.all': defineMessage({
    id: 'naming.tokens.all',
    message: 'Every template',
  }),
  'naming.preview': defineMessage({
    id: 'naming.preview',
    message: 'Preview',
  }),
  'naming.save': defineMessage({
    id: 'naming.save',
    message: 'Save naming',
  }),
  'naming.defaults': defineMessage({
    id: 'naming.defaults',
    message: 'Use defaults',
  }),
  'naming.futureOnly': defineMessage({
    id: 'naming.futureOnly',
    message:
      'Applies to folders of titles added from now on and to files imported from now on. Files and folders already in your library keep their names.',
  }),
  'naming.preview.failed': defineMessage({
    id: 'naming.preview.failed',
    message: 'The preview did not run',
  }),
  'naming.preview.subject': defineMessage({
    id: 'naming.preview.subject',
    message: 'the preview',
  }),
  'naming.save.failed': defineMessage({
    id: 'naming.save.failed',
    message: 'The naming was not saved',
  }),
  'naming.save.subject': defineMessage({
    id: 'naming.save.subject',
    message: 'the naming',
  }),
  'naming.saved': defineMessage({
    id: 'naming.saved',
    message: 'Saved. Future imports use these names; existing files were not renamed.',
  }),
  'naming.invalid': defineMessage({
    id: 'naming.invalid',
    message: 'Fix the highlighted templates; nothing was saved.',
  }),
  'naming.examples.saved': defineMessage({
    id: 'naming.examples.saved',
    message: 'Destinations with the saved naming',
  }),
  'naming.examples.draft': defineMessage({
    id: 'naming.examples.draft',
    message: 'Destinations with these changes (not saved)',
  }),
  'naming.examples.none': defineMessage({
    id: 'naming.examples.none',
    message: 'No destinations to show until every template is valid.',
  }),
  'naming.example.movie_folder': defineMessage({
    id: 'naming.example.movie_folder',
    message: 'Movie folder',
  }),
  'naming.example.movie': defineMessage({
    id: 'naming.example.movie',
    message: 'Movie',
  }),
  'naming.example.other': defineMessage({
    id: 'naming.example.other',
    message: 'Example {number}',
  }),
  'naming.example.movie_edition': defineMessage({
    id: 'naming.example.movie_edition',
    message: 'Movie edition',
  }),
  'naming.example.series_folder': defineMessage({
    id: 'naming.example.series_folder',
    message: 'Series folder',
  }),
  'naming.example.episode': defineMessage({
    id: 'naming.example.episode',
    message: 'Episode',
  }),
  'naming.example.multi_episode': defineMessage({
    id: 'naming.example.multi_episode',
    message: 'Multi-episode file',
  }),
  'naming.example.daily_episode': defineMessage({
    id: 'naming.example.daily_episode',
    message: 'Daily episode',
  }),
  'naming.example.anime_episode': defineMessage({
    id: 'naming.example.anime_episode',
    message: 'Absolute-numbered episode',
  }),
  'naming.example.anime_multi_episode': defineMessage({
    id: 'naming.example.anime_multi_episode',
    message: 'Absolute-numbered multi-episode file',
  }),
  'naming.example.special_episode': defineMessage({
    id: 'naming.example.special_episode',
    message: 'Special',
  }),
  'organization.title': defineMessage({ id: 'organization.title', message: 'Organize files' }),
  'organization.actionWithState': defineMessage({
    id: 'organization.actionWithState',
    message: 'Organize files, {state}',
  }),
  'organization.description': defineMessage({
    id: 'organization.description',
    message:
      'Preview configured names, then move only the files you approve within this title’s folder and filesystem. Files that cannot be moved safely stay where they are.',
  }),
  'organization.preview': defineMessage({
    id: 'organization.preview',
    message: 'Preview the new names',
  }),
  'organization.previewAgain': defineMessage({
    id: 'organization.previewAgain',
    message: 'Preview again',
  }),
  'organization.operationPicker': defineMessage({
    id: 'organization.operationPicker',
    message: 'Recent organization operation',
  }),
  'organization.operationOption': defineMessage({
    id: 'organization.operationOption',
    message: '{date} · {state}',
  }),
  'organization.previewFailed': defineMessage({
    id: 'organization.previewFailed',
    message: 'The organization preview did not run',
  }),
  'organization.previewSubject': defineMessage({
    id: 'organization.previewSubject',
    message: 'the organization preview',
  }),
  'organization.recentSubject': defineMessage({
    id: 'organization.recentSubject',
    message: 'the latest organization operation',
  }),
  'organization.operationSubject': defineMessage({
    id: 'organization.operationSubject',
    message: 'the organization operation',
  }),
  'organization.empty.title': defineMessage({
    id: 'organization.empty.title',
    message: 'No organization preview yet',
  }),
  'organization.empty.description': defineMessage({
    id: 'organization.empty.description',
    message: 'Preview this title to compare its managed files with the configured names.',
  }),
  'organization.review': defineMessage({
    id: 'organization.review',
    message: 'What would move',
  }),
  'organization.created': defineMessage({
    id: 'organization.created',
    message: 'Created {date}',
  }),
  'organization.folder': defineMessage({
    id: 'organization.folder',
    message: 'In {path}',
  }),
  'organization.nothing.title': defineMessage({
    id: 'organization.nothing.title',
    message: 'Nothing to rename',
  }),
  'organization.nothing.description': defineMessage({
    id: 'organization.nothing.description',
    message:
      '{count, plural, one {The one file of this title already has the name your settings give it.} other {All # files of this title already have the names your settings give them.}}',
  }),
  'organization.review.run': defineMessage({ id: 'organization.review.run', message: 'Files' }),
  'organization.noFiles.title': defineMessage({
    id: 'organization.noFiles.title',
    message: 'No managed files to organize',
  }),
  'organization.noFiles.description': defineMessage({
    id: 'organization.noFiles.description',
    message: 'This title has no recorded files that can be compared with its naming settings.',
  }),
  'organization.selectReady': defineMessage({
    id: 'organization.selectReady',
    message:
      '{count, plural, one {Select the # file that would move} other {Select all # files that would move}}',
  }),
  'organization.apply': defineMessage({
    id: 'organization.apply',
    message: '{count, plural, one {Apply # file} other {Apply # files}}',
  }),
  'organization.retry': defineMessage({
    id: 'organization.retry',
    message: 'Retry failed files',
  }),
  'organization.count': defineMessage({
    id: 'organization.count',
    message:
      '{count, plural, one {# file} other {# files}}{unchanged, plural, =0 {} one {, # already named right} other {, # already named right}}',
  }),
  'organization.applyFailed': defineMessage({
    id: 'organization.applyFailed',
    message: 'The approved files were not applied',
  }),
  'organization.retryFailed': defineMessage({
    id: 'organization.retryFailed',
    message: 'The failed files were not retried',
  }),
  'organization.runningSubject': defineMessage({
    id: 'organization.runningSubject',
    message: 'the file moves',
  }),
  'organization.writeSubject': defineMessage({
    id: 'organization.writeSubject',
    message: 'the organization request',
  }),
  'organization.outcome': defineMessage({
    id: 'organization.outcome',
    message: '{moved} moved · {unchanged} unchanged · {failed} failed',
  }),
  'organization.retrySelection': defineMessage({
    id: 'organization.retrySelection',
    message:
      '{count, plural, one {Retry the same # approved file} other {Retry the same # approved files}}',
  }),
  'organization.select': defineMessage({
    id: 'organization.select',
    message: 'Select {path} for organization',
  }),
  'organization.source': defineMessage({
    id: 'organization.source',
    message: 'Now',
  }),
  'organization.destination': defineMessage({
    id: 'organization.destination',
    message: 'Becomes',
  }),
  'organization.destination.none': defineMessage({
    id: 'organization.destination.none',
    message: 'No destination',
  }),
  'organization.entry.ready': defineMessage({ id: 'organization.entry.ready', message: 'Ready' }),
  'organization.entry.unchanged': defineMessage({
    id: 'organization.entry.unchanged',
    message: 'Unchanged',
  }),
  'organization.entry.blocked': defineMessage({
    id: 'organization.entry.blocked',
    message: 'Blocked',
  }),
  'organization.entry.moved': defineMessage({ id: 'organization.entry.moved', message: 'Moved' }),
  'organization.entry.failed': defineMessage({
    id: 'organization.entry.failed',
    message: 'Failed',
  }),
  'organization.state.previewed': defineMessage({
    id: 'organization.state.previewed',
    message: 'Ready to review',
  }),
  'organization.state.queued': defineMessage({
    id: 'organization.state.queued',
    message: 'Waiting to organize',
  }),
  'organization.state.running': defineMessage({
    id: 'organization.state.running',
    message: 'Organizing',
  }),
  'organization.state.completed': defineMessage({
    id: 'organization.state.completed',
    message: 'Completed',
  }),
  'organization.state.partial': defineMessage({
    id: 'organization.state.partial',
    message: 'Some files failed',
  }),
  'organization.state.interrupted': defineMessage({
    id: 'organization.state.interrupted',
    message: 'Interrupted',
  }),
  'access.refused': defineMessage({
    id: 'access.refused',
    message: "Your role can't do this. Ask an administrator if you need it.",
  }),
  'access.refused.title': defineMessage({
    id: 'access.refused.title',
    message: "Your role can't do this",
  }),
  'access.refused.description': defineMessage({
    id: 'access.refused.description',
    message: 'Ask an administrator if you need it.',
  }),
  'access.settingsReadOnly': defineMessage({
    id: 'access.settingsReadOnly',
    message: 'Your role can read these settings but not change them.',
  }),
  'role.admin': defineMessage({
    id: 'role.admin',
    message: 'Admin',
  }),
  'role.editor': defineMessage({
    id: 'role.editor',
    message: 'Editor',
  }),
  'role.viewer': defineMessage({
    id: 'role.viewer',
    message: 'Viewer',
  }),
  'role.requester': defineMessage({
    id: 'role.requester',
    message: 'Requester',
  }),
  'login.admin.title': defineMessage({
    id: 'login.admin.title',
    message: 'Create administrator',
  }),
  'login.admin.intro': defineMessage({
    id: 'login.admin.intro',
    message:
      'No account exists yet. Create the administrator now: until one exists, anyone with the setup code from the log can. It manages settings and other accounts, and you are signed in as it. Choose a password you keep somewhere safe.',
  }),
  'login.setupCode': defineMessage({
    id: 'login.setupCode',
    message: 'Setup code',
  }),
  'login.setupCode.help': defineMessage({
    id: 'login.setupCode.help',
    message: "Printed in Solarr's log when it starts without an administrator.",
  }),
  'login.setupCode.missing': defineMessage({
    id: 'login.setupCode.missing',
    message: "Enter the setup code from Solarr's log.",
  }),
  'login.setupCode.wrong': defineMessage({
    id: 'login.setupCode.wrong',
    message: "That setup code is not right. Copy it from Solarr's latest start in the log.",
  }),
  'login.admin.submit': defineMessage({
    id: 'login.admin.submit',
    message: 'Create administrator',
  }),
  'login.admin.submitting': defineMessage({
    id: 'login.admin.submitting',
    message: 'Creating…',
  }),
  'login.username': defineMessage({
    id: 'login.username',
    message: 'Username',
  }),
  'login.password': defineMessage({
    id: 'login.password',
    message: 'Password',
  }),
  'login.confirmPassword': defineMessage({
    id: 'login.confirmPassword',
    message: 'Confirm password',
  }),
  'login.passwordHint': defineMessage({
    id: 'login.passwordHint',
    message: 'At least 8 characters.',
  }),
  'login.passwordTooShort': defineMessage({
    id: 'login.passwordTooShort',
    message: 'Use at least 8 characters.',
  }),
  'login.passwordMismatch': defineMessage({
    id: 'login.passwordMismatch',
    message: 'The passwords do not match.',
  }),
  'login.submit': defineMessage({
    id: 'login.submit',
    message: 'Sign in',
  }),
  'login.submitting': defineMessage({
    id: 'login.submitting',
    message: 'Signing in…',
  }),
  'login.invalidCredentials': defineMessage({
    id: 'login.invalidCredentials',
    message: 'That username and password did not match an account.',
  }),
  'login.throttled': defineMessage({
    id: 'login.throttled',
    message:
      'Too many failed attempts. Try again in {minutes, plural, one {# minute} other {# minutes}}.',
  }),
  'login.throttledLater': defineMessage({
    id: 'login.throttledLater',
    message: 'Too many failed attempts. Wait a few minutes and try again.',
  }),
  'login.unreachable': defineMessage({
    id: 'login.unreachable',
    message: 'This host did not answer. Check your connection and try again.',
  }),
  'login.setupClosed': defineMessage({
    id: 'login.setupClosed',
    message: 'An account already exists on this host. Sign in with a username and password.',
  }),
  'account.menu': defineMessage({
    id: 'account.menu',
    message: 'Account: {username}, {role}',
  }),
  'account.signedInAs': defineMessage({
    id: 'account.signedInAs',
    message: 'Signed in as {username}',
  }),
  'account.changePassword': defineMessage({
    id: 'account.changePassword',
    message: 'Change password',
  }),
  'account.preferences': defineMessage({
    id: 'account.preferences',
    message: 'Preferences',
  }),
  'account.signOut': defineMessage({
    id: 'account.signOut',
    message: 'Sign out',
  }),
  'account.signOutFailed': defineMessage({
    id: 'account.signOutFailed',
    message: 'Could not sign out. {message}',
  }),
  'account.password.description': defineMessage({
    id: 'account.password.description',
    message: 'Other browsers signed in to this account are signed out. This one stays signed in.',
  }),
  'account.password.current': defineMessage({
    id: 'account.password.current',
    message: 'Current password',
  }),
  'account.password.new': defineMessage({
    id: 'account.password.new',
    message: 'New password',
  }),
  'account.password.confirm': defineMessage({
    id: 'account.password.confirm',
    message: 'Confirm new password',
  }),
  'account.password.saving': defineMessage({
    id: 'account.password.saving',
    message: 'Changing…',
  }),
  'account.password.saved': defineMessage({
    id: 'account.password.saved',
    message: 'Password changed.',
  }),
  'account.password.wrongCurrent': defineMessage({
    id: 'account.password.wrongCurrent',
    message: 'The current password is not correct.',
  }),
  'account.password.failed': defineMessage({
    id: 'account.password.failed',
    message: 'Password not changed',
  }),
  'account.password.subject': defineMessage({
    id: 'account.password.subject',
    message: 'the password change',
  }),
  'page.settings.general.title': defineMessage({
    id: 'page.settings.general.title',
    message: 'General',
  }),
  'settings.section.general': defineMessage({
    id: 'settings.section.general',
    message: 'General',
  }),
  'settings.section.general.description': defineMessage({
    id: 'settings.section.general.description',
    message: 'Optional media shelves and the API key other apps use to connect to Solarr.',
  }),
  'general.optionalMedia.title': defineMessage({
    id: 'general.optionalMedia.title',
    message: 'Optional media shelves',
  }),
  'general.optionalMedia.description': defineMessage({
    id: 'general.optionalMedia.description',
    message: 'Enable additional media types beyond movies and TV.',
  }),
  'apiKey.title': defineMessage({
    id: 'apiKey.title',
    message: 'API key',
  }),
  'apiKey.description': defineMessage({
    id: 'apiKey.description',
    message:
      'Apps such as Prowlarr and Seerr connect to Solarr with this key. Anyone who has it has full access, so share it only with apps you trust.',
  }),
  'apiKey.pending': defineMessage({
    id: 'apiKey.pending',
    message: 'API key',
  }),
  'apiKey.label': defineMessage({
    id: 'apiKey.label',
    message: 'Key',
  }),
  'apiKey.hidden': defineMessage({
    id: 'apiKey.hidden',
    message: 'Hidden. Show the key to read it.',
  }),
  'apiKey.generated': defineMessage({
    id: 'apiKey.generated',
    message: 'Generated by Solarr and kept in config.toml beside the database.',
  }),
  'apiKey.fromEnvironment': defineMessage({
    id: 'apiKey.fromEnvironment',
    message:
      'Set by SOLARR_API_KEY where this host is started. Change it there and restart Solarr to use a different key.',
  }),
  'apiKey.show': defineMessage({
    id: 'apiKey.show',
    message: 'Show key',
  }),
  'apiKey.copy': defineMessage({
    id: 'apiKey.copy',
    message: 'Copy key',
  }),
  'apiKey.copied': defineMessage({
    id: 'apiKey.copied',
    message: 'API key copied.',
  }),
  'apiKey.copyFailed': defineMessage({
    id: 'apiKey.copyFailed',
    message: 'Could not copy the key. Show it and copy it by hand.',
  }),
  'apiKey.regenerate': defineMessage({
    id: 'apiKey.regenerate',
    message: 'Regenerate key',
  }),
  'apiKey.regenerate.question': defineMessage({
    id: 'apiKey.regenerate.question',
    message: 'Regenerate the API key?',
  }),
  'apiKey.regenerate.warning': defineMessage({
    id: 'apiKey.regenerate.warning',
    message:
      'The current key stops working at once. Prowlarr, Seerr and every other app connected with it lose access until you give them the new key.',
  }),
  'apiKey.regenerate.confirm': defineMessage({
    id: 'apiKey.regenerate.confirm',
    message: 'Regenerate key',
  }),
  'apiKey.regenerate.subject': defineMessage({
    id: 'apiKey.regenerate.subject',
    message: 'Regenerating the API key',
  }),
  'apiKey.regenerate.failed': defineMessage({
    id: 'apiKey.regenerate.failed',
    message: 'The API key was not regenerated',
  }),
  'apiKey.regenerated': defineMessage({
    id: 'apiKey.regenerated',
    message: 'New API key in force. Update every connected app.',
  }),
  'page.settings.users.title': defineMessage({
    id: 'page.settings.users.title',
    message: 'Users',
  }),
  'settings.section.users': defineMessage({
    id: 'settings.section.users',
    message: 'Users',
  }),
  'settings.section.users.description': defineMessage({
    id: 'settings.section.users.description',
    message: 'Who can sign in, and what each person may change.',
  }),
  'interface.title': defineMessage({
    id: 'interface.title',
    message: 'Interface',
  }),
  'page.preferences.title': defineMessage({
    id: 'page.preferences.title',
    message: 'Preferences',
  }),
  'interface.description.requester': defineMessage({
    id: 'interface.description.requester',
    message: 'Saved to your account, so these follow you to every browser you sign in from.',
  }),
  'interface.description': defineMessage({
    id: 'interface.description',
    message:
      'Saved to your account, so these follow you to every browser you sign in from. Pages remember the layout, sort and filters you last chose on them.',
  }),
  'interface.startPage': defineMessage({ id: 'interface.startPage', message: 'Start page' }),
  'interface.startPage.automatic': defineMessage({
    id: 'interface.startPage.automatic',
    message: 'Automatic',
  }),
  'interface.startPage.description': defineMessage({
    id: 'interface.startPage.description',
    message: 'Where Solarr opens after you sign in, and where the logo leads.',
  }),
  'interface.noAccount': defineMessage({
    id: 'interface.noAccount',
    message: 'Preferences belong to an account. Sign in with a username to choose them.',
  }),
  'interface.saved': defineMessage({
    id: 'interface.saved',
    message: 'Preferences saved.',
  }),
  'interface.save.failed': defineMessage({
    id: 'interface.save.failed',
    message: 'Preferences were not saved',
  }),
  'interface.save.subject': defineMessage({
    id: 'interface.save.subject',
    message: 'preferences',
  }),
  'users.pending': defineMessage({
    id: 'users.pending',
    message: 'accounts',
  }),
  'users.caption': defineMessage({
    id: 'users.caption',
    message: 'Accounts on this host',
  }),
  'users.count': defineMessage({
    id: 'users.count',
    message: '{count, plural, one {# account} other {# accounts}}',
  }),
  'users.column.username': defineMessage({
    id: 'users.column.username',
    message: 'Username',
  }),
  'users.column.role': defineMessage({
    id: 'users.column.role',
    message: 'Role',
  }),
  'users.column.created': defineMessage({
    id: 'users.column.created',
    message: 'Created',
  }),
  'users.column.actions': defineMessage({
    id: 'users.column.actions',
    message: 'Actions',
  }),
  'users.you': defineMessage({
    id: 'users.you',
    message: 'You',
  }),
  'users.add': defineMessage({
    id: 'users.add',
    message: 'Add a user',
  }),
  'users.add.description': defineMessage({
    id: 'users.add.description',
    message: 'They sign in with this username and password. Tell them the password another way.',
  }),
  'users.add.failed': defineMessage({
    id: 'users.add.failed',
    message: 'User not added',
  }),
  'users.add.subject': defineMessage({
    id: 'users.add.subject',
    message: 'the new account',
  }),
  'users.added': defineMessage({
    id: 'users.added',
    message: 'Added {username}.',
  }),
  'users.role': defineMessage({
    id: 'users.role',
    message: 'Role',
  }),
  'users.role.label': defineMessage({
    id: 'users.role.label',
    message: 'Role for {username}',
  }),
  'users.role.failed': defineMessage({
    id: 'users.role.failed',
    message: 'Role not changed for {username}',
  }),
  'users.role.saved': defineMessage({
    id: 'users.role.saved',
    message: '{username} is now {role}.',
  }),
  'users.role.subject': defineMessage({
    id: 'users.role.subject',
    message: 'the role change',
  }),
  'users.resetPassword': defineMessage({
    id: 'users.resetPassword',
    message: 'Reset password',
  }),
  'users.resetPassword.label': defineMessage({
    id: 'users.resetPassword.label',
    message: 'Reset password for {username}',
  }),
  'users.resetPassword.description': defineMessage({
    id: 'users.resetPassword.description',
    message: '{username} is signed out everywhere and signs in with this password next.',
  }),
  'users.resetPassword.submit': defineMessage({
    id: 'users.resetPassword.submit',
    message: 'Set password',
  }),
  'users.resetPassword.saved': defineMessage({
    id: 'users.resetPassword.saved',
    message: 'Password set for {username}.',
  }),
  'users.resetPassword.subject': defineMessage({
    id: 'users.resetPassword.subject',
    message: 'the new password',
  }),
  'users.resetPassword.failed': defineMessage({
    id: 'users.resetPassword.failed',
    message: 'Password not set',
  }),
  'users.remove': defineMessage({
    id: 'users.remove',
    message: 'Remove',
  }),
  'users.remove.label': defineMessage({
    id: 'users.remove.label',
    message: 'Remove {username}',
  }),
  'users.remove.question': defineMessage({
    id: 'users.remove.question',
    message: 'Remove {username}?',
  }),
  'users.remove.consequence': defineMessage({
    id: 'users.remove.consequence',
    message:
      'They are signed out at once and can no longer sign in. What they changed in the library stays.',
  }),
  'users.remove.self': defineMessage({
    id: 'users.remove.self',
    message: 'This is your own account. Removing it signs you out.',
  }),
  'users.remove.confirm': defineMessage({
    id: 'users.remove.confirm',
    message: 'Remove user',
  }),
  'users.remove.failed': defineMessage({
    id: 'users.remove.failed',
    message: 'User not removed',
  }),
  'users.remove.subject': defineMessage({
    id: 'users.remove.subject',
    message: 'the removal',
  }),
  'users.removed': defineMessage({
    id: 'users.removed',
    message: 'Removed {username}.',
  }),
  'users.lastAdmin': defineMessage({
    id: 'users.lastAdmin',
    message: 'This is the last admin. Make another account an admin first.',
  }),
  'users.duplicate': defineMessage({
    id: 'users.duplicate',
    message: 'An account with that username already exists.',
  }),
  'activity.title': defineMessage({ id: 'activity.title', message: 'Activity' }),
  'activity.indicator': defineMessage({ id: 'activity.indicator', message: 'Activity' }),
  'activity.indicator.running': defineMessage({
    id: 'activity.indicator.running',
    message: '{count, plural, one {Activity, # in progress} other {Activity, # in progress}}',
  }),
  'activity.running.title': defineMessage({ id: 'activity.running.title', message: 'In progress' }),
  'activity.running.none': defineMessage({
    id: 'activity.running.none',
    message: 'Nothing is in progress.',
  }),
  'activity.running.downloading': defineMessage({
    id: 'activity.running.downloading',
    message: 'Downloading {subject}',
  }),
  'activity.running.importWaiting': defineMessage({
    id: 'activity.running.importWaiting',
    message: '{subject} is downloaded but cannot be imported yet',
  }),
  'activity.running.searching': defineMessage({
    id: 'activity.running.searching',
    message: 'Searching for {subject}',
  }),
  'activity.removedDownload': defineMessage({
    id: 'activity.removedDownload',
    message: 'a download removed since',
  }),
  'activity.toast.failedSummary': defineMessage({
    id: 'activity.toast.failedSummary',
    message: '{count, plural, one {# download failed} other {# downloads failed}}',
  }),
  'activity.openFailed': defineMessage({
    id: 'activity.openFailed',
    message: 'Open failed downloads',
  }),
  'activity.dismissAll': defineMessage({ id: 'activity.dismissAll', message: 'Dismiss all' }),
  'activity.openTitle': defineMessage({ id: 'activity.openTitle', message: 'Open {title}' }),
  'activity.openDownload': defineMessage({ id: 'activity.openDownload', message: 'Open download' }),
  'activity.openDownloads': defineMessage({
    id: 'activity.openDownloads',
    message: 'Open Downloads',
  }),
  'activity.openHistory': defineMessage({ id: 'activity.openHistory', message: 'Open History' }),
  'activity.toast.grabbed': defineMessage({
    id: 'activity.toast.grabbed',
    message: 'Grabbed {subject}',
  }),
  'activity.toast.grabbedMany': defineMessage({
    id: 'activity.toast.grabbedMany',
    message:
      '{count, plural, one {# release grabbed for {title}} other {# releases grabbed for {title}}}',
  }),
  'activity.toast.imported': defineMessage({
    id: 'activity.toast.imported',
    message: 'Imported {subject}',
  }),
  'activity.toast.importedMany': defineMessage({
    id: 'activity.toast.importedMany',
    message:
      '{count, plural, one {# release imported for {title}} other {# releases imported for {title}}}',
  }),
  'activity.toast.failed': defineMessage({
    id: 'activity.toast.failed',
    message: 'Download failed: {subject}',
  }),
  'activity.toast.failedMany': defineMessage({
    id: 'activity.toast.failedMany',
    message:
      '{count, plural, one {# download failed for {title}} other {# downloads failed for {title}}}',
  }),
  'interface.notices': defineMessage({ id: 'interface.notices', message: 'Activity notices' }),
  'interface.notices.description': defineMessage({
    id: 'interface.notices.description',
    message:
      'Show a notice when Solarr does this in the background. Everything stays in the top bar’s activity list either way. Failed downloads always show a notice, and it stays until you dismiss it.',
  }),
  'interface.notices.grabbed': defineMessage({
    id: 'interface.notices.grabbed',
    message: 'A release is grabbed',
  }),
  'interface.notices.imported': defineMessage({
    id: 'interface.notices.imported',
    message: 'A release is imported',
  }),
  'target.aliases': defineMessage({ id: 'target.aliases', message: 'Alternative titles' }),
  'target.aliases.hint': defineMessage({
    id: 'target.aliases.hint',
    message:
      'Other names releases use for this series. Give one a season when releases name that season by its own title, as anime releases often do. Add the release season when they number it differently. List a title again to give it another season.',
  }),
  'target.aliases.count': defineMessage({
    id: 'target.aliases.count',
    message: '{count, plural, one {# title} other {# titles}}',
  }),
  'target.aliases.pending': defineMessage({
    id: 'target.aliases.pending',
    message: 'the alternative titles',
  }),
  'target.aliases.empty': defineMessage({
    id: 'target.aliases.empty',
    message: 'No alternative titles',
  }),
  'target.aliases.title': defineMessage({ id: 'target.aliases.title', message: 'Title' }),
  'target.aliases.season': defineMessage({ id: 'target.aliases.season', message: 'Season' }),
  'target.aliases.season.all': defineMessage({
    id: 'target.aliases.season.all',
    message: 'All seasons',
  }),
  'target.aliases.season.numbered': defineMessage({
    id: 'target.aliases.season.numbered',
    message: 'Season {number}',
  }),
  'target.aliases.season.invalid': defineMessage({
    id: 'target.aliases.season.invalid',
    message: 'Enter a season number, or leave it empty for all seasons',
  }),
  'target.aliases.sceneSeason': defineMessage({
    id: 'target.aliases.sceneSeason',
    message: 'Release season',
  }),
  'target.aliases.sceneSeason.same': defineMessage({
    id: 'target.aliases.sceneSeason.same',
    message: 'Same',
  }),
  'target.aliases.sceneSeason.numbered': defineMessage({
    id: 'target.aliases.sceneSeason.numbered',
    message: 'Releases say season {number}',
  }),
  'target.aliases.sceneSeason.invalid': defineMessage({
    id: 'target.aliases.sceneSeason.invalid',
    message: 'Enter a season number with a season beside it, or leave it empty',
  }),
  'target.aliases.add': defineMessage({ id: 'target.aliases.add', message: 'Add a title' }),
  'target.aliases.remove': defineMessage({ id: 'target.aliases.remove', message: 'Remove' }),
  'target.aliases.remove.named': defineMessage({
    id: 'target.aliases.remove.named',
    message: 'Remove alternative title {number}',
  }),
  'target.aliases.save': defineMessage({ id: 'target.aliases.save', message: 'Save titles' }),
  'target.aliases.removed': defineMessage({
    id: 'target.aliases.removed',
    message: 'Removed titles',
  }),
  'target.aliases.removed.hint': defineMessage({
    id: 'target.aliases.removed.hint',
    message:
      'A refresh does not add these back from the metadata provider. Restore one, then save, to use it again.',
  }),
  'target.aliases.restore': defineMessage({ id: 'target.aliases.restore', message: 'Restore' }),
  'target.aliases.restore.named': defineMessage({
    id: 'target.aliases.restore.named',
    message: 'Restore {title}',
  }),
  'target.aliases.failed': defineMessage({
    id: 'target.aliases.failed',
    message: 'The alternative titles were not saved',
  }),
  'target.aliases.subject': defineMessage({
    id: 'target.aliases.subject',
    message: 'the alternative titles',
  }),
  'target.scene': defineMessage({
    id: 'target.scene',
    message: 'Scene numbering',
  }),
  'target.scene.hint': defineMessage({
    id: 'target.scene.hint',
    message:
      "How releases number episodes where they differ from TVDB, as anime releases often do. A release named by an episode's scene numbers is matched to that episode, and searches ask for them.",
  }),
  'target.scene.count': defineMessage({
    id: 'target.scene.count',
    message: '{count, plural, one {# episode} other {# episodes}}',
  }),
  'target.scene.source.thexem': defineMessage({
    id: 'target.scene.source.thexem',
    message: 'From TheXEM',
  }),
  'target.scene.source.manual': defineMessage({
    id: 'target.scene.source.manual',
    message: 'Entered manually',
  }),
  'target.scene.source.mixed': defineMessage({
    id: 'target.scene.source.mixed',
    message: 'From TheXEM, with manual overrides',
  }),
  'target.scene.rowSource.thexem': defineMessage({
    id: 'target.scene.rowSource.thexem',
    message: 'TheXEM',
  }),
  'target.scene.rowSource.thexemEstimated': defineMessage({
    id: 'target.scene.rowSource.thexemEstimated',
    message: 'TheXEM (estimated)',
  }),
  'target.scene.rowSource.manual': defineMessage({
    id: 'target.scene.rowSource.manual',
    message: 'Manual',
  }),
  'target.scene.pending': defineMessage({
    id: 'target.scene.pending',
    message: 'the scene numbering',
  }),
  'target.scene.empty': defineMessage({
    id: 'target.scene.empty',
    message: 'Releases number every episode as TVDB does',
  }),
  'target.scene.episode': defineMessage({
    id: 'target.scene.episode',
    message: 'Episode',
  }),
  'target.scene.season': defineMessage({
    id: 'target.scene.season',
    message: 'Scene season',
  }),
  'target.scene.number': defineMessage({
    id: 'target.scene.number',
    message: 'Scene episode',
  }),
  'target.scene.absolute': defineMessage({
    id: 'target.scene.absolute',
    message: 'Scene absolute',
  }),
  'target.scene.invalid.number': defineMessage({
    id: 'target.scene.invalid.number',
    message: 'Enter whole numbers, or leave a field empty',
  }),
  'target.scene.invalid.pair': defineMessage({
    id: 'target.scene.invalid.pair',
    message: 'Enter the scene season and episode together',
  }),
  'target.scene.invalid.repeated': defineMessage({
    id: 'target.scene.invalid.repeated',
    message: 'Another row already numbers this episode',
  }),
  'target.scene.read.pair': defineMessage({
    id: 'target.scene.read.pair',
    message: 'season {season} episode {number}',
  }),
  'target.scene.read.absolute': defineMessage({
    id: 'target.scene.read.absolute',
    message: 'absolute {number}',
  }),
  'target.scene.add': defineMessage({
    id: 'target.scene.add',
    message: 'Add an episode',
  }),
  'target.scene.remove': defineMessage({
    id: 'target.scene.remove',
    message: 'Remove',
  }),
  'target.scene.remove.named': defineMessage({
    id: 'target.scene.remove.named',
    message: 'Remove the scene numbering of {episode}',
  }),
  'target.scene.save': defineMessage({
    id: 'target.scene.save',
    message: 'Save scene numbering',
  }),
  'target.scene.failed': defineMessage({
    id: 'target.scene.failed',
    message: 'The scene numbering was not saved',
  }),
  'target.scene.subject': defineMessage({
    id: 'target.scene.subject',
    message: 'the scene numbering',
  }),
  'target.aliases.shared': defineMessage({
    id: 'target.aliases.shared',
    message:
      'Also a title of {series}, so a season pack named only by this title is matched to none of them. Such packs match here once no other series uses the title.',
  }),

  // Requester pages
  'requests.kind.switch.movie': defineMessage({
    id: 'requests.kind.switch.movie',
    message: 'Movies',
  }),
  'requests.kind.switch.series': defineMessage({
    id: 'requests.kind.switch.series',
    message: 'TV',
  }),
  'requests.kind.switch.audiobook': defineMessage({
    id: 'requests.kind.switch.audiobook',
    message: 'Audiobooks',
  }),
  'requests.kind.word.movie': defineMessage({
    id: 'requests.kind.word.movie',
    message: 'Movie',
  }),
  'requests.kind.word.series': defineMessage({
    id: 'requests.kind.word.series',
    message: 'TV',
  }),
  'requests.kind.word.audiobook': defineMessage({
    id: 'requests.kind.word.audiobook',
    message: 'Audiobook',
  }),
  'requests.kind.label': defineMessage({
    id: 'requests.kind.label',
    message: 'Media type',
  }),
  'requests.notSetUp': defineMessage({
    id: 'requests.notSetUp',
    message: '{kind} requests are not set up yet. Ask your admin.',
  }),
  'requests.noneAllowed': defineMessage({
    id: 'requests.noneAllowed',
    message: 'Your admin has not switched on any requests for you.',
  }),
  'requests.kindNotAllowed': defineMessage({
    id: 'requests.kindNotAllowed',
    message: '{kind} requests are not enabled for your account.',
  }),
  'requests.search.label': defineMessage({
    id: 'requests.search.label',
    message: 'Search',
  }),
  'requests.search.placeholder': defineMessage({
    id: 'requests.search.placeholder',
    message: 'Search for a title…',
  }),
  'requests.search.placeholder.movie': defineMessage({
    id: 'requests.search.placeholder.movie',
    message: 'Search movies…',
  }),
  'requests.search.placeholder.series': defineMessage({
    id: 'requests.search.placeholder.series',
    message: 'Search TV shows…',
  }),
  'requests.search.placeholder.audiobook': defineMessage({
    id: 'requests.search.placeholder.audiobook',
    message: 'Search audiobooks…',
  }),
  'requests.search.submit': defineMessage({
    id: 'requests.search.submit',
    message: 'Search',
  }),
  'requests.search.pending': defineMessage({
    id: 'requests.search.pending',
    message: 'search results',
  }),
  'requests.search.empty': defineMessage({
    id: 'requests.search.empty',
    message: 'No titles matched “{term}”.',
  }),
  'requests.search.clear': defineMessage({
    id: 'requests.search.clear',
    message: 'Clear search',
  }),
  'requests.search.back': defineMessage({
    id: 'requests.search.back',
    message: 'Back to discovery',
  }),
  'requests.search.count': defineMessage({
    id: 'requests.search.count',
    message: '{count, plural, one {# result} other {# results}}',
  }),
  'requests.remaining.movie': defineMessage({
    id: 'requests.remaining.movie',
    message: '{left} of {limit} {limit, plural, one {movie} other {movies}} left this week',
  }),
  'requests.remaining.series': defineMessage({
    id: 'requests.remaining.series',
    message: '{left} of {limit} {limit, plural, one {season} other {seasons}} left this week',
  }),
  'requests.remaining.audiobook': defineMessage({
    id: 'requests.remaining.audiobook',
    message: '{left} of {limit} {limit, plural, one {audiobook} other {audiobooks}} left this week',
  }),
  'requests.remaining.other': defineMessage({
    id: 'requests.remaining.other',
    message: '{left} of {limit} {limit, plural, one {request} other {requests}} left this week',
  }),
  'requests.remaining.unlimited': defineMessage({
    id: 'requests.remaining.unlimited',
    message: 'No weekly limit',
  }),
  'requests.list.title': defineMessage({
    id: 'requests.list.title',
    message: 'My requests',
  }),
  'requests.list.pending': defineMessage({
    id: 'requests.list.pending',
    message: 'your requests',
  }),
  'requests.list.empty': defineMessage({
    id: 'requests.list.empty',
    message: 'You have not requested anything yet.',
  }),
  'requests.list.caption': defineMessage({
    id: 'requests.list.caption',
    message: 'Your requested titles and their current status',
  }),
  'requests.list.by': defineMessage({
    id: 'requests.list.by',
    message: 'Asked for by {name}',
  }),
  'requests.list.column.requested': defineMessage({
    id: 'requests.list.column.requested',
    message: 'Requested',
  }),
  'requests.status.available': defineMessage({
    id: 'requests.status.available',
    message: 'Available',
  }),
  'requests.status.availableSoFar': defineMessage({
    id: 'requests.status.availableSoFar',
    message: 'Available so far',
  }),
  'requests.status.onHold': defineMessage({
    id: 'requests.status.onHold',
    message: 'On hold · Ask your admin.',
  }),
  'requests.status.downloading': defineMessage({
    id: 'requests.status.downloading',
    message: 'Downloading',
  }),
  'requests.status.searching': defineMessage({
    id: 'requests.status.searching',
    message: 'Searching',
  }),
  'requests.status.partlyAvailable': defineMessage({
    id: 'requests.status.partlyAvailable',
    message: 'Partly available',
  }),
  'requests.status.notOutYet': defineMessage({
    id: 'requests.status.notOutYet',
    message: 'Not out yet',
  }),
  'requests.status.notOutYetDated': defineMessage({
    id: 'requests.status.notOutYetDated',
    message: 'Not out yet · {date}',
  }),
  'requests.status.notFoundYet': defineMessage({
    id: 'requests.status.notFoundYet',
    message: 'Not found yet',
  }),
  'requests.status.removed': defineMessage({
    id: 'requests.status.removed',
    message: 'Removed',
  }),
  'requests.status.episodes': defineMessage({
    id: 'requests.status.episodes',
    message: '{files} of {items} {items, plural, one {episode} other {episodes}}',
  }),
  'requests.available.cantFind': defineMessage({
    id: 'requests.available.cantFind',
    message: "Can't find it? Ask your admin.",
  }),
  'requests.title.back': defineMessage({
    id: 'requests.title.back',
    message: 'Back to discovery',
  }),
  'requests.title.pending': defineMessage({
    id: 'requests.title.pending',
    message: 'title details',
  }),
  'requests.title.notFound': defineMessage({
    id: 'requests.title.notFound',
    message: 'This title could not be found.',
  }),
  'requests.title.seasons': defineMessage({
    id: 'requests.title.seasons',
    message: 'Seasons',
  }),
  'requests.title.request.movie': defineMessage({
    id: 'requests.title.request.movie',
    message: 'Request movie',
  }),
  'requests.title.request.audiobook': defineMessage({
    id: 'requests.title.request.audiobook',
    message: 'Request audiobook',
  }),
  'requests.title.request.other': defineMessage({
    id: 'requests.title.request.other',
    message: 'Request',
  }),
  'requests.title.request.seasons.count': defineMessage({
    id: 'requests.title.request.seasons.count',
    message: '{count, plural, one {Request # season} other {Request # seasons}}',
  }),
  'requests.title.overLimit': defineMessage({
    id: 'requests.title.overLimit',
    message: 'You only have {left, plural, one {# season} other {# seasons}} left this week.',
  }),
  'requests.title.noneLeft': defineMessage({
    id: 'requests.title.noneLeft',
    message: 'You have no requests left this week.',
  }),
  'requests.title.requested.whole': defineMessage({
    id: 'requests.title.requested.whole',
    message: 'Requested {title}.',
  }),
  'requests.title.requested.seasons': defineMessage({
    id: 'requests.title.requested.seasons',
    message:
      '{count, plural, one {Requested # season of {title}.} other {Requested # seasons of {title}.}}',
  }),
  'requests.refusal.title': defineMessage({
    id: 'requests.refusal.title',
    message: 'Not requested',
  }),
  'requests.refusal.generic': defineMessage({
    id: 'requests.refusal.generic',
    message: 'This could not be requested. Ask your admin.',
  }),
  'requests.refusal.alreadyAvailable': defineMessage({
    id: 'requests.refusal.alreadyAvailable',
    message: 'This is already available.',
  }),
  'requests.refusal.alreadyAvailableSeveral': defineMessage({
    id: 'requests.refusal.alreadyAvailableSeveral',
    message: 'This is already available. Nothing was requested.',
  }),
  'requests.refusal.limitReached': defineMessage({
    id: 'requests.refusal.limitReached',
    message: 'This is over your weekly limit.',
  }),
  'requests.refusal.limitReachedWithLeft': defineMessage({
    id: 'requests.refusal.limitReachedWithLeft',
    message: 'This is over your weekly limit — {left} left this week.',
  }),
  'requests.refusal.limitReachedNoneLeft': defineMessage({
    id: 'requests.refusal.limitReachedNoneLeft',
    message: 'This is over your weekly limit — none left this week.',
  }),
  'requests.sourceUnavailable': defineMessage({
    id: 'requests.sourceUnavailable',
    message: 'The metadata source is unavailable right now. Try again later.',
  }),
  'requests.status.onHoldShort': defineMessage({
    id: 'requests.status.onHoldShort',
    message: 'On hold',
  }),
  'requests.status.requested': defineMessage({
    id: 'requests.status.requested',
    message: 'Requested',
  }),
  'requests.rating': defineMessage({
    id: 'requests.rating',
    message: 'Rated {rating}',
  }),
  'requests.inspect.trailer': defineMessage({
    id: 'requests.inspect.trailer',
    message: 'Watch trailer',
  }),
  'requests.inspect.notRequestable': defineMessage({
    id: 'requests.inspect.notRequestable',
    message: "Can't be requested yet",
  }),
  'requests.inspect.chooseSeasons': defineMessage({
    id: 'requests.inspect.chooseSeasons',
    message: 'Choose seasons',
  }),
  'requests.inspect.requestPart': defineMessage({
    id: 'requests.inspect.requestPart',
    message: 'Request {part}',
  }),
  'requests.inspect.fullPage.series': defineMessage({
    id: 'requests.inspect.fullPage.series',
    message: 'Full page & episode guide',
  }),
  'requests.inspect.fullPage.movie': defineMessage({
    id: 'requests.inspect.fullPage.movie',
    message: 'Full page & release dates',
  }),
  'requests.inspect.fullPage.other': defineMessage({
    id: 'requests.inspect.fullPage.other',
    message: 'Full details',
  }),
  'requests.inspect.fullPage.seriesShort': defineMessage({
    id: 'requests.inspect.fullPage.seriesShort',
    message: 'Episodes & info',
  }),
  'requests.trailer.title': defineMessage({
    id: 'requests.trailer.title',
    message: 'Trailer: {title}',
  }),
  'requests.trailer.privacy': defineMessage({
    id: 'requests.trailer.privacy',
    message: 'Playing loads the video from youtube-nocookie.com.',
  }),
  'requests.trailer.play': defineMessage({
    id: 'requests.trailer.play',
    message: 'Play trailer',
  }),
  'requests.trailer.openExternal': defineMessage({
    id: 'requests.trailer.openExternal',
    message: 'Open on YouTube',
  }),
  'requests.discover.title': defineMessage({
    id: 'requests.discover.title',
    message: 'Discover',
  }),
  'requests.kind.all': defineMessage({
    id: 'requests.kind.all',
    message: 'All',
  }),
  'requests.notSetUp.none': defineMessage({
    id: 'requests.notSetUp.none',
    message: 'Requests are not set up yet. Ask your admin.',
  }),
  'requests.quota.kind': defineMessage({
    id: 'requests.quota.kind',
    message: '{kind} {left}/{limit}',
  }),
  'requests.quota.unlimited': defineMessage({
    id: 'requests.quota.unlimited',
    message: '{kind} no limit',
  }),
  'requests.quota.week': defineMessage({
    id: 'requests.quota.week',
    message: 'left',
  }),
  'requests.mine.button': defineMessage({
    id: 'requests.mine.button',
    message: 'My requests · {count}',
  }),
  'requests.mine.full': defineMessage({
    id: 'requests.mine.full',
    message: 'Show full list',
  }),
  'requests.mine.short': defineMessage({
    id: 'requests.mine.short',
    message: 'Show short list',
  }),
  'requests.feed.label': defineMessage({
    id: 'requests.feed.label',
    message: 'Feed',
  }),
  'requests.feed.trending': defineMessage({
    id: 'requests.feed.trending',
    message: 'Trending',
  }),
  'requests.feed.popular': defineMessage({
    id: 'requests.feed.popular',
    message: 'Popular',
  }),
  'requests.feed.upcoming': defineMessage({
    id: 'requests.feed.upcoming',
    message: 'Coming soon',
  }),
  'requests.feed.top_rated': defineMessage({
    id: 'requests.feed.top_rated',
    message: 'Top rated',
  }),
  'requests.feed.pending': defineMessage({
    id: 'requests.feed.pending',
    message: 'titles',
  }),
  'requests.feed.loadMore': defineMessage({
    id: 'requests.feed.loadMore',
    message: 'Load more',
  }),
  'requests.feed.end': defineMessage({
    id: 'requests.feed.end',
    message: 'That is everything in this list.',
  }),
  'requests.feed.empty': defineMessage({
    id: 'requests.feed.empty',
    message: 'Nothing here right now.',
  }),
  'requests.feed.hideAvailable': defineMessage({
    id: 'requests.feed.hideAvailable',
    message: 'Hide available',
  }),
  'requests.feed.allHidden': defineMessage({
    id: 'requests.feed.allHidden',
    message: 'Everything loaded so far is already available.',
  }),
  'requests.search.allHidden': defineMessage({
    id: 'requests.search.allHidden',
    message: 'Every result is already available.',
  }),
  'requests.feed.showAvailable': defineMessage({
    id: 'requests.feed.showAvailable',
    message: 'Show available titles',
  }),
  'requests.feed.searchOnly': defineMessage({
    id: 'requests.feed.searchOnly',
    message: 'Search to find a title',
  }),
  'requests.feed.searchOnly.detail': defineMessage({
    id: 'requests.feed.searchOnly.detail',
    message: 'There is no list to browse here.',
  }),
  'requests.feed.unsupported': defineMessage({
    id: 'requests.feed.unsupported',
    message: '{kinds} can only be searched.',
  }),
  'requests.feed.unavailable': defineMessage({
    id: 'requests.feed.unavailable',
    message: '{kinds} did not load.',
  }),
  'requests.feed.swipeHint': defineMessage({
    id: 'requests.feed.swipeHint',
    message: 'Swipe left for {feed}',
  }),
  'requests.filters.title': defineMessage({
    id: 'requests.filters.title',
    message: 'Filters',
  }),
  'requests.filters.active': defineMessage({
    id: 'requests.filters.active',
    message: 'active',
  }),
  'requests.filters.done': defineMessage({
    id: 'requests.filters.done',
    message: 'Done',
  }),
  'requests.spotlight.title': defineMessage({
    id: 'requests.spotlight.title',
    message: 'Spotlight',
  }),
  'requests.spotlight.inspect': defineMessage({
    id: 'requests.spotlight.inspect',
    message: 'Request',
  }),
  'requests.spotlight.details': defineMessage({
    id: 'requests.spotlight.details',
    message: 'View details',
  }),
  'requests.spotlight.previous': defineMessage({
    id: 'requests.spotlight.previous',
    message: 'Previous',
  }),
  'requests.spotlight.next': defineMessage({
    id: 'requests.spotlight.next',
    message: 'Next',
  }),
  'requests.spotlight.show': defineMessage({
    id: 'requests.spotlight.show',
    message: 'Show {title}',
  }),
  'requests.spotlight.pause': defineMessage({
    id: 'requests.spotlight.pause',
    message: 'Pause spotlight rotation',
  }),
  'requests.spotlight.play': defineMessage({
    id: 'requests.spotlight.play',
    message: 'Resume spotlight rotation',
  }),
  'requests.spotlight.announced': defineMessage({
    id: 'requests.spotlight.announced',
    message: '{feed}: {title}',
  }),
  'requests.inspect.noParts': defineMessage({
    id: 'requests.inspect.noParts',
    message: 'No seasons to request yet.',
  }),
  'requests.title.backToResults': defineMessage({
    id: 'requests.title.backToResults',
    message: 'Back to results',
  }),
  'requests.title.by': defineMessage({ id: 'requests.title.by', message: 'By {names}' }),
  'requests.title.byLabel': defineMessage({ id: 'requests.title.byLabel', message: 'By' }),
  'requests.backTo': defineMessage({ id: 'requests.backTo', message: 'Back to {name}' }),
  'requests.strip.previous': defineMessage({
    id: 'requests.strip.previous',
    message: 'Previous in {section}',
  }),
  'requests.strip.next': defineMessage({
    id: 'requests.strip.next',
    message: 'Next in {section}',
  }),
  'requests.links.audible': defineMessage({ id: 'requests.links.audible', message: 'Audible' }),
  'requests.links.imdb': defineMessage({ id: 'requests.links.imdb', message: 'IMDb' }),
  'requests.links.tmdb': defineMessage({ id: 'requests.links.tmdb', message: 'TMDB' }),
  'requests.links.tvdb': defineMessage({ id: 'requests.links.tvdb', message: 'TheTVDB' }),
  'requests.links.tvmaze': defineMessage({ id: 'requests.links.tvmaze', message: 'TVmaze' }),
  'requests.links.website': defineMessage({
    id: 'requests.links.website',
    message: 'Official website',
  }),
  'requests.explore.castAndCrew': defineMessage({
    id: 'requests.explore.castAndCrew',
    message: 'Cast & crew',
  }),
  'requests.explore.castStripLabel': defineMessage({
    id: 'requests.explore.castStripLabel',
    message: 'Cast',
  }),
  'requests.explore.collectionStripLabel': defineMessage({
    id: 'requests.explore.collectionStripLabel',
    message: 'Entries in {title}',
  }),
  'requests.explore.moreLikeThis': defineMessage({
    id: 'requests.explore.moreLikeThis',
    message: 'More like this',
  }),
  'requests.explore.relatedSwitch': defineMessage({
    id: 'requests.explore.relatedSwitch',
    message: 'Related titles source',
  }),
  'requests.explore.recommended': defineMessage({
    id: 'requests.explore.recommended',
    message: 'Recommended',
  }),
  'requests.explore.similar': defineMessage({ id: 'requests.explore.similar', message: 'Similar' }),
  'requests.explore.viewing': defineMessage({ id: 'requests.explore.viewing', message: 'Viewing' }),
  'requests.explore.failed': defineMessage({
    id: 'requests.explore.failed',
    message: 'Could not load extra details',
  }),
  'requests.details.title': defineMessage({ id: 'requests.details.title', message: 'Details' }),
  'requests.details.tagline': defineMessage({ id: 'requests.details.tagline', message: 'Tagline' }),
  'requests.details.originalTitle': defineMessage({
    id: 'requests.details.originalTitle',
    message: 'Original title',
  }),
  'requests.details.language': defineMessage({
    id: 'requests.details.language',
    message: 'Language',
  }),
  'requests.details.country': defineMessage({ id: 'requests.details.country', message: 'Country' }),
  'requests.details.budget': defineMessage({ id: 'requests.details.budget', message: 'Budget' }),
  'requests.details.revenue': defineMessage({
    id: 'requests.details.revenue',
    message: 'Box office',
  }),
  'requests.details.links': defineMessage({ id: 'requests.details.links', message: 'Links' }),
  'requests.person.pending': defineMessage({
    id: 'requests.person.pending',
    message: 'person details',
  }),
  'requests.person.born': defineMessage({ id: 'requests.person.born', message: 'Born {date}' }),
  'requests.person.died': defineMessage({ id: 'requests.person.died', message: 'Died {date}' }),
  'requests.person.showBio': defineMessage({
    id: 'requests.person.showBio',
    message: 'Show full biography',
  }),
  'requests.person.hideBio': defineMessage({
    id: 'requests.person.hideBio',
    message: 'Show less',
  }),
  'requests.person.credits': defineMessage({
    id: 'requests.person.credits',
    message: 'Credits ({count})',
  }),
  'requests.person.department': defineMessage({
    id: 'requests.person.department',
    message: 'Role filter',
  }),
  'requests.person.cast': defineMessage({ id: 'requests.person.cast', message: 'Cast' }),
  'requests.person.crew': defineMessage({ id: 'requests.person.crew', message: 'Crew' }),
  'requests.person.sort': defineMessage({ id: 'requests.person.sort', message: 'Sort credits' }),
  'requests.person.sort.popular': defineMessage({
    id: 'requests.person.sort.popular',
    message: 'Popular',
  }),
  'requests.person.sort.newest': defineMessage({
    id: 'requests.person.sort.newest',
    message: 'Newest',
  }),
  'requests.person.sort.rating': defineMessage({
    id: 'requests.person.sort.rating',
    message: 'Rating',
  }),
  'requests.person.noCredits': defineMessage({
    id: 'requests.person.noCredits',
    message: 'No matching credits.',
  }),
  'requests.title.votes': defineMessage({
    id: 'requests.title.votes',
    message: '{count, plural, one {# vote} other {# votes}}',
  }),
  'requests.title.collection': defineMessage({
    id: 'requests.title.collection',
    message: 'Part of {title}',
  }),
  'requests.title.selectMissing': defineMessage({
    id: 'requests.title.selectMissing',
    message: 'Select all missing',
  }),
  'requests.title.clearSelection': defineMessage({
    id: 'requests.title.clearSelection',
    message: 'Clear selection',
  }),
  'requests.title.onlyLeft': defineMessage({
    id: 'requests.title.onlyLeft',
    message: '{left, plural, =0 {None left this week.} other {Only # left this week.}}',
  }),
  'requests.title.include': defineMessage({
    id: 'requests.title.include',
    message: 'Include {part} in request',
  }),
  'requests.title.included': defineMessage({
    id: 'requests.title.included',
    message: 'Selected to request',
  }),
  'requests.runtime.hours': defineMessage({ id: 'requests.runtime.hours', message: '{hours}h' }),
  'requests.runtime.hoursMinutes': defineMessage({
    id: 'requests.runtime.hoursMinutes',
    message: '{hours}h {minutes}m',
  }),
  'requests.guide.pending': defineMessage({ id: 'requests.guide.pending', message: 'episodes' }),
  'requests.guide.empty': defineMessage({
    id: 'requests.guide.empty',
    message: 'No episodes listed yet.',
  }),
  'requests.guide.untitled': defineMessage({
    id: 'requests.guide.untitled',
    message: 'Episode {number}',
  }),
  'requests.release.title': defineMessage({
    id: 'requests.release.title',
    message: 'Release dates',
  }),
  'requests.release.theatrical': defineMessage({
    id: 'requests.release.theatrical',
    message: 'Theatrical',
  }),
  'requests.release.digital': defineMessage({ id: 'requests.release.digital', message: 'Digital' }),
  'requests.release.physical': defineMessage({
    id: 'requests.release.physical',
    message: 'Physical',
  }),
  'requests.release.upcoming': defineMessage({
    id: 'requests.release.upcoming',
    message: 'Upcoming',
  }),
  'requests.edition.title': defineMessage({
    id: 'requests.edition.title',
    message: 'About this edition',
  }),
  'requests.edition.narrators': defineMessage({
    id: 'requests.edition.narrators',
    message: 'Narrated by',
  }),
  'requests.edition.publisher': defineMessage({
    id: 'requests.edition.publisher',
    message: 'Publisher',
  }),
  'requests.edition.recording': defineMessage({
    id: 'requests.edition.recording',
    message: 'Recording',
  }),
  'requests.edition.length': defineMessage({ id: 'requests.edition.length', message: 'Length' }),
  'requests.edition.series': defineMessage({ id: 'requests.edition.series', message: 'Series' }),
  'requests.edition.position': defineMessage({
    id: 'requests.edition.position',
    message: '{title}, book\u00a0{position}',
  }),
  'requests.calendar.notAvailable': defineMessage({
    id: 'requests.calendar.notAvailable',
    message: 'Not available yet',
  }),
  'requests.calendar.legend.available': defineMessage({
    id: 'requests.calendar.legend.available',
    message: 'Ready to watch or listen.',
  }),
  'requests.calendar.legend.upcoming': defineMessage({
    id: 'requests.calendar.legend.upcoming',
    message: 'Coming up on a future date.',
  }),
  'requests.calendar.legend.notAvailable': defineMessage({
    id: 'requests.calendar.legend.notAvailable',
    message: 'Released, not available yet.',
  }),
  'requests.calendar.empty': defineMessage({
    id: 'requests.calendar.empty',
    message: 'No dates for your requests in this window.',
  }),
  'role.summary.canSee': defineMessage({
    id: 'role.summary.canSee',
    message: 'They can see',
  }),
  'role.summary.cantSee': defineMessage({
    id: 'role.summary.cantSee',
    message: "They can't see",
  }),
  'role.admin.canSee': defineMessage({
    id: 'role.admin.canSee',
    message: "everything, including settings, accounts and everyone's requests",
  }),
  'role.editor.canSee': defineMessage({
    id: 'role.editor.canSee',
    message:
      'the library, wanted list, calendar, downloads, history, blocklist and system status, and can add, search, import and edit titles',
  }),
  'role.editor.cantSee': defineMessage({
    id: 'role.editor.cantSee',
    message: "settings, accounts or other people's requests",
  }),
  'role.viewer.canSee': defineMessage({
    id: 'role.viewer.canSee',
    message: 'the library, wanted list, calendar, downloads, history, blocklist and system status',
  }),
  'role.viewer.cantSee': defineMessage({
    id: 'role.viewer.cantSee',
    message:
      "settings, accounts, other people's requests, or any button that adds, edits or removes titles",
  }),
  'role.requester.canSee': defineMessage({
    id: 'role.requester.canSee',
    message: 'their own requests and dates, and whether a title they look up is available',
  }),
  'role.requester.cantSee': defineMessage({
    id: 'role.requester.cantSee',
    message:
      "your library as a list, folders, files, downloads, settings or other people's requests",
  }),
  'users.requests.column.canRequest': defineMessage({
    id: 'users.requests.column.canRequest',
    message: 'Can request',
  }),
  'users.requests.column.limit': defineMessage({
    id: 'users.requests.column.limit',
    message: 'Limit',
  }),
  'users.requests.noLimit': defineMessage({
    id: 'users.requests.noLimit',
    message: 'No limit',
  }),
  'users.requests.noLimit.label': defineMessage({
    id: 'users.requests.noLimit.label',
    message: 'No limit for {kind}',
  }),
  'users.requests.limit.label': defineMessage({
    id: 'users.requests.limit.label',
    message: 'Weekly limit for {kind}',
  }),
  'users.requests.limit.seasonsLabel': defineMessage({
    id: 'users.requests.limit.seasonsLabel',
    message: 'Seasons a week for {kind}',
  }),
  'users.requests.limit.invalid': defineMessage({
    id: 'users.requests.limit.invalid',
    message: 'Enter a whole number from 1 to {max}, or tick No limit.',
  }),
  'users.requests.pending': defineMessage({
    id: 'users.requests.pending',
    message: 'Media types a Requester can be given',
  }),
  'users.requests.unit.perWeek': defineMessage({
    id: 'users.requests.unit.perWeek',
    message: 'a week',
  }),
  'users.requests.unit.seasonsPerWeek': defineMessage({
    id: 'users.requests.unit.seasonsPerWeek',
    message: '{count, plural, one {season a week} other {seasons a week}}',
  }),
  'users.requests.setupNeeded': defineMessage({
    id: 'users.requests.setupNeeded',
    message: 'Not set up yet: {kinds}. Choose a folder and profile in',
  }),
  'users.requests.setupLink': defineMessage({
    id: 'users.requests.setupLink',
    message: 'Settings → Household → Requests',
  }),
  'users.column.requests': defineMessage({
    id: 'users.column.requests',
    message: 'Request limits',
  }),
  'users.requests.notApplicable': defineMessage({
    id: 'users.requests.notApplicable',
    message: 'Not applicable',
  }),
  'users.requests.mode.default': defineMessage({
    id: 'users.requests.mode.default',
    message: 'Default',
  }),
  'users.requests.mode.custom': defineMessage({
    id: 'users.requests.mode.custom',
    message: 'Custom',
  }),
  'users.requests.useDefault': defineMessage({
    id: 'users.requests.useDefault',
    message: 'Use host default',
  }),
  'users.requests.useDefault.label': defineMessage({
    id: 'users.requests.useDefault.label',
    message: 'Use host default for {kind}',
  }),
  'users.requests.inheritingHint': defineMessage({
    id: 'users.requests.inheritingHint',
    message: 'Inherits host default ({value}).',
  }),
  'users.requests.allowed.label': defineMessage({
    id: 'users.requests.allowed.label',
    message: 'Allow {kind} requests',
  }),
  'users.requests.resetAll': defineMessage({
    id: 'users.requests.resetAll',
    message: 'Reset all to defaults',
  }),
  'users.requests.summary.off': defineMessage({
    id: 'users.requests.summary.off',
    message: '{kind} off',
  }),
  'users.requests.summary.unlimited': defineMessage({
    id: 'users.requests.summary.unlimited',
    message: '{kind} unlimited',
  }),
  'users.requests.summary.perWeek': defineMessage({
    id: 'users.requests.summary.perWeek',
    message: '{kind} {count}/wk',
  }),
  'users.requests.summary.seasonsPerWeek': defineMessage({
    id: 'users.requests.summary.seasonsPerWeek',
    message: '{kind} {count, plural, one {# season/wk} other {# seasons/wk}}',
  }),
  'users.selection.title': defineMessage({
    id: 'users.selection.title',
    message: 'Act on selected Requesters',
  }),
  'users.selection.count': defineMessage({
    id: 'users.selection.count',
    message: '{count, plural, one {# Requester selected} other {# Requesters selected}}',
  }),
  'users.selection.clear': defineMessage({
    id: 'users.selection.clear',
    message: 'Clear selection',
  }),
  'users.selection.select': defineMessage({
    id: 'users.selection.select',
    message: 'Select {username}',
  }),
  'users.selection.selectAll': defineMessage({
    id: 'users.selection.selectAll',
    message: 'Select all Requesters',
  }),
  'users.bulk.action': defineMessage({
    id: 'users.bulk.action',
    message: 'Set limits…',
  }),
  'users.bulk.title': defineMessage({
    id: 'users.bulk.title',
    message: 'Edit request limits',
  }),
  'users.bulk.description': defineMessage({
    id: 'users.bulk.description',
    message:
      '{count, plural, one {Apply allowance changes to # selected Requester. Leave a media type unchanged to keep each person’s current setting.} other {Apply allowance changes to # selected Requesters. Leave a media type unchanged to keep each person’s current setting.}}',
  }),
  'users.bulk.mode.unchanged': defineMessage({
    id: 'users.bulk.mode.unchanged',
    message: 'Keep existing',
  }),
  'users.bulk.mode.default': defineMessage({
    id: 'users.bulk.mode.default',
    message: 'Use host default',
  }),
  'users.bulk.mode.custom': defineMessage({
    id: 'users.bulk.mode.custom',
    message: 'Set custom limit',
  }),
  'users.bulk.kindAction.label': defineMessage({
    id: 'users.bulk.kindAction.label',
    message: 'Change for {kind}',
  }),
  'users.bulk.submit': defineMessage({
    id: 'users.bulk.submit',
    message: '{count, plural, one {Update # Requester} other {Update # Requesters}}',
  }),
  'users.bulk.saved': defineMessage({
    id: 'users.bulk.saved',
    message:
      '{count, plural, one {Updated limits for # Requester.} other {Updated limits for # Requesters.}}',
  }),
  'users.bulk.failed': defineMessage({
    id: 'users.bulk.failed',
    message: 'Could not update request limits',
  }),
  'users.bulk.subject': defineMessage({
    id: 'users.bulk.subject',
    message: 'the bulk request limit update',
  }),
  'users.bulk.reset.action': defineMessage({
    id: 'users.bulk.reset.action',
    message: 'Reset to host defaults',
  }),
  'users.bulk.reset.question': defineMessage({
    id: 'users.bulk.reset.question',
    message:
      '{count, plural, one {Reset # Requester to host defaults?} other {Reset # Requesters to host defaults?}}',
  }),
  'users.bulk.reset.description': defineMessage({
    id: 'users.bulk.reset.description',
    message:
      'Clears every per-user override (including disabled media types) so these Requesters inherit live host defaults going forward.',
  }),
  'users.bulk.reset.confirm': defineMessage({
    id: 'users.bulk.reset.confirm',
    message: '{count, plural, one {Reset # Requester} other {Reset # Requesters}}',
  }),
  'users.bulk.reset.saved': defineMessage({
    id: 'users.bulk.reset.saved',
    message:
      '{count, plural, one {Reset # Requester to host defaults.} other {Reset # Requesters to host defaults.}}',
  }),
  'users.bulk.reset.failed': defineMessage({
    id: 'users.bulk.reset.failed',
    message: 'Could not reset request limits',
  }),
  'users.bulk.reset.subject': defineMessage({
    id: 'users.bulk.reset.subject',
    message: 'resetting request limits',
  }),
  'requests.defaultLimits.title': defineMessage({
    id: 'requests.defaultLimits.title',
    message: 'Default request limits',
  }),
  'requests.defaultLimits.description': defineMessage({
    id: 'requests.defaultLimits.description',
    message:
      'Starting weekly allowances inherited by Requesters (including automatic media-server accounts) unless overridden per user.',
  }),
  'requests.defaultLimits.pending': defineMessage({
    id: 'requests.defaultLimits.pending',
    message: 'default request limits',
  }),
  'requests.defaultLimits.save': defineMessage({
    id: 'requests.defaultLimits.save',
    message: 'Save defaults',
  }),
  'requests.defaultLimits.saved': defineMessage({
    id: 'requests.defaultLimits.saved',
    message: 'Saved default request limits.',
  }),
  'requests.defaultLimits.save.failed': defineMessage({
    id: 'requests.defaultLimits.save.failed',
    message: 'Default request limits not saved',
  }),
  'requests.defaultLimits.save.subject': defineMessage({
    id: 'requests.defaultLimits.save.subject',
    message: 'default request limits',
  }),
  'requests.defaultLimits.summaryAllInheriting': defineMessage({
    id: 'requests.defaultLimits.summaryAllInheriting',
    message:
      '{count, plural, one {Applies to # Requester using host defaults.} other {Applies to all # Requesters using host defaults.}}',
  }),
  'requests.defaultLimits.summaryWithCustom': defineMessage({
    id: 'requests.defaultLimits.summaryWithCustom',
    message:
      '{inheriting, plural, one {# Requester uses host defaults} other {# Requesters use host defaults}} · {custom, plural, one {# has custom limits.} other {# have custom limits.}}',
  }),
  'requests.defaultLimits.manageUsers': defineMessage({
    id: 'requests.defaultLimits.manageUsers',
    message: 'Manage in Users',
  }),
  'users.requests.edit': defineMessage({
    id: 'users.requests.edit',
    message: 'Edit requests',
  }),
  'users.requests.editTitle': defineMessage({
    id: 'users.requests.editTitle',
    message: 'Request limits for {username}',
  }),
  'users.requests.editSubmit': defineMessage({
    id: 'users.requests.editSubmit',
    message: 'Save',
  }),
  'users.requests.makeTitle': defineMessage({
    id: 'users.requests.makeTitle',
    message: 'Make {username} a Requester',
  }),
  'users.requests.makeSubmit': defineMessage({
    id: 'users.requests.makeSubmit',
    message: 'Make Requester',
  }),
  'users.requests.signsOut': defineMessage({
    id: 'users.requests.signsOut',
    message: 'Changing {username} to Requester signs them out of every session.',
  }),
  'users.requests.makeSelfTitle': defineMessage({
    id: 'users.requests.makeSelfTitle',
    message: 'Make yourself a Requester',
  }),
  'users.requests.signsSelfOut': defineMessage({
    id: 'users.requests.signsSelfOut',
    message:
      'This signs you out. Signed in again, you can only request titles and follow your requests.',
  }),
  'users.requests.failed': defineMessage({
    id: 'users.requests.failed',
    message: 'Request limits not saved for {username}',
  }),
  'users.requests.subject': defineMessage({
    id: 'users.requests.subject',
    message: 'the request limits',
  }),
  'users.requests.saved': defineMessage({
    id: 'users.requests.saved',
    message: 'Saved request limits for {username}.',
  }),
  'requests.beta.label': defineMessage({
    id: 'requests.beta.label',
    message: 'Household requests',
  }),
  'requests.beta.hint': defineMessage({
    id: 'requests.beta.hint',
    message:
      'Controls Requester accounts, automatic external Requester sign-in, and weekly limits. Linked external Editors and Viewers keep signing in; Admins, Editors, and Viewers can always use Discover.',
  }),
  'requests.off': defineMessage({
    id: 'requests.off',
    message: 'Requests are switched off. Ask your admin.',
  }),
  'requests.defaults.title': defineMessage({
    id: 'requests.defaults.title',
    message: 'Default add destinations',
  }),
  'requests.defaults.description': defineMessage({
    id: 'requests.defaults.description',
    message:
      'Root folder and quality profile used for each enabled media type when adding from Discover or fulfilling requests. Both must be set before Requesters can ask for a media type.',
  }),
  'requests.defaults.pending': defineMessage({
    id: 'requests.defaults.pending',
    message: 'Default add destinations',
  }),
  'requests.defaults.unset': defineMessage({
    id: 'requests.defaults.unset',
    message: 'Not set',
  }),
  'requests.defaults.sameAs': defineMessage({
    id: 'requests.defaults.sameAs',
    message: 'Same as {kind}',
  }),
  'requests.variant.anime.name': defineMessage({
    id: 'requests.variant.anime.name',
    message: 'anime',
  }),
  'requests.variant.anime.title': defineMessage({
    id: 'requests.variant.anime.title',
    message: 'Anime (optional)',
  }),
  'requests.variant.anime.rootFolder.label': defineMessage({
    id: 'requests.variant.anime.rootFolder.label',
    message: 'Root folder for anime',
  }),
  'requests.variant.anime.profile.label': defineMessage({
    id: 'requests.variant.anime.profile.label',
    message: 'Quality profile for anime',
  }),
  'requests.defaults.rootFolder.label': defineMessage({
    id: 'requests.defaults.rootFolder.label',
    message: 'Root folder for {kind}',
  }),
  'requests.defaults.profile.label': defineMessage({
    id: 'requests.defaults.profile.label',
    message: 'Quality profile for {kind}',
  }),
  'requests.defaults.save': defineMessage({
    id: 'requests.defaults.save',
    message: 'Save request defaults',
  }),
  'requests.defaults.saved': defineMessage({
    id: 'requests.defaults.saved',
    message: 'Request defaults saved.',
  }),
  'requests.defaults.save.failed': defineMessage({
    id: 'requests.defaults.save.failed',
    message: 'Request defaults not saved for {kind}',
  }),
  'requests.defaults.save.subject': defineMessage({
    id: 'requests.defaults.save.subject',
    message: 'Request defaults',
  }),
  'requests.all.title': defineMessage({
    id: 'requests.all.title',
    message: 'Requests',
  }),
  'requests.all.button': defineMessage({
    id: 'requests.all.button',
    message: 'All requests · {count}',
  }),
  'requests.all.pending': defineMessage({
    id: 'requests.all.pending',
    message: 'Requests',
  }),
  'requests.all.caption': defineMessage({
    id: 'requests.all.caption',
    message: "Everyone's requests",
  }),
  'requests.all.empty': defineMessage({
    id: 'requests.all.empty',
    message: 'No requests yet.',
  }),
  'requests.guide.episodes': defineMessage({
    id: 'requests.guide.episodes',
    message: 'Episodes',
  }),
  'requests.guide.showEpisodes': defineMessage({
    id: 'requests.guide.showEpisodes',
    message: 'Show episodes for {part}',
  }),
  'requests.guide.hideEpisodes': defineMessage({
    id: 'requests.guide.hideEpisodes',
    message: 'Hide episodes for {part}',
  }),
  'requests.job.submitting': defineMessage({
    id: 'requests.job.submitting',
    message: 'Requesting {title}…',
  }),
  'requests.job.submitting.seasons': defineMessage({
    id: 'requests.job.submitting.seasons',
    message: '{count, plural, one {# season} other {# seasons}}',
  }),
  'requests.job.requested': defineMessage({
    id: 'requests.job.requested',
    message: 'Requested {title}',
  }),
  'requests.job.requested.seasons': defineMessage({
    id: 'requests.job.requested.seasons',
    message: '{count, plural, one {# season} other {# seasons}}',
  }),
  'requests.job.available': defineMessage({
    id: 'requests.job.available',
    message: '{title} is available',
  }),
  'requests.job.removed': defineMessage({
    id: 'requests.job.removed',
    message: 'Removed request for {title}',
  }),
  'requests.job.removed.part': defineMessage({
    id: 'requests.job.removed.part',
    message: 'Removed request for {title} ({part})',
  }),
  'requests.job.failed': defineMessage({
    id: 'requests.job.failed',
    message: 'Could not request {title}',
  }),
  'requests.list.actions': defineMessage({
    id: 'requests.list.actions',
    message: 'Actions for {subject}',
  }),
  'requests.remove.label': defineMessage({
    id: 'requests.remove.label',
    message: 'Remove',
  }),
  'requests.remove.confirm': defineMessage({
    id: 'requests.remove.confirm',
    message: 'Remove request',
  }),
  'requests.remove.question.own': defineMessage({
    id: 'requests.remove.question.own',
    message: 'Remove your request for {subject}?',
  }),
  'requests.remove.question.other': defineMessage({
    id: 'requests.remove.question.other',
    message: "Remove {person}'s request for {subject}?",
  }),
  'requests.remove.trigger.own': defineMessage({
    id: 'requests.remove.trigger.own',
    message: 'Remove request for {subject}',
  }),
  'requests.remove.trigger.other': defineMessage({
    id: 'requests.remove.trigger.other',
    message: "Remove {person}'s request for {subject}",
  }),
  'requests.remove.detail.own': defineMessage({
    id: 'requests.remove.detail.own',
    message: 'Library monitoring and downloads continue, and your weekly limit is not refunded.',
  }),
  'requests.remove.detail.other': defineMessage({
    id: 'requests.remove.detail.other',
    message: 'Library monitoring and downloads continue, and their weekly limit is not refunded.',
  }),
  'requests.remove.failed': defineMessage({
    id: 'requests.remove.failed',
    message: 'Could not remove request',
  }),
  'requests.tabs.label': defineMessage({
    id: 'requests.tabs.label',
    message: 'Requests sections',
  }),
  'requests.list.filter.status': defineMessage({
    id: 'requests.list.filter.status',
    message: 'Status',
  }),
  'requests.list.filter.active': defineMessage({
    id: 'requests.list.filter.active',
    message: 'In progress',
  }),
  'requests.list.filter.waiting': defineMessage({
    id: 'requests.list.filter.waiting',
    message: 'Waiting',
  }),
  'requests.list.filter.available': defineMessage({
    id: 'requests.list.filter.available',
    message: 'Available',
  }),
  'requests.list.filter.search': defineMessage({
    id: 'requests.list.filter.search',
    message: 'Filter requests',
  }),
  'requests.list.filter.placeholder': defineMessage({
    id: 'requests.list.filter.placeholder',
    message: 'Filter by title…',
  }),
  'requests.all.filter.placeholder': defineMessage({
    id: 'requests.all.filter.placeholder',
    message: 'Filter by title or person…',
  }),
  'requests.list.filter.empty': defineMessage({
    id: 'requests.list.filter.empty',
    message: 'No requests match these filters.',
  }),
  'requests.list.filter.clear': defineMessage({
    id: 'requests.list.filter.clear',
    message: 'Clear filters',
  }),
  'login.method.label': defineMessage({
    id: 'login.method.label',
    message: 'Sign-in method',
  }),
  'login.method.local': defineMessage({
    id: 'login.method.local',
    message: 'Solarr account',
  }),
  'login.method.mediaServer': defineMessage({
    id: 'login.method.mediaServer',
    message: 'Media server',
  }),
  'login.server.label': defineMessage({
    id: 'login.server.label',
    message: 'Server',
  }),
  'login.external.unreachable': defineMessage({
    id: 'login.external.unreachable',
    message: 'Could not reach {server} to check your sign-in. Try again later.',
  }),
  'login.external.usernameTaken': defineMessage({
    id: 'login.external.usernameTaken',
    message:
      'An account with this name already exists in Solarr. Sign in with your Solarr account instead, or ask your admin.',
  }),
  'login.external.invalid': defineMessage({
    id: 'login.external.invalid',
    message: 'That username and password did not work, or this account cannot sign in yet.',
  }),
  'login.quickConnect.button': defineMessage({
    id: 'login.quickConnect.button',
    message: 'Sign in with Quick Connect',
  }),
  'login.quickConnect.starting': defineMessage({
    id: 'login.quickConnect.starting',
    message: 'Getting code…',
  }),
  'login.quickConnect.instructions': defineMessage({
    id: 'login.quickConnect.instructions',
    message: 'Enter this code in {server} under Quick Connect.',
  }),
  'login.quickConnect.codeLabel': defineMessage({
    id: 'login.quickConnect.codeLabel',
    message: 'Quick Connect code',
  }),
  'login.quickConnect.copy': defineMessage({
    id: 'login.quickConnect.copy',
    message: 'Copy code',
  }),
  'login.quickConnect.copied': defineMessage({
    id: 'login.quickConnect.copied',
    message: 'Copied',
  }),
  'login.quickConnect.waiting': defineMessage({
    id: 'login.quickConnect.waiting',
    message: 'Waiting for approval…',
  }),
  'login.quickConnect.expired': defineMessage({
    id: 'login.quickConnect.expired',
    message: 'This code expired. Get a new code to try again.',
  }),
  'login.quickConnect.disabled': defineMessage({
    id: 'login.quickConnect.disabled',
    message: 'Quick Connect is turned off on {server}.',
  }),
  'login.quickConnect.refused': defineMessage({
    id: 'login.quickConnect.refused',
    message: 'This account is not allowed to sign in to Solarr.',
  }),
  'login.quickConnect.retry': defineMessage({
    id: 'login.quickConnect.retry',
    message: 'Get a new code',
  }),
  'login.quickConnect.usePassword': defineMessage({
    id: 'login.quickConnect.usePassword',
    message: 'Use password instead',
  }),
  'users.import.button': defineMessage({
    id: 'users.import.button',
    message: 'Import from {server}',
  }),
  'users.import.buttonGeneric': defineMessage({
    id: 'users.import.buttonGeneric',
    message: 'Import users',
  }),
  'users.import.title': defineMessage({
    id: 'users.import.title',
    message: 'Import from {server}',
  }),
  'users.import.titleGeneric': defineMessage({
    id: 'users.import.titleGeneric',
    message: 'Import from a media server',
  }),
  'users.import.description': defineMessage({
    id: 'users.import.description',
    message: 'Selected people sign in with their media server account. No new password is set.',
  }),
  'users.import.noServer': defineMessage({
    id: 'users.import.noServer',
    message: 'No media server that supports user sign-in is connected yet.',
  }),
  'users.import.connectLink': defineMessage({
    id: 'users.import.connectLink',
    message: 'Connect a server in Media servers',
  }),
  'users.import.serverLabel': defineMessage({
    id: 'users.import.serverLabel',
    message: 'Media server',
  }),
  'users.import.pending': defineMessage({
    id: 'users.import.pending',
    message: 'users from media server',
  }),
  'users.import.empty': defineMessage({
    id: 'users.import.empty',
    message: 'No users were returned by this server.',
  }),
  'users.import.people': defineMessage({
    id: 'users.import.people',
    message: 'People to import',
  }),
  'users.import.status.imported': defineMessage({
    id: 'users.import.status.imported',
    message: 'Already imported',
  }),
  'users.import.status.disabled': defineMessage({
    id: 'users.import.status.disabled',
    message: 'Disabled',
  }),
  'users.import.status.username_taken': defineMessage({
    id: 'users.import.status.username_taken',
    message: 'Username in use',
  }),
  'users.import.status.invalid_username': defineMessage({
    id: 'users.import.status.invalid_username',
    message: 'Unsupported username',
  }),
  'users.import.submit': defineMessage({
    id: 'users.import.submit',
    message: '{count, plural, one {Import # user} other {Import # users}}',
  }),
  'users.import.chooseOne': defineMessage({
    id: 'users.import.chooseOne',
    message: 'Choose at least one person to import.',
  }),
  'users.import.failed': defineMessage({
    id: 'users.import.failed',
    message: 'Could not import users',
  }),
  'users.import.subject': defineMessage({
    id: 'users.import.subject',
    message: 'importing users',
  }),
  'users.import.saved': defineMessage({
    id: 'users.import.saved',
    message: '{count, plural, one {Imported # user.} other {Imported # users.}}',
  }),
  'users.external.autoSignIn.label': defineMessage({
    id: 'users.external.autoSignIn.label',
    message: 'Allow new {server} users to sign in',
  }),
  'users.external.autoSignIn.labelGeneric': defineMessage({
    id: 'users.external.autoSignIn.labelGeneric',
    message: 'Allow new media server users to sign in',
  }),
  'users.external.autoSignIn.hint': defineMessage({
    id: 'users.external.autoSignIn.hint',
    message:
      'When Requests is on, first-time users get a Requester account with the default weekly limits.',
  }),
  'users.external.autoSignIn.defaultsLink': defineMessage({
    id: 'users.external.autoSignIn.defaultsLink',
    message: 'Edit default limits',
  }),
  'users.external.autoSignIn.requestsOffHint': defineMessage({
    id: 'users.external.autoSignIn.requestsOffHint',
    message: 'First-time sign-in runs only while Requests is enabled.',
  }),
  'users.external.autoSignIn.requestsLink': defineMessage({
    id: 'users.external.autoSignIn.requestsLink',
    message: 'Open Requests settings',
  }),
  'users.external.autoSignIn.failed': defineMessage({
    id: 'users.external.autoSignIn.failed',
    message: 'Could not update automatic sign-in',
  }),
  'users.external.autoSignIn.subject': defineMessage({
    id: 'users.external.autoSignIn.subject',
    message: 'automatic sign-in',
  }),
  'users.external.autoSignIn.savedOn': defineMessage({
    id: 'users.external.autoSignIn.savedOn',
    message: 'New media server users can now sign in automatically.',
  }),
  'users.external.autoSignIn.savedOff': defineMessage({
    id: 'users.external.autoSignIn.savedOff',
    message: 'Only imported or linked users can sign in.',
  }),
  'users.external.unavailable': defineMessage({
    id: 'users.external.unavailable',
    message: '{server} · unavailable',
  }),
  'users.external.serverFallback': defineMessage({
    id: 'users.external.serverFallback',
    message: 'Media server',
  }),
  'users.link.action': defineMessage({
    id: 'users.link.action',
    message: 'Link to {server}',
  }),
  'users.link.actionGeneric': defineMessage({
    id: 'users.link.actionGeneric',
    message: 'Link to media server',
  }),
  'users.link.title': defineMessage({
    id: 'users.link.title',
    message: 'Link {username}',
  }),
  'users.link.description': defineMessage({
    id: 'users.link.description',
    message: 'This clears the local password and signs {username} out everywhere.',
  }),
  'users.link.personLabel': defineMessage({
    id: 'users.link.personLabel',
    message: 'Account on {server}',
  }),
  'users.link.none': defineMessage({
    id: 'users.link.none',
    message: 'No unlinked active accounts are available on this server.',
  }),
  'users.link.submit': defineMessage({
    id: 'users.link.submit',
    message: 'Link account',
  }),
  'users.link.failed': defineMessage({
    id: 'users.link.failed',
    message: 'Could not link {username}',
  }),
  'users.link.subject': defineMessage({
    id: 'users.link.subject',
    message: 'linking account',
  }),
  'users.link.saved': defineMessage({
    id: 'users.link.saved',
    message: '{username} now signs in through {server}.',
  }),
  'users.unlink.action': defineMessage({
    id: 'users.unlink.action',
    message: 'Switch to local password',
  }),
  'users.unlink.title': defineMessage({
    id: 'users.unlink.title',
    message: 'Switch {username} to a local password',
  }),
  'users.unlink.description': defineMessage({
    id: 'users.unlink.description',
    message: 'Disconnects this account from its media server and signs {username} out everywhere.',
  }),
  'users.unlink.submit': defineMessage({
    id: 'users.unlink.submit',
    message: 'Set local password',
  }),
  'users.unlink.failed': defineMessage({
    id: 'users.unlink.failed',
    message: 'Could not switch {username} to a local password',
  }),
  'users.unlink.subject': defineMessage({
    id: 'users.unlink.subject',
    message: 'switching to a local password',
  }),
  'users.unlink.saved': defineMessage({
    id: 'users.unlink.saved',
    message: '{username} now uses a local password.',
  }),
  'general.requests.externalNotice': defineMessage({
    id: 'general.requests.externalNotice',
    message: '{server} users can sign in automatically as Requesters with default limits.',
  }),
  'general.requests.externalNoticeGeneric': defineMessage({
    id: 'general.requests.externalNoticeGeneric',
    message: 'Media server users can sign in automatically as Requesters with default limits.',
  }),
  'general.requests.externalNoticeLink': defineMessage({
    id: 'general.requests.externalNoticeLink',
    message: 'Review or disable in Users',
  }),
  'requests.operator.status.removing': defineMessage({
    id: 'requests.operator.status.removing',
    message: 'Removing',
  }),
  'requests.operator.status.monitored': defineMessage({
    id: 'requests.operator.status.monitored',
    message: 'Monitored',
  }),
  'requests.operator.status.unmonitored': defineMessage({
    id: 'requests.operator.status.unmonitored',
    message: 'Not monitored',
  }),
  'requests.operator.openInLibrary': defineMessage({
    id: 'requests.operator.openInLibrary',
    message: 'Open in Library',
  }),
  'requests.operator.checking': defineMessage({
    id: 'requests.operator.checking',
    message: 'library status',
  }),
  'requests.operator.resolveFailed': defineMessage({
    id: 'requests.operator.resolveFailed',
    message: 'Could not check library status.',
  }),
  'requests.operator.unavailable.removing': defineMessage({
    id: 'requests.operator.unavailable.removing',
    message: 'Being removed from your library.',
  }),
  'requests.operator.unavailable.ambiguous': defineMessage({
    id: 'requests.operator.unavailable.ambiguous',
    message: 'Matches more than one library entry.',
  }),
  'requests.operator.unavailable.unbridged': defineMessage({
    id: 'requests.operator.unavailable.unbridged',
    message: 'Cannot be added from this source.',
  }),
  'requests.operator.unavailable.kindOff': defineMessage({
    id: 'requests.operator.unavailable.kindOff',
    message: 'This media type is switched off.',
  }),
  'requests.operator.unavailable.refused': defineMessage({
    id: 'requests.operator.unavailable.refused',
    message: 'Cannot be added right now.',
  }),
  'requests.operator.defaultsUnset': defineMessage({
    id: 'requests.operator.defaultsUnset',
    message: 'Default add destinations are not set.',
  }),
  'requests.operator.setDefaults': defineMessage({
    id: 'requests.operator.setDefaults',
    message: 'Set default add destinations',
  }),
  'requests.operator.defaultsAskAdmin': defineMessage({
    id: 'requests.operator.defaultsAskAdmin',
    message: 'Ask an admin to set them in Settings.',
  }),
  'requests.operator.partRefused': defineMessage({
    id: 'requests.operator.partRefused',
    message: 'Cannot be added',
  }),
  'requests.operator.add.movie': defineMessage({
    id: 'requests.operator.add.movie',
    message: 'Add movie',
  }),
  'requests.operator.add.audiobook': defineMessage({
    id: 'requests.operator.add.audiobook',
    message: 'Add audiobook',
  }),
  'requests.operator.add.other': defineMessage({
    id: 'requests.operator.add.other',
    message: 'Add',
  }),
  'requests.operator.addPart': defineMessage({
    id: 'requests.operator.addPart',
    message: 'Add {part}',
  }),
  'requests.operator.addSeasons.count': defineMessage({
    id: 'requests.operator.addSeasons.count',
    message: '{count, plural, one {Add # season} other {Add # seasons}}',
  }),
  'requests.operator.added.whole': defineMessage({
    id: 'requests.operator.added.whole',
    message: 'Added {title}.',
  }),
  'requests.operator.added.seasons': defineMessage({
    id: 'requests.operator.added.seasons',
    message:
      '{count, plural, one {Added # season of {title}.} other {Added # seasons of {title}.}}',
  }),
  'requests.operator.modal.title': defineMessage({
    id: 'requests.operator.modal.title',
    message: 'Add {title}',
  }),
  'requests.operator.modal.selectedSeasons': defineMessage({
    id: 'requests.operator.modal.selectedSeasons',
    message: 'Selected seasons',
  }),
} as const

export type MessageKey = keyof typeof messageDescriptors

export const messageKeys = Object.keys(messageDescriptors) as MessageKey[]

export const english = Object.fromEntries(
  messageKeys.map((key) => [key, messageDescriptors[key].message ?? key]),
) as Readonly<Record<MessageKey, string>>

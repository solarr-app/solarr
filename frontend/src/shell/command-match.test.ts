import { describe, expect, test } from 'vite-plus/test'

import { damerauWithin, normalizeSearchText, scorePageCandidate } from './command-match'

const destinations = [
  {
    keywords: [
      'theme',
      'dark mode',
      'light mode',
      'appearance',
      'density',
      'date format',
      'start page',
      'starting page',
      'home page',
      'landing page',
    ],
    label: 'Preferences',
    route: '/preferences',
  },
  { label: 'Library', route: '/library' },
  { label: 'Wanted', route: '/wanted' },
  { label: 'Add', route: '/add' },
  { label: 'Calendar', route: '/calendar' },
  {
    keywords: ['activity', 'queue', 'downloads'],
    label: 'Downloads',
    route: '/queue',
  },
  { label: 'History', route: '/history' },
  { label: 'Blocklist', route: '/blocklist' },
  { label: 'Settings', route: '/settings' },
  {
    description: 'Where content is filed, and how new folders and imported files are named.',
    keywords: ['naming', 'root folder', 'root folders', 'folders', 'rename'],
    label: 'Media management',
    route: '/settings/media-management',
  },
  {
    description: 'Where titles, episodes and artwork are looked up, such as TMDB or TVDB.',
    keywords: ['tmdb', 'tvdb'],
    label: 'Metadata sources',
    route: '/settings/metadata-sources',
  },
  {
    description:
      'Where releases are searched for, such as Newznab and Torznab indexers, and when they are read and searched automatically.',
    keywords: ['prowlarr', 'torznab', 'newznab'],
    label: 'Indexers',
    route: '/settings/indexers',
  },
  {
    description:
      'What fetches grabbed releases, such as usenet and torrent download clients, and what happens to a download that stalls.',
    keywords: ['qbittorrent', 'sabnzbd', 'nzbget', 'transmission', 'torrent', 'usenet'],
    label: 'Download clients',
    route: '/settings/download-clients',
  },
  {
    description: 'Which qualities are acceptable, in what order, and when to stop upgrading.',
    label: 'Quality profiles',
    route: '/settings/profiles',
  },
  {
    description: 'Custom formats and release scores.',
    label: 'Custom formats',
    route: '/settings/formats',
  },
  {
    description: 'Set the smallest and largest release each quality may be, per minute of runtime.',
    label: 'Quality sizes',
    route: '/settings/quality-sizes',
  },
  {
    description:
      'Notifications to other apps and services, such as a webhook, when releases are grabbed or imported.',
    keywords: ['notifications', 'webhooks', 'discord', 'notify'],
    label: 'Connect',
    route: '/settings/connect',
  },
  {
    description:
      'Media servers, such as Jellyfin, that report what has been watched or played, for cleanup review.',
    keywords: ['jellyfin', 'plex', 'emby'],
    label: 'Media servers',
    route: '/settings/media-servers',
  },
  {
    description: 'The API key Prowlarr, Seerr and other apps use to connect to Solarr.',
    keywords: ['api key', 'apikey', 'host', 'auth', 'backup'],
    label: 'General',
    route: '/settings/general',
  },
  {
    description: 'Who can sign in, and what each person may change.',
    label: 'Users',
    route: '/settings/users',
  },
] as const

function rankedMatches(query: string): string[] {
  return destinations
    .flatMap((candidate) => {
      const score = scorePageCandidate(query, candidate)
      return score === null ? [] : [{ label: candidate.label, score }]
    })
    .sort((a, b) => a.score - b.score)
    .map((entry) => entry.label)
}

describe('normalizeSearchText and damerauWithin', () => {
  test('folds diacritics and punctuation cleanly', () => {
    expect(normalizeSearchText('  Café—Wall·E!  ')).toBe('cafe wall e')
  })

  test('counts insertions, deletions, substitutions, and adjacent transpositions', () => {
    expect(damerauWithin('watned', 'wanted', 1)).toBe(true)
    expect(damerauWithin('wantd', 'wanted', 1)).toBe(true)
    expect(damerauWithin('dune', 'june', 1)).toBe(true)
    expect(damerauWithin('dune', 'matrix', 2)).toBe(false)
  })
})

describe('scorePageCandidate', () => {
  test('ranks exact, prefix, and keyword matches before descriptions', () => {
    expect(rankedMatches('wa')).toEqual(['Wanted'])
    expect(rankedMatches('wanted')[0]).toBe('Wanted')
    expect(rankedMatches('naming')).toEqual(['Media management'])
    expect(rankedMatches('qbittorrent')).toEqual(['Download clients'])
    expect(rankedMatches('downloads')[0]).toBe('Downloads')
    expect(rankedMatches('activity')[0]).toBe('Downloads')
    expect(rankedMatches('queue')[0]).toBe('Downloads')
    expect(rankedMatches('theme')).toContain('Preferences')
    expect(rankedMatches('start page')[0]).toBe('Preferences')
    expect(rankedMatches('starting page')[0]).toBe('Preferences')
    expect(rankedMatches('startpage')[0]).toBe('Preferences')
    expect(rankedMatches('start')[0]).toBe('Preferences')
    expect(rankedMatches('home page')[0]).toBe('Preferences')
    expect(rankedMatches('webhook')).toContain('Connect')
    expect(rankedMatches('watched')).toContain('Media servers')
    expect(rankedMatches('stalls')).toContain('Download clients')
  })

  test('supports multi-word acronyms', () => {
    expect(rankedMatches('mm')).toEqual(['Media management'])
    expect(rankedMatches('dc')).toEqual(['Download clients'])
    expect(rankedMatches('qp')).toEqual(['Quality profiles'])
    expect(rankedMatches('cf')).toEqual(['Custom formats'])
  })

  test('tolerates common typos on >= 5-char words and 4-char prefixes', () => {
    expect(rankedMatches('wantd')).toContain('Wanted')
    expect(rankedMatches('watned')).toContain('Wanted')
    expect(rankedMatches('calender')).toContain('Calendar')
    expect(rankedMatches('libary')).toContain('Library')
    expect(rankedMatches('setings')).toContain('Settings')
    expect(rankedMatches('indexrs')).toContain('Indexers')
    expect(rankedMatches('downlaod')).toEqual(
      expect.arrayContaining(['Downloads', 'Download clients']),
    )
    expect(rankedMatches('blcklist')).toContain('Blocklist')
    expect(rankedMatches('usrs')).toContain('Users')
  })

  test('avoids false positives for media search queries and real prod prefixes', () => {
    for (const mediaQuery of [
      'du',
      'dune',
      'the',
      'bab',
      'babylon',
      'matrix',
      'wall',
      'star',
      'spiderman',
      'Ted',
      'Ali',
      'Miss',
      'Padd',
      'Bee M',
      'The Pr',
      'A Cl',
      'A Most',
      'The Matrix',
      'Star',
      'Star Trek',
      'Lost',
      'What',
      'Who',
      'A C',
    ]) {
      expect(rankedMatches(mediaQuery), `query ${mediaQuery} should match no pages`).toEqual([])
    }
  })
})

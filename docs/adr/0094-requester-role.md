# ADR-0094: a requester role that asks for titles

- Status: accepted; implemented
- Date: 2026-12-29
- Scope: asking for titles by people who may not see the library
- Amends: [ADR-0054](0054-user-accounts-and-built-in-roles.md)
- Design: [requester role](../superpowers/specs/2026-12-29-requester-role-design.md),
  [#106](https://github.com/solarr-app/solarr/issues/106)

## Context

A household member should be able to ask for a title and follow what became of
it, without another request application and without seeing titles the admin
keeps private.

## Decision

- **A separate area.** The role holds one permission, `requests.own`, which no
  other route accepts. What it may call is under `/api/v1/requests` with models
  of its own, so a feature added later is hidden until someone includes it. A
  test calls every native route as a requester.
- **Nobody else holds that permission,** Admin and the API key included, and it
  needs a signed-in account. `requests.view` lists everyone's requests.
- **One write.** The source is asked first, with no lock held. Permission,
  limit, the title, its monitoring and the rows then change in one host write.
  Media type, defaults and limit are decided before the library is looked at.
  Whatever the held title itself rules out, such as one that is ambiguous,
  numbered differently or being removed, is refused after that look, uncounted.
  Accepted: the answer is the same for all of them.
- **Plain columns.** A request keeps the title's owner and key, not a foreign
  key to its row, which every refresh replaces. It also keeps the source ids,
  title and year, so a removed title can still be named.
- **Refuse rather than guess.** Ids decide which title is meant; name and year
  never do. A refusal gives a code and a fixed sentence, the log the reason.
- **Statuses are not stored.** They are read from library, download and import
  state each time.
- **Apart from the library.** Search, title and poster answers come from the
  sources alone, so they never say what is held. They are cached apart from the
  library's, the posters within 256 MB, so requesters cannot fill its caches.
  How long an answer takes is not guarded: whoever measures it may learn
  something, which a household can live with.

## Alternatives considered

- **Filtering the existing pages** for this role. Over 80 routes, and each later
  one, would need filtering, and one missed reveals a private title.
- **A tag per person.** Tags hold no dates or limits, and everybody who reads
  the library sees them.

## Consequences

- The role has pages and models of its own to keep.
- A request for a title in a private folder answers "available".
- The Sonarr and Radarr compatible APIs are unchanged.

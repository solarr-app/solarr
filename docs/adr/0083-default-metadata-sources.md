# ADR-0083: Default metadata sources and shared TMDB and TheTVDB keys

Status: accepted (2026-12-23); amended 2026-12-26 with a shared TheTVDB key
([below](#amendment-2026-12-26-a-shared-thetvdb-key)).
Scope: metadata sources on a new host, the TMDB credential, how old movie metadata may get.
Builds on: ADR-0041 (retained secrets), ADR-0066 (first-run setup code).
Amends: ADR-0056 (catalog refresh), the age at which a movie is due.

## Problem

A new host cannot look up a movie until its owner has a TMDB account, requests
an API key and pastes it in. TVmaze needs no key but must still be added by
hand. Radarr asks for neither: it carries a TMDB access token in its public
source (`RadarrCloudRequestBuilder.AuthToken`) and runs a metadata server.

Goal: on a new host, movie and series search work with no metadata setup.

Not goals: a TheTVDB key, so anime setup is unchanged (superseded by the
amendment); a hosted metadata
service; hiding the shared key; changing hosts that already exist.

## Approaches

| Approach | Trade-off |
| --- | --- |
| **Ship a Solarr TMDB token (chosen)** | No setup and nothing to host. The token is public, so abuse or revocation reaches every host using it |
| Run a metadata server, as Radarr also does | The key stays private. Every host then depends on a service the project must run and pay for |
| Keep personal keys and improve the guidance | No shared risk, but the TMDB account stays, and that is the problem |

The maintainer chose the first on 2026-12-23.

## Decision

1. **One shared token, in one place.** The TMDB plugin's package holds the
   project's own read access token as a single constant. It is Solarr's, never
   another project's. It is public by design, and `.gitleaks.toml` allows that
   exact value only, so any other key is still reported.
2. **A person's credential always wins.** A TMDB source with no token and no
   key uses the shared token. With one of them it uses that. Giving both is
   still refused. Clearing a personal credential returns to the shared token.
   The shared token is never copied into the database, so a release can replace
   it, and no API or form shows it as the person's own.
3. **A new host starts with TMDB and TVmaze.** They are ordinary sources:
   editable, removable, and listed under Settings → Metadata sources. A host is
   new when it has no account and no plugin instance of any kind, checked at
   startup before a configured first administrator is created.
4. **The defaults are offered once.** A `host_settings` marker is written on the
   first start with this version, whether or not sources were added, and before
   the sources, so a crash can leave fewer of them but never a second offer.
   Only a plugin that fails to start leaves the offer open. Removing a default is therefore permanent,
   and an existing host never gains one.
   **A default answers last.** Its `provenance` is `solarr-default`, which an
   edit keeps, and lookup and search ask the sources a person added first.
   TVmaze resolves TheTVDB ids without absolute numbers, so in plain creation
   order it would answer for a TheTVDB source added later and break anime. For
   the same reason a search passes over a source that fails while another
   answers: a person's own TMDB source works beside a refused default.
5. **Failures say what to do.** When TMDB refuses (401) or limits (429) the
   shared token, lookup, search and the source's test say that Solarr's shared
   TMDB key was refused or is busy, and that a personal key can be added under
   Settings → Metadata sources. With a personal credential the message names
   that credential instead. Nothing retries automatically on a 429.
6. **A build without the token behaves as today.** With the constant empty, a
   TMDB source needs a credential and no defaults are added, so the setup
   checklist still asks for a metadata source. Forks and commercial hosts empty
   or replace the constant.
7. **A movie is due for refresh after 150 days, not 180.** TMDB's terms forbid
   keeping its data for more than 6 months. Upstream's 180 days leaves no room
   for failed refreshes; 150 leaves about a month. The other rules of ADR-0056
   are unchanged.

## Consequences

- The setup checklist shows its metadata step as done on a new host. No
  checklist change is needed.
- Hosts using the shared token share its fate. TMDB documents a limit of about
  40 requests per second without saying whether it is per key or per address.
  Revoking the token breaks movie lookups until a release or a personal key;
  library, downloads and imports do not depend on it.
- TMDB's terms do not mention keys shipped in an application. They call the
  licence "non-transferable, non-sublicensable" and exclude commercial use. The
  maintainer accepts that risk. If TMDB objects, the constant is emptied (Decision 6).
- The token contains its account's ID and may let anyone read that account's
  profile. It therefore belongs to a project account with a project email
  alias, and what it reveals is checked before it is first published.
- A source pointed at another API URL without a credential sends the shared
  token there. The token is already public, so this exposes nothing.
- `README.md` (Metadata credits), `docs/setup.md` and the changelog change with
  the implementation. The credits no longer say that each service's terms bind
  only whoever configures it.

## Verification

- New host: both sources exist, and movie search sends the shared token.
- Restart after removing one: it stays removed.
- Existing host, with or without metadata sources: nothing is added.
- New host with a configured first administrator: the defaults are added.
- Personal token or key: the shared token is never sent.
- 401 and 429 give the messages of Decision 5, without the token in them.
- Empty constant: today's behavior.
- A movie last refreshed 151 days ago is due; one refreshed 149 days ago is not.

Tests use a fake token and never call TMDB. A live check with the real token
runs once before release.

## Left to the builder

The constant's module, the marker's name, exact message wording, and the help
text that tells a person the TMDB credential is optional.

## Needed from the maintainer

A TMDB account for the project and its read access token. Implementation can
finish with the constant empty; the feature takes effect when the token lands.

## Amendment 2026-12-26: a shared TheTVDB key

Only TheTVDB gives absolute episode numbers, so anime still needed an account and
an API key ([#44](https://github.com/solarr-app/solarr/issues/44)). TheTVDB now
follows the decisions above, with these specifics:

1. **One shared key**, Solarr's own, as the single constant in
   `src/solarr/builtins/_tvdb_shared.py`. `.gitleaks.toml` allows that exact value
   only. It works without a subscriber PIN.
2. **A person's key always wins.** The shared key is used only by a source with no
   key. A PIN belongs to the key it was saved with, so one left without a key is not
   sent.
3. **A new host starts with TMDB, TheTVDB and TVmaze, in that order.** TheTVDB
   comes before TVmaze because the first capable source answers a lookup, and TVmaze
   answers for TheTVDB ids without absolute numbers. TVmaze stays: it keeps series
   search working while TheTVDB is refused or down. Hosts that already had the
   offer of Decision 4 gain nothing.
4. **A lookup by TheTVDB id does not fall back to TVmaze.** If the shared key is
   refused, adding such a series fails with the message of Decision 5. A series added
   from TVmaze instead would lack its absolute numbers without anyone noticing.
5. **One title is offered once.** With two series sources on every new host, a
   search offers a title and year that several sources list from one of them: the
   source the library holds it by, or else the one that answers first. On a new host
   a person therefore picks the TheTVDB entry, not a TVmaze one without absolute
   numbers. TheTVDB's search also matches loosely, so its hits are listed with the
   title asked for first.
6. **Refusals.** A 401 or 429, at login or later, gives the messages of Decision 5
   for the shared key, and names the saved key or PIN for a personal one.
7. **A build without the key** needs a personal one, and a new host starts with TMDB
   and TVmaze. A build without the TMDB token still adds no defaults at all. On a
   host whose TheTVDB source had no key of its own, that source then shows as
   unavailable and TVmaze answers TheTVDB ids, as on hosts before this amendment.

The key's login token holds the key and a numeric id, with no name or email address
(checked 2026-12-26). Withdrawing the key, by a release or by TheTVDB, breaks lookups
through every TheTVDB source without a personal key; library, downloads and imports
do not depend on it.

8. **A source is not asked the same thing twice in a row**, since every host shares
   the key. The host gives an answer to a search, or to a lookup made while adding,
   again for 5 minutes, for the last 16 answers; a failure or a miss is asked again.
   Concurrent requests for the same question share one outbound call. Compatibility
   ID lookups for titles already held in the library answer from stored metadata
   without asking the source. Any change to a source starts over, and the browser
   that made it drops its own searches. A refresh always asks the source. Answers
   are held in memory only.
9. **Scheduled refreshes ask a capable source what changed first.** A metadata
   provider that declares the ``updates`` capability (TheTVDB's ``/updates`` feed)
   is asked once per scheduled pass for identifiers modified since the oldest
   eligible due title's last refresh (within a 7-day window, with a 5-minute clock
   overlap). Due titles absent from that list keep their stored metadata, advance
   their checked timestamp, and still run local disk rescans; changed titles,
   titles older than 7 days, manual refreshes, and any pass where the updates feed
   fails or exceeds its page bound refresh directly as before.

Alternatives: leave TheTVDB for people to add, which keeps a setup step before anime
works; or drop TVmaze from new hosts, which leaves series with nothing when the
shared key is refused.

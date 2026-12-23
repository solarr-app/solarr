# ADR-0083: Default metadata sources and a shared TMDB key

Status: accepted (2026-12-23).
Scope: metadata sources on a new host, the TMDB credential, how old movie metadata may get.
Builds on: ADR-0041 (retained secrets), ADR-0066 (first-run setup code).
Amends: ADR-0056 (catalog refresh), the age at which a movie is due.

## Problem

A new host cannot look up a movie until its owner has a TMDB account, requests
an API key and pastes it in. TVmaze needs no key but must still be added by
hand. Radarr asks for neither: it carries a TMDB access token in its public
source (`RadarrCloudRequestBuilder.AuthToken`) and runs a metadata server.

Goal: on a new host, movie and series search work with no metadata setup.

Not goals: a TheTVDB key, so anime setup is unchanged; a hosted metadata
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

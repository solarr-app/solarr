# ADR-0054: Bounded media-owned alternate-title searches

Status: Accepted (2026-10-10). Amended by
[ADR-0061](0061-season-searches-and-packs.md): queries are structured season or
episode searches.

TV acquisition previously searched only the canonical title despite supporting
aliases for matching. Korean-only releases could never reach the decision engine.

Media modules expose ordered `search_queries` alongside the existing canonical
`search_query` used for presentation. TV emits the canonical title followed by
stored aliases applicable to all requested seasons, with existing episode syntax.
At most eight distinct normalized titles are searched per request. Original
metadata titles are retained as aliases; canonical naming does not change.
Movies retain their single existing query in this slice.
Title matching keys retain Unicode letters and digits; previously ASCII-only
keys discarded Korean/Japanese names or collapsed distinct non-Latin titles.
Optional marks fold on Latin, Greek, Cyrillic, Arabic and Hebrew letters (accents,
tonos, ё/й, harakat, niqqud); script-significant marks in Japanese and Thai are
preserved. A mixed-script release title ('進撃の巨人 Attack on Titan') also yields
its Latin part as a key, as ASCII-only keys did, so bilingual releases still match
a Latin binding. The non-Latin remainder is never a key on its own: in
'機動戦士ガンダムSEED' it names the parent series.
Shared matching also retains non-Latin movie aliases that ASCII-only keys
previously discarded. Digits-only aliases ('24', '9-1-1') never become bindings.
TVDB aliases are kept only in English or the series' original language (or with
no stated language); other translations would widen claims and crowd the cap.
TVmaze states a country rather than a language, so its titles are kept only from
the series' original country or with none stated, which is how TVmaze marks the
original country ([#35](https://github.com/solarr-app/solarr/issues/35), 2026-12-26).
A series whose broadcaster names no country, such as a Netflix original, keeps
only the latter.
Season-scoped scene aliases carry upstream's TVDB `SeasonNumber`, the season
claims and searches compare against.

The host searches every selected query (even when the canonical query has results)
so ranking sees alternate-language releases, deduplicating by provider, protocol
and download URL. Queries share the existing 30-second per-indexer budget and
respect the automatic operation deadline/cancellation checks. A failed provider
stops receiving further queries, and an exhausted budget skips the rest without
reporting a provider fault; results already obtained remain usable. A provider
that completed an earlier query is counted as available despite incomplete fanout.

No translation, new providers, schema migration, or new episode numbering modes
are introduced. Existing records need stored aliases; missing aliases are not backfilled in this
slice. No network metadata refresh is silently initiated by search.

Sonarr likewise builds search terms from known scene aliases and the canonical
title: [ReleaseSearchService v4.0.20.3014](https://github.com/Sonarr/Sonarr/blob/v4.0.20.3014/src/NzbDrone.Core/IndexerSearch/ReleaseSearchService.cs).
The eight-title cap and shared budget bound Solarr's synchronous indexer contract.

"""Release selection order against upstream's ``DownloadDecisionComparer``.

Expected values are read from Sonarr ``develop`` c0e8597 and Radarr
``develop`` 405ae77 ``src/NzbDrone.Core/DecisionEngine/DownloadDecisionComparer.cs``,
not computed from Solarr's code.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from solarr.acquisition.judging import Graded, _ordered
from solarr.builtins._newznab import NewznabIndexer
from solarr.policy.decision import ReleaseGrade
from solarr.policy.release_order import age_rank, peer_rank, protocol_rank
from solarr.quality.definitions import QualityDefinition, QualityGroup, QualityProfile
from solarr_parser import Resolution, Revision, Source
from solarr_plugin_api import IndexerQuery, Release

from .conftest import QuietHandler, serve

NOW = datetime(2026, 10, 18, 12, tzinfo=UTC)
# Only the refused tail reads the profile; these orderings are the accepted head's.
PROFILE = QualityProfile(None, "web", "Web", (QualityGroup(("webdl-1080p",)),))
_FIRST = Revision()
_DEFINITION = QualityDefinition("hdtv-1080p", "HDTV-1080p", Source.TV, (Resolution.R1080,))


@pytest.mark.parametrize(
    ("seeders", "expected"),
    [
        (None, 0),
        (0, 0),
        (1, 0),
        (3, 0),  # log10 0.48
        (4, 1),  # log10 0.60
        (31, 1),  # log10 1.49
        (32, 2),  # log10 1.51
        (316, 2),  # log10 2.4997
        (317, 3),  # log10 2.5011
        (5000, 4),
    ],
)
def test_torrent_peers_bucket_as_round_log10(seeders: int | None, expected: int) -> None:
    assert peer_rank(seeders, None) == (expected, 0)
    assert peer_rank(None, seeders) == (0, expected)


@pytest.mark.parametrize(
    ("age", "expected"),
    [
        (timedelta(hours=-2), 1000),  # a clock-skewed future post: AgeHours < 1
        (timedelta(minutes=59), 1000),
        (timedelta(hours=1), 100),
        (timedelta(hours=24), 100),
        (timedelta(hours=24, seconds=1), 10),
        (timedelta(days=7, hours=23), 10),  # Age is whole days: 7
        (timedelta(days=8), -1),
        (timedelta(days=31), -1),  # log10 1.49
        (timedelta(days=32), -2),  # log10 1.51
        (timedelta(days=316), -2),
        (timedelta(days=317), -3),
        (timedelta(days=3500), -4),
    ],
)
def test_usenet_age_buckets_as_upstream(age: timedelta, expected: int) -> None:
    assert age_rank(NOW - age, NOW) == expected


def test_an_undated_post_ranks_below_every_dated_one() -> None:
    assert age_rank(None, NOW) < age_rank(NOW - timedelta(days=100_000), NOW)


def test_usenet_is_the_preferred_protocol_as_in_upstreams_default_delay_profile() -> None:
    assert protocol_rank("usenet") > protocol_rank("torrent")
    assert protocol_rank("torrent") == protocol_rank("other")


# -- the chain ------------------------------------------------------------------
#
# Each row is one comparer: the winner beats the loser on that key and loses on
# every key after it, so the row only passes when the key sits above all of
# them. Offered loser-first, so a stable sort alone cannot pass a row.


def _graded(
    title: str,
    *,
    rank: int = 1,
    revision: Revision = _FIRST,
    score: int = 0,
    protocol: str = "torrent",
    preference: tuple[int, ...] = (0, -1, -1),
    seeders: int | None = 1,
    peers: int | None = 1,
    published: datetime | None = None,
    size_rank: int = 0,
) -> Graded:
    grade = ReleaseGrade(_DEFINITION, rank, revision, score)
    release = Release(
        title,
        f"https://example.invalid/{title}",
        protocol=protocol,
        seeders=seeders,
        peers=peers,
        published=published,
    )
    return Graded(
        release, "indexer", grade, "accepted", True, preference=preference, size_rank=size_rank
    )


_BEST_PACK = (1, 0, 0)
_WORST_PACK = (0, -9, -9)
_FAR = -10_000

_CHAIN = [
    pytest.param(
        _graded("winner", rank=2, score=-100, preference=_WORST_PACK, size_rank=_FAR),
        _graded(
            "loser",
            revision=Revision(version=2),
            score=900,
            protocol="usenet",
            published=NOW,
            preference=_BEST_PACK,
        ),
        id="quality",
    ),
    pytest.param(
        _graded(
            "winner",
            revision=Revision(version=2),
            score=-100,
            preference=_WORST_PACK,
            size_rank=_FAR,
        ),
        _graded("loser", score=900, protocol="usenet", published=NOW, preference=_BEST_PACK),
        id="revision",
    ),
    pytest.param(
        _graded("winner", score=10, preference=_WORST_PACK, size_rank=_FAR),
        _graded("loser", protocol="usenet", published=NOW, preference=_BEST_PACK),
        id="custom-format-score",
    ),
    pytest.param(
        _graded(
            "winner",
            protocol="usenet",
            published=NOW - timedelta(days=3000),
            preference=_WORST_PACK,
            size_rank=_FAR,
        ),
        _graded("loser", preference=_BEST_PACK, seeders=9999, peers=9999),
        id="protocol",
    ),
    pytest.param(
        _graded("winner", preference=(1, -10, -1), size_rank=_FAR),
        _graded("loser", preference=(0, -1, -1), seeders=9999, peers=9999),
        id="episode-count",
    ),
    pytest.param(
        _graded("winner", preference=(0, -1, -1), size_rank=_FAR),
        _graded("loser", preference=(0, -1, -2), seeders=9999, peers=9999),
        id="episode-number",
    ),
    pytest.param(
        _graded("winner", seeders=32, size_rank=_FAR),
        _graded("loser", seeders=31, peers=9999),
        id="seeders",
    ),
    pytest.param(
        _graded("winner", seeders=32, peers=400, size_rank=_FAR),
        _graded("loser", seeders=32, peers=100),
        id="peers",
    ),
    pytest.param(
        _graded("winner", protocol="usenet", published=NOW - timedelta(days=2), size_rank=_FAR),
        _graded("loser", protocol="usenet", published=NOW - timedelta(days=40)),
        id="usenet-age",
    ),
    pytest.param(
        _graded("winner", size_rank=0),
        _graded("loser", size_rank=-200),
        id="size",
    ),
]


@pytest.mark.parametrize(("winner", "loser"), _CHAIN)
def test_each_comparer_outranks_every_later_one(winner: Graded, loser: Graded) -> None:
    assert _ordered((loser, winner), PROFILE, NOW) == (winner, loser)


def test_seeders_within_one_bucket_tie_and_size_decides() -> None:
    # Raw seeders used to decide before size.
    crowded = _graded("crowded", seeders=31, size_rank=-400)
    nearer = _graded("nearer", seeders=4, size_rank=0)

    assert [entry.release.title for entry in _ordered((crowded, nearer), PROFILE, NOW)] == [
        "nearer",
        "crowded",
    ]


def test_a_plugin_s_protocol_ranks_whatever_its_case() -> None:
    """``Usenet`` is the preferred protocol and ``Torrent`` ranks on peers."""

    usenet = _graded("usenet", protocol=" Usenet", seeders=None, peers=None)
    torrent = _graded("torrent", protocol="torrent", seeders=1000, peers=1000)
    crowded = _graded("crowded", protocol="Torrent", seeders=1000, peers=1000, size_rank=-400)
    sparse = _graded("sparse", protocol="torrent", seeders=1, peers=1)

    assert [
        entry.release.title for entry in _ordered((sparse, torrent, crowded, usenet), PROFILE, NOW)
    ] == ["usenet", "torrent", "crowded", "sparse"]


def test_usenet_posts_within_one_age_bucket_tie_and_size_decides() -> None:
    newer = _graded("newer", protocol="usenet", published=NOW - timedelta(days=9), size_rank=-400)
    older = _graded("older", protocol="usenet", published=NOW - timedelta(days=30), size_rank=0)

    assert [entry.release.title for entry in _ordered((newer, older), PROFILE, NOW)] == [
        "older",
        "newer",
    ]


def test_refused_releases_follow_the_accepted_in_their_order() -> None:
    refused = Graded(
        Release("refused", "https://example.invalid/r", protocol="torrent"),
        "indexer",
        None,
        "no",
        True,
    )
    accepted = _graded("accepted")

    assert _ordered((refused, accepted), PROFILE, NOW) == (accepted, refused)


# -- what the built-in adapter reads -------------------------------------------

_FEED = b"""<?xml version="1.0"?>
<rss xmlns:torznab="http://torznab.com/schemas/2015/feed"><channel>
  <item>
    <title>Stated.Peers.1080p.WEB-DL-GRP</title>
    <link>http://example.invalid/1</link>
    <pubDate>Sun, 18 Oct 2026 10:00:00 +0200</pubDate>
    <torznab:attr name="seeders" value="5"/>
    <torznab:attr name="leechers" value="7"/>
    <torznab:attr name="peers" value="40"/>
    <torznab:attr name="usenetdate" value="Sun, 18 Oct 2026 01:00:00 +0000"/>
  </item>
  <item>
    <title>Summed.Peers.1080p.WEB-DL-GRP</title>
    <link>http://example.invalid/2</link>
    <pubDate>Sun, 18 Oct 2026 10:00:00</pubDate>
    <torznab:attr name="seeders" value="5"/>
    <torznab:attr name="leechers" value="7"/>
  </item>
  <item>
    <title>Unknown.Peers.1080p.WEB-DL-GRP</title>
    <link>http://example.invalid/3</link>
    <pubDate>not a date</pubDate>
    <torznab:attr name="leechers" value="7"/>
  </item>
</channel></rss>"""


def _search(feed: bytes, protocol: str) -> tuple[Release, ...]:
    class Handler(QuietHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Length", str(len(feed)))
            self.end_headers()
            self.wfile.write(feed)

    with serve(Handler) as url:
        return NewznabIndexer({"url": url, "api_key": "k"}, protocol=protocol).search(
            IndexerQuery("Posted")
        )


def test_the_adapter_reads_peers_and_the_publish_date_as_upstreams_torznab_parser() -> None:
    releases = _search(_FEED, "torrent")

    # TorznabRssParser.GetPeers: the peers attribute, else seeders + leechers.
    # A Torznab feed's usenetdate is not read: only NewznabRssParser reads it.
    assert [release.peers for release in releases] == [40, 12, None]
    assert [release.published for release in releases] == [
        datetime(2026, 10, 18, 8, tzinfo=UTC),
        datetime(2026, 10, 18, 10, tzinfo=UTC),  # no zone: UTC
        None,
    ]


_USENET_FEED = b"""<?xml version="1.0"?>
<rss xmlns:newznab="http://www.newznab.com/DTD/2010/feeds/attributes/"><channel>
  <item>
    <title>Posted.Earlier.1080p.WEB-DL-GRP</title>
    <link>http://example.invalid/1</link>
    <pubDate>Sun, 18 Oct 2026 10:00:00 +0000</pubDate>
    <newznab:attr name="usenetdate" value="Thu, 01 Oct 2026 10:00:00 +0000"/>
  </item>
  <item>
    <title>Iso.Dated.1080p.WEB-DL-GRP</title>
    <link>http://example.invalid/2</link>
    <pubDate>2026-10-18T10:00:00+02:00</pubDate>
  </item>
</channel></rss>"""


def test_a_newznab_post_is_dated_by_its_usenet_date_first() -> None:
    # NewznabRssParser.GetPublishDate: usenetdate, else pubDate (ParseDate is lenient).
    assert [release.published for release in _search(_USENET_FEED, "usenet")] == [
        datetime(2026, 10, 1, 10, tzinfo=UTC),
        datetime(2026, 10, 18, 8, tzinfo=UTC),
    ]


def test_peers_and_age_never_decide_across_protocols() -> None:
    usenet_new = _graded("usenet-new", protocol="usenet", published=NOW, size_rank=-400)
    usenet_undated = _graded("usenet-undated", protocol="usenet")
    torrent_busy = _graded("torrent-busy", seeders=5000, peers=5000, size_rank=-400)
    torrent_quiet = _graded("torrent-quiet", seeders=4)

    ordered = _ordered((torrent_quiet, usenet_undated, torrent_busy, usenet_new), PROFILE, NOW)

    assert ordered == (usenet_new, usenet_undated, torrent_busy, torrent_quiet)

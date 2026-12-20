# Flow benchmarks

End-to-end timings of the flows a household runs, so a change's effect on
what people wait for is measured rather than guessed.

```sh
uv run python -m benchmarks                        # this tree, 1,000 titles
uv run python -m benchmarks --base main            # and main, compared
uv run python -m benchmarks --flow browse_library --flow activity
uv run python -m benchmarks --save before.json     # later: --against before.json
uv run python -m benchmarks --tree ../solarr --base HEAD   # another checkout's uncommitted work vs HEAD
uv run python -m benchmarks --server               # served by uvicorn over a local socket
```

## What runs

A fresh host is built in a temporary directory with a synthetic metadata
provider and media server, and the test suite's controlled indexer and
download client (`tests/fake_pipeline_plugins.py`). The indexer also offers a
recent feed of library movies at a quality the profile refuses, so an RSS pass
judges everything it reads and grabs nothing. Nothing opens a socket. Every title is
added through discovery, the same `POST /api/v1/library` the web UI sends. The
library has nine movies to one series, and each series has 2 seasons of 8
episodes. Every tenth movie is then grabbed and imported, so there are files,
history and a queue.

Each flow runs once to warm the host, then `--repeat` times on targets no
earlier run touched. After every flow an untimed Library read lets the
host catch up on that flow's writes, so a step pays only for its own
flow's writes, not for a write an earlier flow left unread:

| Flow | Requests |
| --- | --- |
| `open_app` | what the shell loads: health, active searches, fields, profiles, tags |
| `browse_library` | first and second page, search, missing-only, movies-only, sort by size |
| `add_movie`, `add_series` | discovery search, add, the new title's page, Library after the write |
| `open_title` | a title with a file: detail, its queue, its searches |
| `interactive_search` | releases for an item, grab, import, the title again |
| `automatic_search` | start a search operation, wait for it to end, import, Queue |
| `edit_monitoring` | unmonitor, Library after the write, monitor again |
| `activity` | Queue, History, Wanted, two weeks of Calendar |
| `compat_clients` | `/sonarr/api/v3/series`, `/radarr/api/v3/movie`, both queues, Radarr history |
| `manual_import` | scan a folder holding one release, preview it, import it, the title again |
| `organize_files` | preview renaming a title's file to a changed naming format, apply it, wait for it to finish, the title again |
| `rss_sync` | one RSS pass over the 100-release feed, as the scheduler runs it |
| `cleanup` | scan the media server's activity, wait for the scan to finish, the first page of candidates |
| `reads_during_write` | four threads read the first Library page while a series is added |
| `remove_title` | remove the movie `add_movie` added, Library after the write |
| `cold_start` | a restart over a copy of the seeded database, then the first Library page |

Each step reports its median and slowest time and its SQL statement count. The
`search until finished`, `apply until finished` and `scan until finished` steps
cover the request until the work ends, polled every 10 ms, as the person
waiting for it sees it. Their statements run on a worker, the restart's run
during startup, the RSS pass is not a request, and `reads_during_write` runs
requests on several threads at once, so none of those is counted and they show
`-`. Each read in `reads_during_write` is its own sample, so that step has more
samples than `--repeat`. A flow that fails is reported as failed, without partial timings.

## Comparing

`--base REF` checks out `REF` in a temporary worktree and runs the flows from
this tree against that revision's application. Each side runs in its own
process. A step is marked `SLOWER` or `faster` when its median moves by more
than `--threshold` (15%) and by at least `--floor-ms` (2 ms).
`--fail-on-regression` exits 2 on any `SLOWER` step. A flow that fails on
either side exits 1. A base too old for a flow's requests reports that flow as
failed rather than timing nothing.

`--tree PATH` measures the application in another checkout, uncommitted
changes included, still with this tree's flows. Combined with `--base`, the
base revision is checked out from this repository.

## Reading the numbers

- Two runs of the same tree differ by about 5%, and `search until finished`
  differs by up to about 20%, since it waits on the search worker. Use
  `--repeat` 5 or more before you trust a mark. The working tree runs first,
  and the side measured first reads slower: by 1 to 6% in most groups, in
  both orders (2026-11-28, 72fbee9 against 487c3cf). To tell a few percent
  from that order, swap the sides: check the base out and pass it as `--tree`,
  with `--base` naming the revision under test.
- Requests go through `TestClient` over ASGI. The timings include a constant
  client overhead but no network, TLS, proxy or browser rendering. Browser
  journeys belong to `tools/ui_verify.py`. `--server` instead serves the host
  with uvicorn on a free loopback port, access log off, and sends the same
  requests over HTTP, so timings include the server and the connection; both
  sides of a `--base` comparison then use it. A run saved with one transport
  and compared with `--against` on the other is flagged. Over HTTP a step
  ends at its response's last byte, so a statement the app runs after that
  counts toward the next step.
- The host collects garbage with the thresholds `solarr serve` sets
  (`SERVE_GC_THRESHOLDS`), on both sides of a comparison; a revision
  older than that setting keeps CPython's defaults, as it served with them.
  Under the defaults a full collection followed nearly every catalog write at
  10,000 titles, which a served host does not run.
- A full garbage collection runs before each timed step, untimed. Without it,
  a collection of about 100 ms at 1,000 titles lands in a random request and
  splits a step's samples into two clusters. A real server does pay that
  pause, but it isn't charged to any one step's median.
- Statement counts leave out statements a service runs on its own threads,
  such as the search worker and parallel queue reads.
- The library is synthetic. For history that only a real library has
  accumulated, use `tools/bench_reads.py` over a production snapshot
  ([development workflow](../docs/development.md#measure-against-production-data)).

`tests/test_benchmarks.py` walks every flow over 30 titles, so a flow whose
request the host stops answering fails the suite instead of silently timing
nothing.

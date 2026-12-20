"""Warm the whole-library reads a store holds between writes."""

from solarr.routes.kernel import Runtime


def warm_held_reads(runtime: Runtime) -> None:
    """Read every held host fact and every owner's records once.

    A cost test compares two reads of a library that grew in between. Each
    held read is read whole the first time and, after a write, again for the
    targets the write changed (ADR-0079): a fixed number of statements either
    way, but not the same number. Warming them first leaves both counts paying
    for what the read under test asks of the store itself, which is where a
    query per row would show. ``test_library_module_cache`` and
    ``test_target_revisions`` pin what the held reads cost.
    """

    runtime.target_metadata.summaries()
    runtime.target_metadata.for_owner("movie")
    runtime.target_metadata.for_owner("tv")
    runtime.item_files.present()
    runtime.details.all_details()
    runtime.details.all_monitored_items()
    runtime.library.movie_records("movie")
    runtime.library.tv_records("tv")

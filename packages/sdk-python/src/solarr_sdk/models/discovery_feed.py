from typing import Literal

DiscoveryFeed = Literal["popular", "top_rated", "trending", "upcoming"]

DISCOVERY_FEED_VALUES: set[DiscoveryFeed] = {
    "popular",
    "top_rated",
    "trending",
    "upcoming",
}


def check_discovery_feed(value: str) -> DiscoveryFeed:
    if value in DISCOVERY_FEED_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {DISCOVERY_FEED_VALUES!r}"
    )

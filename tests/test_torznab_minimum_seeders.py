"""The built-in Torznab adapter states its indexer's minimum seeders."""

from __future__ import annotations

import pytest

from solarr.builtins import newznab, torznab
from solarr_plugin_api import SeedingIndexer

_CONFIGURATION = {"url": "http://indexer.invalid", "api_key": "key"}


def test_a_torznab_indexer_requires_one_seeder_unless_configured() -> None:
    default = torznab.definition.factory(_CONFIGURATION)
    configured = torznab.definition.factory({**_CONFIGURATION, "minimum_seeders": " 3 "})
    disabled = torznab.definition.factory({**_CONFIGURATION, "minimum_seeders": "0"})

    assert isinstance(default, SeedingIndexer)
    assert isinstance(configured, SeedingIndexer)
    assert isinstance(disabled, SeedingIndexer)
    # Upstream's IndexerDefaults.MINIMUM_SEEDERS.
    assert default.minimum_seeders() == 1
    assert configured.minimum_seeders() == 3
    assert disabled.minimum_seeders() == 0


@pytest.mark.parametrize("value", ["-1", "two", "1.5", ""])
def test_an_impossible_minimum_is_refused(value: str) -> None:
    with pytest.raises(ValueError, match="Minimum seeders"):
        torznab.definition.factory({**_CONFIGURATION, "minimum_seeders": value})


def test_a_usenet_indexer_requires_no_seeders() -> None:
    adapter = newznab.definition.factory(_CONFIGURATION)

    assert isinstance(adapter, SeedingIndexer)
    assert adapter.minimum_seeders() == 0

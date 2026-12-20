"""Corpus driver + registry reconciliation."""

from __future__ import annotations

from collections import Counter

import pytest
from corpus_loader import CorpusCase, load_corpus
from corpus_map import DIVERGENT_CASES, REGISTRY, Mapped


def test_corpus_case(
    corpus_case: CorpusCase, corpus_spec: Mapped, request: pytest.FixtureRequest
) -> None:
    request.node.user_properties.append(("corpus_category", corpus_spec.category))
    corpus_spec.adapter(corpus_case.data)


def test_registry_accounts_for_every_group() -> None:
    corpus_keys = {case.key for case in load_corpus()}
    unregistered = corpus_keys - REGISTRY.keys()
    stale = REGISTRY.keys() - corpus_keys
    assert not unregistered, f"corpus groups missing from REGISTRY: {sorted(unregistered)}"
    assert not stale, f"REGISTRY keys with no corpus group: {sorted(stale)}"


def test_divergent_cases_reference_mapped_cases() -> None:
    case_ids = {(case.key, case.index) for case in load_corpus()}
    for key, index in DIVERGENT_CASES:
        assert (key, index) in case_ids, f"divergence points at a missing case: {key}[{index}]"
        assert isinstance(REGISTRY.get(key), Mapped), f"divergence in a non-Mapped group: {key}"


def test_corpus_total_case_count() -> None:
    counts = Counter(case.project for case in load_corpus())
    assert counts["sonarr"] == 1612
    assert counts["radarr"] == 1038
    assert sum(counts.values()) == 2650

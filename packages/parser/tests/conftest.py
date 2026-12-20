"""Corpus harness: parametrization, divergence xfails, per-category pass-rate
report.

Every mapped case runs as a hard assertion. (The build-out era's blanket
``xfail(raises=NotImplementedError)`` mark is gone — nothing raises anymore —
so the historical ``--corpus-strict`` flag, still defined in the rootdir
conftest for the drivers that mention it, selects behavior identical to the
default.) The only marks left are the per-case known divergences of ADR-0005,
xfailed strict so an unexpected pass fails the suite loudly.
"""

from __future__ import annotations

from collections import Counter

import pytest
from corpus_loader import load_corpus
from corpus_map import DIVERGENT_CASES, REGISTRY, Deferred, Mapped, OutOfScope

_CATEGORY_KEY = "corpus_category"


def pytest_generate_tests(metafunc: pytest.Metafunc) -> None:
    if "corpus_case" not in metafunc.fixturenames:
        return
    params = []
    for case in load_corpus():
        spec = REGISTRY.get(case.key)
        if not isinstance(spec, Mapped):
            continue
        divergence = DIVERGENT_CASES.get((case.key, case.index))
        if divergence is not None:
            # Known per-case divergence (ADR-0005): xfail strict, so an
            # unexpected pass (= the contradicting groups broke, or the
            # contradiction analysis was wrong) fails the suite loudly.
            marks: tuple[pytest.MarkDecorator, ...] = (
                pytest.mark.xfail(strict=True, reason=f"known divergence: {divergence.reason}"),
            )
        else:
            marks = ()
        params.append(pytest.param(case, spec, id=case.id, marks=marks))
    metafunc.parametrize(("corpus_case", "corpus_spec"), params)


# --- pass-rate report ---------------------------------------------------------

_passed: Counter[str] = Counter()
_total: Counter[str] = Counter()


def _category_of(report: pytest.TestReport) -> str | None:
    for name, value in report.user_properties:
        if name == _CATEGORY_KEY:
            return str(value)
    return None


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    if report.when != "call":
        return
    category = _category_of(report)
    if category is None:
        return
    _total[category] += 1
    if report.passed:
        _passed[category] += 1


def pytest_terminal_summary(
    terminalreporter: pytest.TerminalReporter,
    exitstatus: int,
    config: pytest.Config,
) -> None:
    if not _total:
        return
    cases = load_corpus()
    mapped = deferred = out_of_scope = unmapped = 0
    for case in cases:
        spec = REGISTRY.get(case.key)
        match spec:
            case Mapped():
                mapped += 1
            case Deferred():
                deferred += 1
            case OutOfScope():
                out_of_scope += 1
            case None:
                unmapped += 1

    tr = terminalreporter
    tr.section("solarr-parser corpus")
    tr.write_line(f"{'category':<16} {'passed':>8} {'total':>8} {'rate':>8}")
    for category in sorted(_total):
        passed, total = _passed[category], _total[category]
        tr.write_line(f"{category:<16} {passed:>8} {total:>8} {passed / total:>7.1%}")
    run_passed, run_total = sum(_passed.values()), sum(_total.values())
    tr.write_line("-" * 42)
    tr.write_line(f"{'all':<16} {run_passed:>8} {run_total:>8} {run_passed / run_total:>7.1%}")
    tr.write_line("")
    tr.write_line(
        f"corpus accounting: {len(cases)} cases = {mapped} mapped"
        f" + {deferred} deferred + {out_of_scope} out-of-scope"
        f" + {unmapped} unmapped"
    )
    if DIVERGENT_CASES:
        tr.write_line(
            f"known divergences: {len(DIVERGENT_CASES)} mapped case(s) xfail(strict)"
            " per divergent_cases in corpus_expectations.yaml (ADR-0005)"
        )
    if deferred or unmapped:
        tr.write_line(
            "exit gate counts mapped+deferred+unmapped as denominator; "
            "out-of-scope is frozen per ADR-0001"
        )

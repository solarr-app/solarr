"""Read the evidence the browser runs wrote and say what it amounts to.

One place that turns `runtime/out/*.json` into the few sentences the exit
dossier quotes: which journeys passed per engine, how many serious or critical
accessibility violations were found, what the keyboard pass reached, what the
pseudo-locale audit flagged, and what a page of a very large library cost.

Stdlib only, and it asserts nothing — the runs themselves are the gate.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any


def _load(path: Path) -> dict[str, Any]:
    document: Any = json.loads(path.read_text())
    return document if isinstance(document, dict) else {}


def main() -> int:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "docker/web-verify/runtime/out")
    documents = [_load(path) for path in sorted(out.glob("*.json"))]
    if not documents:
        print(f"no evidence in {out}")
        return 1

    for document in documents:
        engine = document.get("browser", "?")
        mode = document.get("mode", "?")
        steps: dict[str, Any] = document.get("steps", {})
        passed = [name for name, step in steps.items() if step.get("ok")]
        failed = [name for name, step in steps.items() if not step.get("ok")]
        print(f"== {engine} / {mode}: {len(passed)} passed, {len(failed)} failed")
        for name in failed:
            print(f"   FAILED {name}: {str(steps[name].get('error'))[:160]}")
        for name, step in steps.items():
            if not step.get("ok"):
                continue
            print(f"   {name}: {_describe(name, step.get('result'))}")
        failures = document.get("serverErrors") or []
        if failures:
            print(f"   host server errors: {len(failures)}")
            for failure in failures[:5]:
                print(f"     {failure.get('status')} {failure.get('url')}")
        errors = document.get("consoleErrors") or []
        if errors:
            kinds: dict[str, int] = {}
            for entry in errors:
                text = entry.get("text", "") if isinstance(entry, dict) else str(entry)
                kinds[text[:80]] = kinds.get(text[:80], 0) + 1
            print(f"   console errors: {len(errors)}")
            for text, count in sorted(kinds.items(), key=lambda item: -item[1]):
                print(f"     {count}x {text}")
    return 0


def _describe(name: str, result: Any) -> str:
    if name == "accessibility" and isinstance(result, list):
        fatal = sum(len(entry.get("fatal", [])) for entry in result)
        other = sum(len(entry.get("violations", [])) for entry in result) - fatal
        return f"{len(result)} routes, {fatal} serious/critical, {other} lesser"
    if name == "narrow" and isinstance(result, dict):
        routes = result.get("results") or []
        fatal = sum(len(entry.get("fatal", [])) for entry in routes)
        overflowing = sum(1 for entry in routes if entry.get("overflowPx", 0) > 0)
        viewport = result.get("viewport") or {}
        return (
            f"{len(routes)} routes at {viewport.get('width')}x{viewport.get('height')}, "
            f"{fatal} serious/critical, {overflowing} scrolling sideways"
        )
    if name == "pseudoLocalization" and isinstance(result, list):
        flagged = sum(len(entry.get("untranslated", [])) for entry in result)
        thinnest = min((entry.get("inMain", 0) for entry in result), default=0)
        return (
            f"{len(result)} routes, {flagged} untranslated runs, "
            f"thinnest route sampled {thinnest} strings inside main"
        )
    if name == "keyboard" and isinstance(result, dict):
        # Stops *to the Name field*, not stops recorded: the tab walk keeps
        # going past it to reach the control that submits, and reporting the
        # total would say the field is one stop further away than it is.
        order = result.get("order") or []
        first = order[0].get("name") if order and isinstance(order[0], dict) else "?"
        reached = next(
            (
                index + 1
                for index, stop in enumerate(order)
                if isinstance(stop, dict) and stop.get("name", "").strip().lower() == "name"
            ),
            len(order),
        )
        return f"{reached} stops to the Name field, {len(order)} recorded, first is {first!r}"
    if name == "ariaTrees" and isinstance(result, dict):
        return ", ".join(
            f"{route}: {len(tree.splitlines())} lines" for route, tree in result.items()
        )
    if name.startswith("bounded:") and isinstance(result, dict):
        # Whether the ceiling was crossed at all is part of the evidence: a
        # target smaller than the budget only shows that it renders its own
        # items, which is a weaker statement than the one the ceiling makes.
        ceiling = "over the row budget" if result.get("exercisedCeiling") else "under it"
        collapsed = result.get("collapsed")
        closed = (
            f", {collapsed.get('rowsWhileClosed')} rows left in a closed section"
            if isinstance(collapsed, dict)
            else ", no section to close"
        )
        return (
            f"{result.get('height')}px, {result.get('rows')} rows, "
            f"{result.get('checkboxes')} checkboxes, "
            f"{result.get('open')} sections open / {result.get('closed')} closed, "
            f"{ceiling}{closed}"
        )
    if name == "failedReads" and isinstance(result, dict):
        return (
            f"reads aborted: stayed on {result.get('path')}, "
            f"heading {result.get('heading')!r}, {result.get('mainChars')} chars in main"
        )
    if name == "documentTitles" and isinstance(result, dict):
        return f"{len(result)} routes, all distinct, e.g. {next(iter(result.values()), '?')!r}"
    if name == "targetHeadings" and isinstance(result, dict):
        return ", ".join(f"{route}: {heading!r}" for route, heading in result.items())
    if name == "pendingChrome" and isinstance(result, dict):
        thinnest = min((entry.get("mainChars", 0) for entry in result.values()), default=0)
        return f"{len(result)} routes render chrome while pending, thinnest {thinnest} chars"
    if name == "consoleClean" and isinstance(result, dict):
        return (
            f"{result.get('checked')} routes, 0 hydration mismatches, "
            f"{result.get('messages')} console messages in total"
        )
    if name == "scale" and isinstance(result, dict):
        return (
            f"{result.get('expected')} targets, {result.get('renderedRows')} rows rendered, "
            f"{result.get('domNodes')} DOM nodes, ready in {result.get('readyMs')} ms, "
            f"library read {result.get('libraryRequestMs')} ms"
        )
    return str(result)[:160]


if __name__ == "__main__":
    sys.exit(main())

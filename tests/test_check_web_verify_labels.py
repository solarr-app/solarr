"""The static check that browser specs look for current copy."""

from __future__ import annotations

from pathlib import Path

import pytest
from tools import check_web_verify_labels as labels

CATALOG = """\
msgid "library.selection.page"
msgstr "Select every item on this page"

msgid "library.remove.question"
msgstr ""
"{count, plural, one {Remove this title from the library?} "
"other {Remove these # titles from the library?}}"

msgid "row.select"
msgstr "Select {title}"

msgid "queue.label"
msgstr "{title} — {items}"

msgid "monitor.none"
msgstr "None"

msgid "save"
msgstr "Save changes"

msgid "quote"
msgstr "Doesn't '{'match'}' braces"
"""


def write(tmp_path: Path, spec: str) -> tuple[list[Path], Path]:
    catalog = tmp_path / "messages.po"
    catalog.write_text(CATALOG, encoding="utf-8")
    path = tmp_path / "spec.mjs"
    path.write_text(spec, encoding="utf-8")
    return [path], catalog


def test_the_checked_in_specs_look_for_current_copy() -> None:
    assert labels.check(sorted(labels.SPECS.glob("*.mjs")), labels.CATALOG) == []


def test_the_label_bug_43_renamed_fails_against_the_real_catalog(tmp_path: Path) -> None:
    spec = tmp_path / "spec.mjs"
    spec.write_text(
        "await page.getByRole('checkbox', { name: 'Select every title on this page' }).focus()\n",
        encoding="utf-8",
    )
    problems = labels.check([spec], labels.CATALOG, frozenset(), frozenset())
    assert len(problems) == 1
    assert "spec.mjs:1: string 'Select every title on this page'" in problems[0]


@pytest.mark.parametrize(
    "locator",
    [
        "page.getByRole('checkbox', { name: 'Select every item on this page' })",
        "page.getByRole('button', { name: 'select every ITEM on this page' })",
        "page.getByRole('dialog', { name: 'Remove these 2 titles from the library?' })",
        'page.getByText("Remove this title from the library?", { exact: true })',
        "page.getByRole('heading', { name: /^Remove these \\d+ titles/ })",
        # A placeholder holding a fixture name, or copy filled in its turn.
        "page.getByRole('checkbox', { name: 'Select Quiet Movie — Episode 1' })",
        "page.getByRole('checkbox', { name: 'Select None' })",
        "page.getByLabel(`Select ${name}`)",
        'row.filter({ hasText: "Doesn\'t {match} braces" })',
        "await expect(cell).toHaveText('Quiet Movie')",
        "page.locator('input[aria-label=\"Select None\"]')",
        "page.locator('button[aria-label^=\"Select \"]')",
        # Read text tested in a script, and a pattern built from a literal; one built only of values
        # holds no copy.
        "/^Remove these \\d+ titles/.test(await heading.innerText())",
        "page.evaluate(() => /^select every item/i.test(document.title))",
        "page.getByRole('checkbox', { name: new RegExp(`^Select ${title}$`) })",
        "page.getByRole('checkbox', { name: new RegExp(`^${prefix}40`) })",
    ],
)
def test_current_copy_passes(tmp_path: Path, locator: str) -> None:
    specs, catalog = write(tmp_path, f"await {locator}\n")
    fixtures = frozenset({"Quiet Movie", "Episode 1"})
    problems = labels.check(specs, catalog, fixtures, frozenset())
    assert [problem for problem in problems if "spec.mjs" in problem] == []


@pytest.mark.parametrize(
    ("locator", "kind"),
    [
        ("page.getByRole('checkbox', { name: 'Select every title on this page' })", "string"),
        # A placeholder holding text that is neither a fixture nor copy.
        ("page.getByRole('checkbox', { name: 'Select Loud Movie' })", "string"),
        # Part of a longer message is not enough: "Save" renamed must fail
        # though "Save changes" remains.
        ("page.getByRole('button', { name: 'Save' })", "string"),
        ("page.getByRole('button', { name: /^Delete these/ })", "regex"),
        ("page.getByText(`Forget ${name}`)", "template"),
        ("page.locator('button[aria-label^=\"Grab \"]')", "regex"),
        ("if (!/^Delete these \\d+ titles/.test(text)) throw new Error()", "regex"),
        ("page.getByRole('checkbox', { name: new RegExp(`^Choose ${title}`, 'i') })", "built"),
    ],
)
def test_renamed_copy_fails(tmp_path: Path, locator: str, kind: str) -> None:
    specs, catalog = write(tmp_path, f"await {locator}\n")
    problems = labels.check(specs, catalog, frozenset(), frozenset())
    assert len(problems) == 1
    assert f"spec.mjs:1: {kind} " in problems[0]


def test_unchecked_sources_pass_and_unused_entries_fail(tmp_path: Path) -> None:
    specs, catalog = write(tmp_path, "await page.getByText(/already has a file at/).waitFor()\n")
    problems = labels.check(
        specs, catalog, frozenset({"Gone Movie"}), frozenset({"already has a file at"})
    )
    assert problems == ["'Gone Movie' is listed but no spec uses it any more"]

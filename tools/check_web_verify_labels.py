"""Fail when a browser spec looks for copy the English catalog no longer has.

The Docker web-verify specs (`docker/web-verify/specs/*.mjs`) find controls by
their accessible names and visible text. Renamed copy silently breaks a spec
that is not run before the rename ships, so this reads every fixed
string a spec hands a Playwright locator and checks that an English message
can still produce it.

A string (or a template, its `${...}` a value) passes when it is, ignoring case
and spacing, a whole message whose placeholders each hold a number, a fixture
name, a spec's value or other copy. Part of a message is not enough, though
Playwright would accept it: "Save" renamed must fail while "Save changes"
remains. A regular expression (or an `aria-label^=`-style selector)
passes when it matches a message with a number or a fixture name in its
placeholders. What the specs take from their own fixtures or the host's data
is not copy: fixture names go in `FIXTURE_NAMES`, and a pattern or template
built around them, or retired copy a spec asserts is gone, in `UNCHECKED`.
Each entry must still make some spec string pass.

A regular expression a spec tests read text with (`/.../.test(text)`, in a
page script too) is read like a locator's, and so is a `new RegExp` built from a
literal, its `${...}` standing for any value; one with no letters outside its
values holds no copy and passes.

Not read: `includes`, which compares data (keys, URLs, host messages) far
more often than copy, and patterns or names held in a variable. A copy check
that needs either belongs in a locator.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]
SPECS = REPOSITORY / "docker" / "web-verify" / "specs"
CATALOG = REPOSITORY / "frontend" / "src" / "i18n" / "catalogs" / "en" / "messages.po"

# Names the specs seed or the host reports: titles, episodes, providers and
# their schema fields, qualities, paths and host error text. Matched ignoring
# case, on their own or in a message's placeholder.
FIXTURE_NAMES: frozenset[str] = frozenset(
    {
        "/media/detail-show/s01e01.mkv",
        "/media/title-24.mkv",
        "Arrakis.mp3",
        "Any Audiobook",
        "Audible",
        "Audiobook categories",
        "Audiobookshelf",
        # The Requester checks' made-up household and titles.
        "alex",
        "Ellis Marlowe",
        "Every beacon tells a story.",
        "Glass Meridian",
        "Harbour at Dawn",
        "Harbour Lights",
        "jamie",
        "morgan",
        "Morning Coast",
        "Paper Harbour",
        "Part of Harbour Collection",
        "robin",
        "sam",
        "Tidewater",
        # The folder a recording is filed in names who read it.
        "{Scott Brick}",
        "Blade Runner",
        "Bluray-1080p",
        "Bounded Series",
        "Bounded Series 1",
        "Bounded Series 20",
        "Bounded Series S01E04",
        "Bounded Series S01E06",
        "Browser scope",
        "controlled detail refusal",
        "controlled partial refusal",
        "Detail Show",
        "Dune",
        "Episode 1",
        "Episode 3",
        "Episode 20",
        "Event choices",
        "Web",
        "extras/unknown-clip.mp4",
        "folder does not exist",
        "Full Cast",
        "Library title 1",
        "Library title 15",
        "Library title 24",
        "Library title 5",
        "Michael Kramer",
        "no indexer searches for this kind of title; set its categories in Settings",
        "Queue title 1",
        "Queue title 3",
        "Queue title 20",
        "Quiet Anime",
        "Quiet Movie",
        "read-only library mount",
        "S01E01",
        "SABnzbd",
        "SDTV",
        "The Way of Kings",
        "Spoken word",
        "Scott Brick",
        "the name also says: messiah",
        "the present WEBDL-1080p file already meets the cutoff",
        "Server URL",
        "Verify Alias Holder",
        "Verify Import Movie",
        "Verify Newznab",
        "Verify Spoken",
        "Verify Video",
        "Verify.Import.Movie.2001.1080p.BluRay.mkv",
    }
)

# Spec sources, as written (a regular expression between its slashes), that
# this check cannot read as copy: patterns over fixture names or text joined
# from several messages, and retired copy a spec asserts has gone.
UNCHECKED: frozenset[str] = frozenset(
    {
        # Fixture names joined with copy.
        "^No source for movies",
        r"\{Full Cast\}",
        r"Dune \{Full Cast\}",
        "${library}/Verify Import Movie (2001)/Verify Import Movie (2001).mp4",
        "^(Retry|Remove|Block release:) Queue title 1",
        "Queue title 1 — ",
        "Remove Queue title 1 — Episode 1",
        r"Verify Import Movie \(2001\)",
        # The Requester checks' own titles, and addresses they match.
        "^Glass Meridian",
        "^The Lighthouse Keeper",
        r"^\/tmdb\/(trending\/tv|tv\/|discover\/tv)",
        r"^\/tmdb\/(trending\/movie\/week|movie\/(popular|top_rated)|discover\/movie)$",
        # What the stand-in for the trailer's player says.
        "player",
        r"/api/v1/requests/(search\\?.*term=${UNAVAILABLE_TERM}|titles/movie/tmdb/${UNAVAILABLE_ID})",
        r"^\/api\/v1\/(session|requests)(\/|$)",
        # Host error text.
        "already has a file at",
        # Several messages in one name: a state label before its title, the
        # section toggle with its counts, an earlier operation with its date, the
        # Users link with its description, the health Details toggle with its
        # members, "Loading {subject}…" with its subject.
        "^(Imported|Downloading|Failed): ",
        r"^Season 1\b",
        "· Completed$",
        "^Users ",
        "Details ${names.join(', ')}",
        "Loading.*library",
        # A slider thumb's own name before its slider's, the quality (React
        # Aria joins them; the quality sizes check).
        "Maximum for SDTV",
        "Minimum for SDTV",
        "Preferred size for SDTV",
        # Two refusal categories in one summary line.
        r"^38 not an upgrade\W+4 blocklisted$",
        # React's console errors, not copy.
        "hydrat|minified react error",
        "hydrat|minified react error #(418|423|425)",
        "minified react error #(418|423|425)|hydrat",
        # What the browser itself logs, and the reads it names there.
        "status of 404",
        r"\/api\/v1\/(releases\?|library\/.*\/poster)",
        # Retired copy the monitoring journey asserts is gone.
        "Apply monitoring",
        "Current monitoring:",
        "Saves immediately for this title",
    }
)

_STRING = r"""'(?:[^'\\\n]|\\.)*'|"(?:[^"\\\n]|\\.)*"|`(?:[^`\\]|\\.)*`"""
_REGEX = r"/(?![/*])(?:[^/\\\n\[]|\\.|\[(?:[^\]\\\n]|\\.)*\])+/[a-z]*"
# Where a spec hands a locator copy: a role's name, a label, text or title.
_CALLS = (
    r"getByRole\(\s*['\"][a-z]+['\"]\s*,\s*\{[^}]*?\bname:"
    r"|getBy(?:Label|Text|Placeholder|Title|AltText)\("
    r"|\bhas(?:Not)?Text:"
    r"|\.to(?:Have|Contain)Text\("
    r"|\.toHaveAccessibleName\("
    r"|getAttribute\('aria-label'\) ===?"
)
_LOCATORS = re.compile(rf"(?:{_CALLS})\s*(?P<literal>{_STRING}|{_REGEX})")
# A regular expression literal some read text is tested against. The
# lookbehind keeps a division from reading as the opening slash.
_TESTED = re.compile(rf"(?:(?<=[(,=!&|?:{{\s])|^)(?P<literal>{_REGEX})\.test\(", re.MULTILINE)
# A pattern built from a literal, with its flags when they are literal too.
_BUILT = re.compile(
    rf"new RegExp\(\s*(?P<literal>{_STRING})(?:\s*,\s*(?P<quote>['\"])(?P<flags>[a-z]*)(?P=quote))?"
)
_LETTER = re.compile(r"[^\W\d_]")
# A CSS attribute selector on a label inside a locator string: `^=` is a
# prefix, `*=` a part, `$=` a suffix and `=` the whole label.
_LABEL_SELECTOR = re.compile(
    r"""\[aria-label(?P<operator>[~^$*|]?)=(?P<quote>["'])(?P<value>[^"'$]*)(?P=quote)\]"""
)
_ESCAPE = re.compile(r"\\(u\{[0-9a-fA-F]+\}|u[0-9a-fA-F]{4}|x[0-9a-fA-F]{2}|.)", re.DOTALL)
_SIMPLE_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "0": "\0"}
_HOLE = "\x00"
_TEMPLATE_HOLE = re.compile(r"\$\{[^}]*\}")
# What a template's `${...}` stands for: a value the spec computed, which may
# fill a message's placeholder.
_SPEC_VALUE = "\x01"


@dataclass(frozen=True)
class Found:
    """One fixed string or regular expression a spec looks for."""

    path: Path
    line: int
    source: str
    """As written, without quotes or slashes."""
    kind: str
    """`string`, `template`, `regex` or `built` (a `new RegExp` source)."""
    flags: str = ""


def _unescape(text: str) -> str:
    def replace(match: re.Match[str]) -> str:
        escape: str = match.group(1)
        if escape.startswith("u{"):
            return chr(int(escape[2:-1], 16))
        if escape[0] in "ux" and len(escape) > 1:
            return chr(int(escape[1:], 16))
        return _SIMPLE_ESCAPES.get(escape, escape)

    return _ESCAPE.sub(replace, text)


def spec_strings(path: Path) -> Iterator[Found]:
    """The fixed strings and regular expressions one spec hands a locator."""
    text = path.read_text(encoding="utf-8")
    for match in _LOCATORS.finditer(text):
        literal = match.group("literal")
        line = text.count("\n", 0, match.start("literal")) + 1
        if literal.startswith("/"):
            end = literal.rindex("/")
            yield Found(path, line, literal[1:end], "regex", literal[end + 1 :])
        elif literal.startswith("`"):
            yield Found(path, line, literal[1:-1], "template")
        else:
            yield Found(path, line, literal[1:-1], "string")
    for match in _TESTED.finditer(text):
        literal = match.group("literal")
        line = text.count("\n", 0, match.start("literal")) + 1
        end = literal.rindex("/")
        yield Found(path, line, literal[1:end], "regex", literal[end + 1 :])
    for match in _BUILT.finditer(text):
        line = text.count("\n", 0, match.start("literal")) + 1
        yield Found(path, line, match.group("literal")[1:-1], "built", match.group("flags") or "")
    for match in _LABEL_SELECTOR.finditer(text):
        line = text.count("\n", 0, match.start("value")) + 1
        value, operator = match.group("value"), match.group("operator")
        if operator == "":
            yield Found(path, line, value, "string")
        else:
            prefix = "^" if operator == "^" else ""
            suffix = "$" if operator == "$" else ""
            yield Found(path, line, prefix + re.escape(value) + suffix, "regex")


def catalog_messages(path: Path) -> list[str]:
    """Every English message, as the catalog writes it (ICU syntax)."""
    messages: list[str] = []
    current: list[str] | None = None
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line.startswith("msgstr "):
            current = [line[len("msgstr ") :]]
            messages.append("")
        elif line.startswith('"') and current is not None:
            current.append(line)
        else:
            current = None
            continue
        messages[-1] = "".join(_unescape(part[1:-1]) for part in current if len(part) >= 2)
    return [message for message in messages if message]


class _Parser:
    """Expands an ICU message into every rendering, placeholders as holes."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.at = 0

    def renderings(self, plural: bool = False, inner: bool = False) -> list[str]:
        results = [""]
        while self.at < len(self.text):
            char = self.text[self.at]
            if char == "}" and inner:
                return results
            if char == "{":
                self.at += 1
                options = self._argument(plural)
                results = [head + tail for head in results for tail in options]
                continue
            if char == "'":
                literal = self._quoted(plural)
            elif char == "#" and plural:
                literal = _HOLE
                self.at += 1
            elif char == "<" and (tag := re.match(r"</?\d+/?>", self.text[self.at :])):
                literal = ""
                self.at += len(tag.group(0))
            else:
                literal = char
                self.at += 1
            results = [head + literal for head in results]
        return results

    def _quoted(self, plural: bool) -> str:
        following = self.text[self.at + 1 : self.at + 2]
        if following == "'":
            self.at += 2
            return "'"
        if following and following in "{}" + ("#" if plural else ""):
            end = self.text.find("'", self.at + 1)
            end = len(self.text) if end == -1 else end
            literal = self.text[self.at + 1 : end]
            self.at = end + 1
            return literal
        self.at += 1
        return "'"

    def _argument(self, plural: bool) -> list[str]:
        close = re.compile(r"\s*([^,}\s]+)\s*(?:,\s*([a-z]+)\s*)?(,|\})")
        match = close.match(self.text, self.at)
        if match is None:
            raise ValueError(f"unreadable ICU argument in {self.text!r}")
        self.at = match.end()
        kind = match.group(2)
        if match.group(3) == "}":
            return [_HOLE]
        if kind not in {"plural", "select", "selectordinal"}:
            self.at = self.text.index("}", self.at) + 1
            return [_HOLE]
        options: list[str] = []
        option = re.compile(r"\s*(?:offset:\d+\s*)?([^\s{}]+)\s*\{")
        while (found := option.match(self.text, self.at)) is not None:
            self.at = found.end()
            # `#` in a select inside a plural still stands for the plural's count.
            options.extend(self.renderings(plural=plural or kind != "select", inner=True))
            self.at += 1
        self.at = self.text.index("}", self.at) + 1
        return options


def renderings(messages: list[str]) -> list[str]:
    """Every rendering of every message, each placeholder a hole."""
    return sorted({text for message in messages for text in _Parser(message).renderings()})


def _normal(text: str) -> str:
    return " ".join(text.split()).casefold()


_NUMBER = re.compile(r"\d[\d,.]*")


class Catalog:
    def __init__(self, messages: list[str], fixture_names: frozenset[str]) -> None:
        self.renderings = renderings(messages)
        self.holed = [
            [_normal(part) for part in text.split(_HOLE)]
            for text in self.renderings
            if _HOLE in text
        ]
        self.whole = {_normal(text) for text in self.renderings if _HOLE not in text}
        self.fixtures = {_normal(name): name for name in fixture_names}
        self.samples = [
            (text.replace(_HOLE, fill), fill)
            for text in self.renderings
            for fill in ("2", *fixture_names)
            if fill == "2" or _HOLE in text
        ]
        self.used: set[str] = set()
        """Fixture names that made some spec string pass."""
        self._trial: set[str] = set()

    def _fills(self, value: str, depth: int) -> bool:
        """A placeholder holds a number, a fixture name or copy (itself filled once more)."""
        value = value.strip()
        if value in self.fixtures:
            self._trial.add(self.fixtures[value])
            return True
        if _NUMBER.fullmatch(value) or value == _SPEC_VALUE or value in self.whole:
            return True
        return depth > 0 and any(self._renders(value, parts, depth - 1) for parts in self.holed)

    def _renders(self, text: str, parts: list[str], depth: int = 1) -> bool:
        """`text` is `parts` joined by placeholders each holding a fill."""
        first, *rest = parts
        if not text.startswith(first):
            return False
        if not rest:
            return text == first
        remaining = text[len(first) :]
        following = rest[0]
        at = remaining.find(following, 1) if following else len(remaining)
        while at != -1:
            if self._fills(remaining[:at], depth) and self._renders(remaining[at:], rest, depth):
                return True
            if not following:
                return False
            at = remaining.find(following, at + 1)
        return False

    def has_string(self, text: str) -> bool:
        wanted = _normal(text)
        if wanted in self.fixtures:
            self._trial.add(self.fixtures[wanted])
            return True
        if wanted in self.whole:
            return True
        return any(self._renders(wanted, parts) for parts in self.holed)

    def has_regex(self, source: str, flags: str) -> bool:
        try:
            pattern = re.compile(source, re.IGNORECASE if "i" in flags else 0)
        except re.error:
            # JavaScript syntax Python does not read (`\p{...}`, say).
            return False
        for sample, fill in self.samples:
            if pattern.search(sample):
                if fill != "2":
                    self._trial.add(fill)
                return True
        return False

    def has(self, found: Found) -> bool:
        self._trial = set()
        if found.kind == "regex":
            passed = self.has_regex(found.source, found.flags)
        elif found.kind == "built":
            source = _unescape(found.source)
            # Any value may fill a `${...}`; with no letters around them there
            # is no copy to look for.
            passed = not _LETTER.search(_TEMPLATE_HOLE.sub("", source)) or self.has_regex(
                _TEMPLATE_HOLE.sub(".+?", source), found.flags
            )
        else:
            text = _unescape(found.source)
            if found.kind == "template":
                text = _TEMPLATE_HOLE.sub(_SPEC_VALUE, text)
            passed = self.has_string(text)
        if passed:
            self.used |= self._trial
        return passed


def check(
    specs: list[Path],
    catalog: Path,
    fixture_names: frozenset[str] = FIXTURE_NAMES,
    unchecked: frozenset[str] = UNCHECKED,
) -> list[str]:
    """Problems found, one line each; empty when every spec string is copy."""
    known = Catalog(catalog_messages(catalog), fixture_names)
    problems: list[str] = []
    passed_unchecked: set[str] = set()
    for spec in specs:
        for found in spec_strings(spec):
            if found.source in unchecked:
                passed_unchecked.add(found.source)
                continue
            if known.has(found):
                continue
            where = (
                found.path.relative_to(REPOSITORY)
                if found.path.is_relative_to(REPOSITORY)
                else found.path
            )
            problems.append(
                f"{where}:{found.line}: {found.kind} {found.source!r} is not in the English "
                "catalog; update the spec to the current copy, or list a fixture name"
            )
    problems.extend(
        f"{name!r} is listed but no spec uses it any more"
        for name in sorted((fixture_names - known.used) | (unchecked - passed_unchecked))
    )
    return problems


def main() -> int:
    problems = check(sorted(SPECS.glob("*.mjs")), CATALOG)
    for problem in problems:
        print(problem)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())

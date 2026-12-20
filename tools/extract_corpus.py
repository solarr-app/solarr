"""Extract NUnit [TestCase] parser fixtures from Sonarr/Radarr checkouts into YAML corpus files.

Usage:
    uv run python tools/extract_corpus.py <sonarr_checkout> <radarr_checkout>

Re-runnable: refreshes packages/parser/tests/corpus/{sonarr,radarr}/ from upstream
checkouts. Each YAML file corresponds to one upstream test fixture class; each test
method becomes a group with its cases mapped positionally onto the method's parameter
names. Values that cannot be represented as plain data (enum references, expressions)
are kept as {"$raw": "<C# token>"} so no information is silently dropped.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml

PARSER_TESTS_SUBDIR = Path("src/NzbDrone.Core.Test/ParserTests")
CORPUS_DIR = Path(__file__).resolve().parent.parent / "packages/parser/tests/corpus"

_METHOD_RE = re.compile(r"public\s+(?:static\s+)?\w+(?:<[^>]+>)?\s+(\w+)\s*\(([^)]*)\)")


def _git_head(repo: Path) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


class CSharpArgParser:
    """Parses the argument list of a [TestCase(...)] attribute."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.pos = 0

    def parse_args(self) -> tuple[list[Any], dict[str, Any]]:
        positional: list[Any] = []
        named: dict[str, Any] = {}
        while True:
            self._skip_ws()
            if self.pos >= len(self.text):
                break
            name = self._try_named_arg()
            value = self._parse_value()
            if name is not None:
                named[name] = value
            else:
                positional.append(value)
            self._skip_ws()
            if self.pos < len(self.text) and self.text[self.pos] == ",":
                self.pos += 1
            else:
                break
        return positional, named

    def _skip_ws(self) -> None:
        while self.pos < len(self.text) and self.text[self.pos] in " \t\r\n":
            self.pos += 1

    def _try_named_arg(self) -> str | None:
        m = re.match(r"(\w+)\s*[:=]\s*(?![=])", self.text[self.pos :])
        if m and not self.text[self.pos :].lstrip().startswith("new"):
            self.pos += m.end()
            return m.group(1)
        return None

    def _parse_value(self) -> Any:
        self._skip_ws()
        t = self.text
        i = self.pos
        if t[i] == '"':
            return self._parse_string(verbatim=False)
        if t.startswith('@"', i):
            self.pos += 1
            return self._parse_string(verbatim=True)
        if t.startswith("new", i):
            return self._parse_array()
        m = re.match(r"-?\d+\.\d+[dDfF]?", t[i:])
        if m:
            self.pos += m.end()
            return float(m.group(0).rstrip("dDfF"))
        m = re.match(r"-?\d+[lLuU]*(?![\w.])", t[i:])
        if m:
            self.pos += m.end()
            return int(re.sub(r"[lLuU]", "", m.group(0)))
        for lit, val in (("true", True), ("false", False), ("null", None)):
            if t.startswith(lit, i) and not (t[i + len(lit) : i + len(lit) + 1] or "").isalnum():
                self.pos += len(lit)
                return val
        # Anything else (enum member, expression): capture the raw token.
        depth = 0
        start = i
        while i < len(t):
            c = t[i]
            if c in "([{":
                depth += 1
            elif c in ")]}":
                depth -= 1
            elif c == "," and depth == 0:
                break
            i += 1
        self.pos = i
        return {"$raw": t[start:i].strip()}

    def _parse_string(self, verbatim: bool) -> str:
        t = self.text
        i = self.pos + 1  # past opening quote
        out: list[str] = []
        while i < len(t):
            c = t[i]
            if verbatim:
                if c == '"':
                    if t[i + 1 : i + 2] == '"':
                        out.append('"')
                        i += 2
                        continue
                    i += 1
                    break
                out.append(c)
                i += 1
            else:
                if c == "\\":
                    nxt = t[i + 1]
                    out.append({"n": "\n", "t": "\t", "r": "\r", "0": "\0"}.get(nxt, nxt))
                    i += 2
                elif c == '"':
                    i += 1
                    break
                else:
                    out.append(c)
                    i += 1
        self.pos = i
        return "".join(out)

    def _parse_array(self) -> list[Any]:
        t = self.text
        # `new string[0]` / `new Type[n]` without initializer: no brace follows.
        m = re.match(r"new\s+\w+\s*\[\s*(\d+)\s*\](?!\s*\{)", t[self.pos :])
        if m:
            self.pos += m.end()
            if m.group(1) == "0":
                return []
            return [{"$raw": m.group(0)}]
        brace = t.index("{", self.pos)
        depth = 1
        i = brace + 1
        while i < len(t) and depth:
            if t[i] == "{":
                depth += 1
            elif t[i] == "}":
                depth -= 1
            elif t[i] == '"':
                sub = CSharpArgParser(t)
                sub.pos = i
                sub._parse_string(verbatim=t[i - 1] == "@")
                i = sub.pos
                continue
            i += 1
        inner = t[brace + 1 : i - 1]
        self.pos = i
        if not inner.strip():
            return []
        items, _ = CSharpArgParser(inner).parse_args()
        return items


def _find_attribute_spans(text: str) -> list[tuple[str, int]]:
    """Return (args_text, end_offset) for every [TestCase(...)] in the file."""
    spans: list[tuple[str, int]] = []
    for m in re.finditer(r"\[TestCase\s*\(", text):
        # Skip commented-out attributes: upstream disabled these, they are not truth.
        line_start = text.rfind("\n", 0, m.start()) + 1
        if text[line_start : m.start()].lstrip().startswith("//"):
            continue
        i = m.end()
        depth = 1
        while i < len(text) and depth:
            c = text[i]
            if c == '"':
                sub = CSharpArgParser(text)
                sub.pos = i
                sub._parse_string(verbatim=text[i - 1] == "@")
                i = sub.pos
                continue
            if c == "(":
                depth += 1
            elif c == ")":
                depth -= 1
            i += 1
        spans.append((text[m.end() : i - 1], i))
    return spans


def _param_names(sig: str) -> list[str]:
    names = []
    for part in re.split(r",(?![^<(]*[>)])", sig):
        part = part.split("=")[0].strip()
        if not part:
            continue
        names.append(part.split()[-1].lstrip("@"))
    return names


def extract_file(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    methods = [(m.start(), m.group(1), _param_names(m.group(2))) for m in _METHOD_RE.finditer(text)]
    groups: dict[str, dict[str, Any]] = {}
    for args_text, end in _find_attribute_spans(text):
        method = next(((name, params) for start, name, params in methods if start > end), None)
        positional, named = CSharpArgParser(args_text).parse_args()
        test_name = named.pop("TestName", None)
        name: str
        params: list[str]
        if method is None:
            name, params = "_unattached", []
        else:
            name, params = method
        group = groups.setdefault(name, {"params": params, "cases": []})
        case: dict[str, Any] = {}
        for idx, value in enumerate(positional):
            key = params[idx] if idx < len(params) else f"arg{idx}"
            case[key] = value
        case.update(named)
        if test_name is not None:
            case["$test_name"] = test_name
        group["cases"].append(case)
    return groups


def snake(name: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()


def main() -> None:
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    total = {}
    for label, arg in (("sonarr", sys.argv[1]), ("radarr", sys.argv[2])):
        repo = Path(arg).resolve()
        commit = _git_head(repo)
        out_dir = CORPUS_DIR / label
        out_dir.mkdir(parents=True, exist_ok=True)
        for old in out_dir.glob("*.yaml"):
            old.unlink()
        count = 0
        for cs in sorted((repo / PARSER_TESTS_SUBDIR).glob("*.cs")):
            groups = extract_file(cs)
            n = sum(len(g["cases"]) for g in groups.values())
            if not n:
                continue
            count += n
            doc = {
                "source": {
                    "project": label,
                    "commit": commit,
                    "file": str(PARSER_TESTS_SUBDIR / cs.name),
                },
                "groups": groups,
            }
            out = out_dir / f"{snake(cs.stem)}.yaml"
            out.write_text(
                yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=200),
                encoding="utf-8",
            )
            print(f"{label}/{out.name}: {n} cases")
        total[label] = count
    print(f"\nTotals: {total} (combined {sum(total.values())})")


if __name__ == "__main__":
    main()

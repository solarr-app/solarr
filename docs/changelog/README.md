# Unreleased changes

Each user-facing change adds its own file here, so that two pull requests never
edit the same lines. A release moves them all into
[CHANGELOG.md](../../CHANGELOG.md); do not edit that file in a feature or fix.

Name the file after the change, `failed-import-regrab.md`, and give it one or more
of the headings `Added`, `Changed`, `Deprecated`, `Removed`, `Fixed` and `Security`:

```markdown
### Fixed

- What a user notices, in one to three sentences.
```

Start a breaking change with `**Breaking:**` and say what the user must do. Write
links as seen from the repository root (`docs/setup.md`), where the text ends up.
Correct an unreleased entry in its own file. Internal changes need no entry.

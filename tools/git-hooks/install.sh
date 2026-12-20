#!/usr/bin/env bash
# Point this clone's git hooks at the versioned hooks in tools/git-hooks.
set -euo pipefail
repo_root=$(git rev-parse --show-toplevel)
cd "$repo_root"
git config core.hooksPath tools/git-hooks
echo "core.hooksPath -> tools/git-hooks"

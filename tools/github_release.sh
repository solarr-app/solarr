#!/usr/bin/env bash
# Create the GitHub Release for an application tag from its changelog section.
#   tools/github_release.sh v0.3.1            create it (needs gh and GH_TOKEN)
#   tools/github_release.sh --notes v0.3.1    only print the notes
set -euo pipefail

only_notes=false
if [[ "${1:-}" == --notes ]]; then
    only_notes=true
    shift
fi
tag=${1:?usage: github_release.sh [--notes] vX.Y.Z}
version=${tag#v}
repository=${GITHUB_REPOSITORY:-solarr-app/solarr}

# Release pages do not resolve links relative to the repository.
notes=$(awk -v heading="## [$version]" '
    index($0, "## [") == 1 { found = index($0, heading) == 1; next }
    found
' CHANGELOG.md | sed -E "s#\]\((docs/[^)]*)\)#](https://github.com/$repository/blob/$tag/\1)#g")

if [[ -z "${notes//[[:space:]]/}" ]]; then
    echo "CHANGELOG.md has no section for $version" >&2
    exit 1
fi
if $only_notes; then
    printf '%s\n' "$notes"
    exit 0
fi

options=(--verify-tag --title "Solarr $version")
if [[ "$version" =~ (a|b|rc)[0-9]+$ ]]; then
    options+=(--prerelease)
fi
gh release create "$tag" "${options[@]}" --notes-file - <<<"$notes"

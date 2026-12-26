#!/usr/bin/env bash
# Tag the commit that released the newest version in CHANGELOG.md, and announce it.
#   tools/tag_release.sh             tag and release (needs gh, GH_TOKEN and push access)
#   tools/tag_release.sh --version   only check the newest heading and print its version
#
# Safe to run again: a version that is tagged keeps its tag, and one that is
# tagged but was never announced gets its GitHub Release.
set -euo pipefail

# Release tags can be neither moved nor deleted, so anything unexpected stops
# before the tag is pushed.
fail() {
    echo "tag_release: $1" >&2
    exit 1
}

pattern='^## \[([0-9]+\.[0-9]+\.[0-9]+((a|b|rc)[0-9]+)?)\] - [0-9]{4}-[0-9]{2}-[0-9]{2}$'
headings=$(awk 'index($0, "## [") == 1' CHANGELOG.md)
newest=$(sed -n 1p <<<"$headings")
[[ "$newest" =~ $pattern ]] ||
    fail "the newest CHANGELOG.md heading is not '## [X.Y.Z] - YYYY-MM-DD': $newest"
version=${BASH_REMATCH[1]}
previous=$(sed -n 2p <<<"$headings")
if [[ "$previous" =~ $pattern ]]; then
    # `sort -V` puts `~` before the end of a word: 0.4.0~rc1 comes before 0.4.0.
    order=$(printf '%s\n' "${BASH_REMATCH[1]}" "$version" | sed -E 's/(a|b|rc)/~\1/' | sort -uV | sed 's/~//')
    [[ "$order" == "${BASH_REMATCH[1]}"$'\n'"$version" ]] ||
        fail "$version is not newer than ${BASH_REMATCH[1]}, the version below it"
fi
if [[ "${1:-}" == --version ]]; then
    echo "$version"
    exit 0
fi

tag=v$version
github_release=$(dirname "$0")/github_release.sh
tagged=$(git ls-remote --tags origin "refs/tags/$tag")
if [[ -n "$tagged" ]]; then
    echo "$tag exists"
else
    bash "$github_release" --notes "$tag" >/dev/null
    # Not simply HEAD: after a failed run, HEAD can be a later correction with
    # other changes merged in between. A shallow clone would hide the commit.
    [[ $(git rev-parse --is-shallow-repository) == false ]] || fail "needs the full history"
    commit=$(git log -1 --format=%H -S"## [$version]" -- CHANGELOG.md)
    [[ -n "$commit" ]] || fail "no commit adds a section for $version"
    unreleased=$(git ls-tree --name-only "$commit" docs/changelog/ | sed '\#/README\.md$#d')
    [[ -z "$unreleased" ]] ||
        fail "$commit releases $version but still holds unreleased entries: $unreleased"
    git tag -a "$tag" -m "Solarr $version" "$commit"
    git push origin "refs/tags/$tag"
fi

released=$(gh release list --limit 1000 --json tagName --jq '.[].tagName')
if grep -qxF -- "$tag" <<<"$released"; then
    echo "$tag is already released"
else
    bash "$github_release" "$tag"
fi

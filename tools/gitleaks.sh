#!/usr/bin/env bash
# Run gitleaks with this repository's .gitleaks.toml: natively when it is
# installed, otherwise from its pinned container image.
#
#   tools/gitleaks.sh dir PATH    scan the files under PATH
#   tools/gitleaks.sh stdin       scan text piped in
#
# Exit status is gitleaks': 0 clean, 3 leaks found. 127 means neither gitleaks
# nor Docker is available.
set -euo pipefail

image="ghcr.io/gitleaks/gitleaks:v8.30.1@sha256:c00b6bd0aeb3071cbcb79009cb16a60dd9e0a7c60e2be9ab65d25e6bc8abbb7f"
config="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/.gitleaks.toml"
options=(--no-banner --redact --exit-code 3)

mode="${1:-}"
case "$mode" in
    dir) path="$(cd "${2:?usage: tools/gitleaks.sh dir PATH}" && pwd)" ;;
    stdin) ;;
    *) sed -n '2,10p' "$0"; exit 2 ;;
esac

if command -v gitleaks >/dev/null 2>&1; then
    case "$mode" in
        dir) exec gitleaks dir "$path" --config "$config" "${options[@]}" ;;
        stdin) exec gitleaks stdin --config "$config" "${options[@]}" ;;
    esac
fi
if ! command -v docker >/dev/null 2>&1 || ! docker info >/dev/null 2>&1; then
    echo "gitleaks: neither gitleaks nor a running Docker is available" >&2
    exit 127
fi
run=(docker run --rm -i --user "$(id -u):$(id -g)" -v "$config:/config.toml:ro")
case "$mode" in
    dir) exec "${run[@]}" -v "$path:/scan:ro" "$image" dir /scan --config /config.toml "${options[@]}" ;;
    stdin) exec "${run[@]}" "$image" stdin --config /config.toml "${options[@]}" ;;
esac

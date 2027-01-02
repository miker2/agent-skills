#!/bin/sh
# Fail if skills/ changed but the version in plugin.json is not higher than on the base branch.
#
#   scripts/check_version_bump.sh [--staged] [base-ref]     (default base: origin/main)
#
# --staged checks what is about to be committed (pre-commit hook); otherwise HEAD is checked (CI).
set -eu

staged=0
if [ "${1:-}" = "--staged" ]; then staged=1; shift; fi
base=${1:-origin/main}

if ! fork=$(git merge-base "$base" HEAD 2>/dev/null); then
    echo "version check: cannot compare with '$base'; run 'git fetch origin'." >&2
    [ "$staged" = 1 ] && exit 0   # do not block offline commits; CI still checks
    exit 1
fi

version() {
    git show "$1:plugin.json" | sed -n 's/^ *"version": *"\([0-9][0-9]*\.[0-9][0-9]*\.[0-9][0-9]*\)".*/\1/p'
}

if [ "$staged" = 1 ]; then
    changed=$(git diff --cached --name-only "$fork" -- skills)
    new=$(version "")
else
    changed=$(git diff --name-only "$fork" HEAD -- skills)
    new=$(version HEAD)
fi
[ -n "$changed" ] || exit 0

old=$(version "$base")
if [ -z "$old" ] || [ -z "$new" ]; then
    echo "version check: plugin.json needs a \"version\" of the form X.Y.Z." >&2
    exit 1
fi

if ! printf '%s %s\n' "$old" "$new" | awk '{
    split($1, a, "."); split($2, b, ".")
    for (i = 1; i <= 3; i++) if (a[i] + 0 != b[i] + 0) exit !(b[i] + 0 > a[i] + 0)
    exit 1 }'
then
    echo "version check: skills/ changed, but plugin.json is $new and $base has $old." >&2
    echo "Raise \"version\" in plugin.json: patch for fixes, minor for new checks or skills, major for breaking changes." >&2
    exit 1
fi

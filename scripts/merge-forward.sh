#!/usr/bin/env bash
# Merge each of post 1's part branches into the next one.
# Use after fixing a bug on an earlier part branch. Always merges, never rebases,
# so links to older commits keep working. Stops at the first conflict.
#
# main is not merged: there, the same code lives in posts/01-audit-agent/. Bring the
# fix over with the command this script prints at the end.
set -euo pipefail

BRANCHES=(
  part-1-first-agent
  part-2-tools-and-permissions
  part-3-custom-tools
  part-4-external-mcp
  part-5-validation
)

if [[ -n "$(git status --porcelain)" ]]; then
  echo "merge-forward: working tree is not clean; commit or stash first" >&2
  exit 1
fi

start="$(git rev-parse --abbrev-ref HEAD)"
git fetch origin

for ((i = 1; i < ${#BRANCHES[@]}; i++)); do
  from="${BRANCHES[i-1]}"
  to="${BRANCHES[i]}"
  if ! git rev-parse --verify --quiet "origin/${to}" >/dev/null; then
    echo "merge-forward: origin/${to} does not exist yet; stopping at ${from}"
    break
  fi
  echo "== ${from} -> ${to}"
  git switch "${to}"
  git merge --ff-only "origin/${to}"
  git merge --no-ff --no-edit "${from}"
done

git switch "${start}"
echo "merge-forward: done. Review, run the tests on each branch, then push them."
echo "Then, on a branch from main, copy the fix into post 1's folder:"
echo "  git diff origin/part-5-validation part-5-validation -- src tests docs examples pyproject.toml uv.lock \\"
echo "    | git apply --directory=posts/01-audit-agent"

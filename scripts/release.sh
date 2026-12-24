#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
branch=$(git branch --show-current)
case "$branch" in develop/*|feature/*) ;; *) echo "Use a development branch"; exit 1;; esac
git diff --check
git status --short
echo "Review changes and commit explicitly. No automatic upload or merge."

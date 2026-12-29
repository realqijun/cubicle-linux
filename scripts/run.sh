#!/usr/bin/env bash
# Compatibility with the original scripts/run.sh PROJECT "TASK" and log commands.
set -eu
repo=$(cd "$(dirname "$0")/.." && pwd)
case "${1:-}" in
  log) exec python3 "$repo/cubicle.py" "$@" ;;
  *)   exec python3 "$repo/cubicle.py" run "$@" ;;
esac

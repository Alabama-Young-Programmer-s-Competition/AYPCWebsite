#!/bin/sh
# Connect only to a verified organizer backend. The Python client prompts for the secret.
set -eu
cd "$(dirname "$0")/.."
case "${1-}" in
    ""|--preflight) ;;
    *) echo 'Usage: sh scripts/start-site-worker.sh [--preflight]' >&2; exit 2 ;;
esac
printf 'Verified AYPC backend HTTPS origin (no /api/v1): '
IFS= read -r origin
case "$origin" in
    https://?*) ;;
    *) echo 'An HTTPS origin is required.' >&2; exit 2 ;;
esac
exec judge_worker/.venv/bin/python -m judge_worker.worker --site "$origin" --llvm judge_worker/.llvm --reviewed-java "$@"

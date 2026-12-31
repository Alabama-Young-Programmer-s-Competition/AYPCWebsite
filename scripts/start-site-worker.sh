#!/bin/sh
# Connect only to a verified organizer backend. The Python client prompts for the secret.
set -eu
cd "$(dirname "$0")/.."
java_mode=--reviewed-java
if [ "${1-}" = "--managed-java" ]; then
    java_mode=
    shift
fi
case "${1-}" in
    ""|--preflight) ;;
    *) echo 'Usage: sh scripts/start-site-worker.sh [--managed-java] [--preflight]' >&2; exit 2 ;;
esac
printf 'Verified AYPC backend HTTPS origin (no /api/v1): '
IFS= read -r origin
case "$origin" in
    https://?*) ;;
    *) echo 'An HTTPS origin is required.' >&2; exit 2 ;;
esac
exec judge_worker/.venv/bin/python -m judge_worker.worker --site "$origin" --llvm judge_worker/.llvm ${java_mode:+"$java_mode"} "$@"

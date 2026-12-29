#!/bin/sh
set -eu

if [ "$#" -gt 1 ] || { [ "$#" -eq 1 ] && [ "$1" != "--once" ]; }; then
    printf '%s\n' 'Usage: sh scripts/run-judge-worker.sh [--once]' >&2
    exit 2
fi

case "${BACKEND_URL-}" in
    https://?*) ;;
    *) printf '%s\n' 'Set BACKEND_URL to the HTTPS origin of the AYPC backend.' >&2; exit 2 ;;
esac

worker_secret="${WORKER_SECRET-}"
if [ "${#worker_secret}" -lt 32 ]; then
    printf '%s\n' 'Set WORKER_SECRET to the same secret used on the AYPC backend (at least 32 characters).' >&2
    exit 2
fi

endpoint="${BACKEND_URL%/}/api/v1/judging/reconcile"

reconcile() {
    # Read the authorization header from stdin so the secret stays out of curl's arguments.
    printf 'Authorization: Bearer %s\n' "$worker_secret" |
        curl --fail --silent --show-error --connect-timeout 5 --max-time 25 \
            --request POST --header @- "$endpoint"
}

if [ "${1-}" = "--once" ]; then
    reconcile
    printf '\n'
    exit 0
fi

printf '%s\n' 'AYPC judging worker running. Press Ctrl+C to stop.'
while true; do
    if reconcile; then
        printf '\n'
        sleep 3
    else
        printf '%s\n' 'Judging request failed. Retrying in 15 seconds.' >&2
        sleep 15
    fi
done

#!/usr/bin/env bash
set -euo pipefail

if [[ $# != 2 ]]; then
    printf 'Usage: %s JOB.yaml SITE_URL\n' "$0" >&2
    exit 2
fi

job_file=$1
site_url=${2%/}
if [[ ! -f "$job_file" || ! -r "$job_file" ]]; then
    printf 'Cannot read job YAML: %s\n' "$job_file" >&2
    exit 2
fi
if [[ "$site_url" != http://?* && "$site_url" != https://?* ]]; then
    printf 'SITE_URL must be an HTTP or HTTPS base URL.\n' >&2
    exit 2
fi
for dependency in curl jq; do
    command -v "$dependency" >/dev/null || { printf '%s is required.\n' "$dependency" >&2; exit 1; }
done

if ! submission=$(curl --fail-with-body --silent --show-error --max-time 15 \
    --header 'Content-Type: application/x-yaml' \
    --data-binary "@$job_file" -- "$site_url/jobs"); then
    printf 'Job submission failed: %s\n' "$submission" >&2
    exit 1
fi
if ! job_id=$(jq -er '.job_id | select(type == "string" and length > 0) | @uri' <<< "$submission"); then
    printf 'Submission did not return a job ID: %s\n' "$submission" >&2
    exit 1
fi

if ! scheduled=$(curl --fail-with-body --silent --show-error --max-time 15 \
    --request POST -- "$site_url/jobs/$job_id/start"); then
    printf 'Job %s was submitted but could not be queued: %s\n' "$job_id" "$scheduled" >&2
    exit 1
fi
printf '%s\n' "$scheduled"
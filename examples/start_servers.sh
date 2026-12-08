#!/usr/bin/env bash
# Starts UML and NYU servers
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
source .venv/bin/activate

SITE_ID=UML python -m uvicorn src.hilarious.server:app --port 8000 &
uml_pid=$!

SITE_ID=NYU python -m uvicorn src.hilarious.server:app --port 8001 &
nyu_pid=$!

cleanup() {
    kill "$uml_pid" "$nyu_pid" 2>/dev/null || true
    wait "$uml_pid" "$nyu_pid" 2>/dev/null || true
}

trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

wait -n "$uml_pid" "$nyu_pid"
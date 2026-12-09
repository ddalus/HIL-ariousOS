#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."

pids=()
cleanup() {
    if (( ${#pids[@]} > 0 )); then
        kill "${pids[@]}" 2>/dev/null || true
        wait "${pids[@]}" 2>/dev/null || true
    fi
}

trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

DIRECTORY_URL="http://127.0.0.1:${DIRECTORY_PORT:-8002}" \
    no_proxy="127.0.0.1,${no_proxy:-${NO_PROXY:-localhost}}" \
    .venv/bin/python src/hilarious_webui/app.py &
web_pid=$!
pids+=("$web_pid")

sleep 1
if ! kill -0 "$web_pid" 2>/dev/null; then
    printf 'The web UI exited during startup. Make sure Flask is installed in .venv.\n' >&2
    exit 1
fi

bash examples/start_servers.sh &
pids+=("$!")
wait -n
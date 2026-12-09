#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
source .venv/bin/activate

# Check if curl and jq are installed
for dependency in curl jq; do
    command -v "$dependency" >/dev/null || { printf '%s is required.\n' "$dependency" >&2; exit 1; }
done

directory_port=${DIRECTORY_PORT:-8002}
uml_port=${UML_PORT:-8000}
nyu_port=${NYU_PORT:-8001}
export DIRECTORY_URL="http://127.0.0.1:$directory_port"
export no_proxy="127.0.0.1,${no_proxy:-${NO_PROXY:-localhost}}"
unset RESOURCES_DIR

uml_url="http://127.0.0.1:$uml_port"
nyu_url="http://127.0.0.1:$nyu_port"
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

wait_for_endpoint() {
    local url=$1 pid=$2 attempt
    for ((attempt = 0; attempt < 50; attempt++)); do
        if ! kill -0 "$pid" 2>/dev/null; then
            break
        fi
        if curl --fail --silent --max-time 1 "$url" >/dev/null; then
            return
        fi
        sleep 0.2
    done
    printf 'Server did not become ready: %s\n' "$url" >&2
    return 1
}

python -m uvicorn src.hilarious.directory:app --host 127.0.0.1 --port "$directory_port" &
directory_pid=$!
pids+=("$directory_pid")
wait_for_endpoint "$DIRECTORY_URL/get_list" "$directory_pid"

SITE_ID=UML SITE_URL="$uml_url" RESOURCE_FILE="$PWD/examples/resources_uml.json" \
    python -m uvicorn src.hilarious.server:app --host 127.0.0.1 --port "$uml_port" &
uml_pid=$!
pids+=("$uml_pid")

SITE_ID=NYU SITE_URL="$nyu_url" RESOURCE_FILE="$PWD/examples/resources_nyu.json" \
    python -m uvicorn src.hilarious.server:app --host 127.0.0.1 --port "$nyu_port" &
nyu_pid=$!
pids+=("$nyu_pid")

wait_for_endpoint "$uml_url/site_id" "$uml_pid"
wait_for_endpoint "$nyu_url/site_id" "$nyu_pid"
if ! curl --fail --silent --show-error --max-time 2 "$DIRECTORY_URL/get_list" |
    jq -e --arg uml "$uml_url/" --arg nyu "$nyu_url/" '
        any(.[]; .site_id == "UML" and .base_url == $uml) and
        any(.[]; .site_id == "NYU" and .base_url == $nyu)
    ' >/dev/null; then
    printf 'UML and NYU did not both register with the directory.\n' >&2
    exit 1
fi

printf 'Directory: %s\nUML:       %s\nNYU:       %s\n' "$DIRECTORY_URL" "$uml_url" "$nyu_url"

next_heartbeat=$((SECONDS + 25))
while true; do
    for pid in "${pids[@]}"; do
        if ! kill -0 "$pid" 2>/dev/null; then
            printf 'Server process %s exited.\n' "$pid" >&2
            exit 1
        fi
    done
    if (( SECONDS >= next_heartbeat )); then
        for site_id in UML NYU; do
            curl --fail --silent --show-error --max-time 2 \
                --header 'Content-Type: application/json' \
                --data-binary "{\"site_id\":\"$site_id\"}" "$DIRECTORY_URL/heartbeat" >/dev/null ||
                printf 'Directory heartbeat failed for %s, sending manual heartbeat.\n' "$site_id" >&2
        done
        next_heartbeat=$((SECONDS + 25))
    fi
    sleep 1
done
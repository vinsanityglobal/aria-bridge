#!/bin/sh
set -eu
cd "$(dirname "$0")"
trial=$(mktemp -d)
export PULSE_DB="$trial/ledger.db" HOST=127.0.0.1 PORT="${PULSE_DEMO_PORT:-18080}"
export PULSE_BUYER_TOKEN="$(python -c 'import secrets; print(secrets.token_hex(32))')"
unset ALL_PROXY all_proxy
export NO_PROXY=127.0.0.1
python seller.py >"$trial/server.log" 2>&1 &
pid=$!
trap 'kill "$pid" 2>/dev/null || true; rm -rf "$trial"' EXIT
url="http://127.0.0.1:$PORT"
for attempt in $(seq 1 100); do
    if curl -fsS "$url/health" >/dev/null 2>&1; then break; fi
    if ! kill -0 "$pid" 2>/dev/null; then cat "$trial/server.log" >&2; exit 1; fi
    sleep 0.1
done
python buyer.py "$url/mcp"

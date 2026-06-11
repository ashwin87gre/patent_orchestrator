#!/usr/bin/env bash
#
# Patent pipeline orchestration: starts/stops/checks the four services that
# turn an invention idea into patent claims plus per-claim prior-art matches.
#
#   search       :8000   patent-search-app
#   summary      :8001   patent_summary_generation_service
#   description  :8002   patent-description-service
#   claims       :8003   patent_claim_generation_service
#
# Service paths are resolved relative to this script's location: every service
# is expected to live as a SUBDIRECTORY of the directory holding this script.
# Override via SEARCH_DIR / SUMMARY_DIR / DESCRIPTION_DIR / CLAIM_DIR if your
# layout differs.
#
# Usage:
#   ./pipeline.sh start    launch all four services in the background
#   ./pipeline.sh stop     kill the services started via this script
#   ./pipeline.sh status   show which services are currently reachable
#
# Required env (start only):
#   COHERE_API_KEY   used by all four services
#   SERPAPI_KEY      used by patent-search-app for Google Patents lookups

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

SEARCH_DIR="${SEARCH_DIR:-$SCRIPT_DIR/patent-search-app}"
SUMMARY_DIR="${SUMMARY_DIR:-$SCRIPT_DIR/patent_summary_generation_service}"
DESCRIPTION_DIR="${DESCRIPTION_DIR:-$SCRIPT_DIR/patent-description-service}"
CLAIM_DIR="${CLAIM_DIR:-$SCRIPT_DIR/patent_claim_generation_service}"

LOG_DIR="${LOG_DIR:-/tmp/patent_pipeline_logs}"
PID_FILE="${PID_FILE:-/tmp/patent_pipeline.pids}"

usage() {
    cat <<EOF
Usage: $0 [start|stop|status]

  start   - launch all four services in the background (default)
  stop    - kill services whose PIDs are recorded in $PID_FILE
  status  - probe each service's /openapi.json and report up/down

Required env (start only):
  COHERE_API_KEY   used by all four services
  SERPAPI_KEY      used by patent-search-app

Logs land in $LOG_DIR/{search,summary,description,claims}.log
EOF
    exit 1
}

cmd="${1:-start}"

cmd_stop() {
    if [ ! -f "$PID_FILE" ]; then
        echo "No PID file at $PID_FILE; nothing to stop."
        return 0
    fi
    local killed=0
    while read -r pid; do
        if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
            kill "$pid" 2>/dev/null && {
                echo "  killed pid $pid"
                killed=$((killed + 1))
            }
        fi
    done < "$PID_FILE"
    rm -f "$PID_FILE"
    echo "Stopped $killed service(s)."
}

cmd_status() {
    local any_down=0
    for entry in "search:8000" "summary:8001" "description:8002" "claims:8003"; do
        local name="${entry%:*}"
        local port="${entry#*:}"
        if curl -sf --max-time 2 "http://localhost:$port/openapi.json" >/dev/null 2>&1; then
            printf "  %-12s :%-5s UP\n"   "$name" "$port"
        else
            printf "  %-12s :%-5s DOWN\n" "$name" "$port"
            any_down=1
        fi
    done
    return $any_down
}

cmd_start() {
    : "${COHERE_API_KEY:?COHERE_API_KEY must be exported (used by all four services)}"
    : "${SERPAPI_KEY:?SERPAPI_KEY must be exported (used by patent-search-app for Google Patents lookups)}"

    local d
    for d in "$SEARCH_DIR" "$SUMMARY_DIR" "$DESCRIPTION_DIR" "$CLAIM_DIR"; do
        if [ ! -d "$d" ]; then
            echo "ERROR: missing service directory: $d" >&2
            exit 1
        fi
        if [ ! -f "$d/server.py" ]; then
            echo "ERROR: $d does not contain server.py" >&2
            exit 1
        fi
    done

    local p
    for p in 8000 8001 8002 8003; do
        if ss -tln 2>/dev/null | awk '{print $4}' | grep -Eq "[:.]${p}$"; then
            echo "ERROR: port $p is already in use. Run '$0 stop' or kill the process holding it, then retry." >&2
            exit 1
        fi
    done

    mkdir -p "$LOG_DIR"
    : > "$PID_FILE"

    start_one() {
        local name="$1" dir="$2" port="$3"
        echo "Starting $name on :$port (cwd=$dir)"
        ( cd "$dir" && exec uvicorn server:app --host 0.0.0.0 --port "$port" ) \
            > "$LOG_DIR/$name.log" 2>&1 &
        echo "$!" >> "$PID_FILE"
    }

    start_one search      "$SEARCH_DIR"      8000
    start_one summary     "$SUMMARY_DIR"     8001
    start_one description "$DESCRIPTION_DIR" 8002
    start_one claims      "$CLAIM_DIR"       8003

    wait_ready() {
        local name="$1" port="$2"
        local i
        for i in $(seq 1 30); do
            if curl -sf --max-time 2 "http://localhost:$port/openapi.json" >/dev/null 2>&1; then
                echo "  $name (:$port) ready"
                return 0
            fi
            sleep 1
        done
        echo "  $name (:$port) FAILED to become ready within 30s; check $LOG_DIR/$name.log"
        return 1
    }

    echo
    local failed=0
    wait_ready search      8000 || failed=1
    wait_ready summary     8001 || failed=1
    wait_ready description 8002 || failed=1
    wait_ready claims      8003 || failed=1

    echo
    if [ "$failed" -eq 0 ]; then
        echo "All four services running."
    else
        echo "Some services failed to start; see $LOG_DIR for details."
    fi
    echo "  PIDs:    $(tr '\n' ' ' < "$PID_FILE")"
    echo "  Logs:    $LOG_DIR/{search,summary,description,claims}.log"
    echo "  Status:  $0 status"
    echo "  Stop:    $0 stop"
    return $failed
}

case "$cmd" in
    start)  cmd_start  ;;
    stop)   cmd_stop   ;;
    status) cmd_status ;;
    -h|--help|help) usage ;;
    *)      usage      ;;
esac

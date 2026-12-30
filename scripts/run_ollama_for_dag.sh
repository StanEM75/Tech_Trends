#!/bin/bash
# Invoked at 07:00 by the user LaunchAgent. Only manage our own process.
set -eu
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
database="${1:?Expected the Tech Trends Postgres container name}"
if curl --silent --fail --max-time 3 http://127.0.0.1:11434/api/version >/dev/null; then
    echo "An existing Ollama server is independently managed."
    exit 0
fi

day=$(TZ=Europe/Paris date +%F)
ollama serve &
server=$!
cleanup() {
    trap - EXIT INT TERM
    kill "$server" 2>/dev/null || true
    wait "$server" 2>/dev/null || true
}
trap cleanup EXIT
trap 'exit 1' INT TERM
echo "Started Ollama for the scheduled rag_pipeline run on $day."
last_seen=0
while kill -0 "$server" 2>/dev/null; do
    # Match the Paris schedule even if Docker starts late or the Mac wakes up.
    state=$(docker exec "$database" psql -X -U postgres -d postgres -At -v ON_ERROR_STOP=1 -c "
        SELECT state FROM dag_run
        WHERE dag_id = 'rag_pipeline' AND run_type = 'scheduled'
          AND (run_after AT TIME ZONE 'Europe/Paris')::date = DATE '$day'
        ORDER BY run_after DESC LIMIT 1" 2>/dev/null) || state=unavailable
    case "$state" in
        success|failed)
            echo "Scheduled run ended with state $state. Stopping Ollama."
            exit 0 ;;
        running) last_seen=$SECONDS ;;
    esac
    # Bound waiting for a missing run or an unreachable scheduler only.
    if (( SECONDS - last_seen >= 3600 )); then
        echo "No running DAG observed for an hour. Stopping Ollama." >&2
        exit 1
    fi
    sleep 10
done
echo "Ollama exited unexpectedly." >&2
exit 1

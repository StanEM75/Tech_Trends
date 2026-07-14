#!/bin/bash

OLLAMA_BIN="/usr/local/bin/ollama"
LOG_DIR="$HOME/Library/Logs"

mkdir -p "$LOG_DIR"

"$OLLAMA_BIN" serve >> "$LOG_DIR/ollama-scheduled.log" 2>&1 &
OLLAMA_PID=$!

cleanup() {
    trap - EXIT INT TERM

    if kill -0 "$OLLAMA_PID" 2>/dev/null; then
        kill "$OLLAMA_PID"
        wait "$OLLAMA_PID" 2>/dev/null
    fi
}

trap cleanup EXIT INT TERM

END_TIME=$((SECONDS + 3600))

# Les attentes courtes permettent de traiter SIGTERM immédiatement.
while ((SECONDS < END_TIME)); do
    if ! kill -0 "$OLLAMA_PID" 2>/dev/null; then
        exit 1
    fi

    sleep 1
done

cleanup
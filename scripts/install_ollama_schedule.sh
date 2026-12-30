#!/bin/bash
# Install outside Documents so launchd can read the supervisor on macOS.
set -eu
root=$(cd "$(dirname "$0")/.." && pwd -P)
label=com.techtrends.ollama
domain="gui/$(id -u)"
folder="$HOME/Library/Application Support/TechTrends"
agent="$HOME/Library/LaunchAgents/$label.plist"
project=""
for container in $(docker ps --filter label=com.docker.compose.service=scheduler --format '{{.Names}}'); do
    source_path=$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/opt/tech-trends/src"}}{{.Source}}{{end}}{{end}}' "$container")
    if [[ "$source_path" == "$root/src" ]]; then
        project=$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project"}}' "$container")
        break
    fi
done
if [[ -z "$project" ]]; then
    echo "Start the Tech Trends Astro project before installing." >&2
    exit 1
fi
database=$(docker ps --filter "label=com.docker.compose.project=$project" --filter label=com.docker.compose.service=postgres --format '{{.Names}}')
[[ -n "$database" ]] || { echo "Postgres container not found." >&2; exit 1; }
umask 077
mkdir -p "$folder" "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"
install -m 700 "$root/scripts/run_ollama_for_dag.sh" "$folder/run.sh"
python3 - "$folder" "$database" "$label" <<'PY'
import plistlib
import sys
from pathlib import Path

folder, database, label = sys.argv[1:]
log = str(Path.home() / "Library/Logs/ollama-scheduled.log")
config = {
    "Label": label,
    "ProgramArguments": ["/bin/bash", f"{folder}/run.sh", database],
    "StartCalendarInterval": {"Hour": 7, "Minute": 0},
    "StandardOutPath": log,
    "StandardErrorPath": log,
}
(Path(folder) / "agent.plist").write_bytes(plistlib.dumps(config))
PY
plutil -lint "$folder/agent.plist"
if [[ -f "$agent" && ! -f "$folder/original.plist" ]]; then
    cp "$agent" "$folder/original.plist"
fi
if launchctl print "$domain/$label" >/dev/null 2>&1; then
    launchctl bootout "$domain/$label"
fi
install -m 600 "$folder/agent.plist" "$agent"
launchctl bootstrap "$domain" "$agent"
launchctl print "$domain/$label" >/dev/null
echo "Ollama scheduled for 07:00 local time. It stops when rag_pipeline finishes."

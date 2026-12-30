"""Exercise the schedule with a simulated clock, server and Airflow database."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which("bash"), "The macOS supervisor requires Bash")
class ScheduleTests(unittest.TestCase):
    def supervise(
        self, states: str, *, active: bool = False
    ) -> subprocess.CompletedProcess[str]:
        script = Path(__file__).resolve().parents[1] / "scripts/run_ollama_for_dag.sh"
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "states"
            path.write_text(states)
            return subprocess.run(
                [
                    "bash",
                    "-c",
                    """
                curl() { return "$PROBE"; }
                docker() {
                    head -n 1 "$STATES"
                    tail -n +2 "$STATES" > "$STATES.next"
                    mv "$STATES.next" "$STATES"
                }
                ollama() { exec /bin/sleep 5; }
                sleep() { SECONDS=$((SECONDS + 1800)); }
                source "$1" mock-db
                """,
                    "test",
                    str(script),
                ],
                env={
                    **os.environ,
                    "STATES": str(path),
                    "PROBE": "0" if active else "1",
                },
                capture_output=True,
                text=True,
                timeout=4,
                check=False,
            )

    def test_long_run_and_terminal_states(self) -> None:
        for state in ("success", "failed"):
            with self.subTest(state=state):
                result = self.supervise(f"queued\nrunning\nrunning\nrunning\n{state}\n")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(f"ended with state {state}", result.stdout)

    def test_missing_run(self) -> None:
        result = self.supervise("unavailable\nunavailable\nunavailable\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn("No running DAG", result.stderr)

    def test_existing_server_is_preserved(self) -> None:
        result = self.supervise("", active=True)
        self.assertEqual(result.returncode, 0)
        self.assertIn("independently managed", result.stdout)

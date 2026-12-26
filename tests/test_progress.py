import unittest
from unittest.mock import patch

from tech_trends.ingestion.progress import Progress


class ProgressTests(unittest.TestCase):
    def test_batch_progress(self) -> None:
        with (
            patch("tech_trends.ingestion.progress.monotonic", side_effect=[100, 104]),
            self.assertLogs("tech_trends.ingestion.progress", level="INFO") as logs,
        ):
            Progress("Embedding chunks", 96).report(64)
        self.assertIn("completed=64 total=96 remaining=32", logs.output[-1])
        self.assertIn("rate=16.000/s ETA=2s", logs.output[-1])

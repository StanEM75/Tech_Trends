import unittest
from unittest.mock import Mock

import requests

from tech_trends.ingestion import scrape_sources as scraper


class ScraperTests(unittest.TestCase):
    def test_failed_request_does_not_log_credentials(self) -> None:
        session = Mock()
        session.get.side_effect = requests.ConnectionError(
            "https://example.org/?token=private-token"
        )
        with self.assertLogs(scraper.logger, level="ERROR") as logs:
            result = scraper.process_source(scraper.SOURCES[0], session)
        self.assertEqual(result["failed"], 1)
        self.assertNotIn("private-token", str(logs.output))

    def test_retry_log_contains_only_counts_and_status(self) -> None:
        response = Mock(status_code=200)
        response.raw.retries.history = ["private-token"]
        with self.assertLogs(scraper.logger, level="INFO") as logs:
            scraper.log_retries(response)
        self.assertIn("retries=1 final_status=200", logs.output[0])
        self.assertNotIn("private-token", logs.output[0])

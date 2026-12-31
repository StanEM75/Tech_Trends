from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from tech_trends.technology_insights.__main__ import extract
from tech_trends.technology_insights.gemini import Gemini, estimate_usd


class GeminiTests(TestCase):
    def test_usage(self) -> None:
        self.assertAlmostEqual(
            estimate_usd(Counter(promptTokenCount=8418, candidatesTokenCount=1316)),
            0.0058154,
        )
        self.assertAlmostEqual(
            estimate_usd(
                Counter(
                    promptTokenCount=100,
                    cachedContentTokenCount=50,
                    thoughtsTokenCount=10,
                )
            ),
            0.0000415,
        )

    @patch("tech_trends.technology_insights.gemini.time.sleep")
    @patch("tech_trends.technology_insights.gemini.AuthorizedSession")
    @patch("tech_trends.technology_insights.gemini.google.auth.default")
    def test_retry_and_cache(self, auth: Mock, session: Mock, sleep: Mock) -> None:
        auth.return_value = Mock(), None
        client = Gemini("test-project")
        response = Mock(status_code=200)
        response.json.return_value = {
            "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 10},
            "candidates": [
                {
                    "finishReason": "STOP",
                    "content": {"parts": [{"text": '{"technologies":[]}'}]},
                }
            ],
        }
        post = session.return_value.post
        post.side_effect = [Mock(status_code=429), response, response]
        with TemporaryDirectory() as tmp:
            for refresh in (False, False, True):
                self.assertEqual(
                    extract(client, "Article en français", Path(tmp), refresh=refresh),
                    [],
                )
        sleep.assert_called_once()
        self.assertEqual(post.call_count, 3)
        self.assertEqual(client.calls, 2)
        self.assertEqual(client.retries, 1)
        self.assertEqual(client.tokens["promptTokenCount"], 200)
        self.assertIn(
            "English",
            post.call_args.kwargs["json"]["systemInstruction"]["parts"][0]["text"],
        )

    @patch("tech_trends.technology_insights.gemini.google.auth.default")
    def test_truncated_result_is_not_cached(self, auth: Mock) -> None:
        auth.return_value = Mock(), None
        client = Gemini("test-project")
        client.local.session = Mock()
        client.local.session.post.return_value.json.return_value = {
            "usageMetadata": {},
            "candidates": [{"finishReason": "MAX_TOKENS"}],
        }
        with TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                extract(client, "Article", Path(tmp))
            self.assertFalse(list(Path(tmp).iterdir()))

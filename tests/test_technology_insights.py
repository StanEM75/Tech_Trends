import json
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from tech_trends.technology_insights.__main__ import aggregate, articles, extract
from tech_trends.technology_insights.publish import TABLES, publish

TODAY = date(2026, 12, 31)
ITEM = {
    "name": "Kubernetes",
    "category": "Cloud",
    "adoption_quote": "in production",
    "companies": [
        {"name": "Acme", "role": "user"},
        {"name": "Beta", "role": "supplier"},
    ],
}


class TechnologyTests(TestCase):
    def test_windows_and_grain(self) -> None:
        docs = [
            (
                f"https://www.example.org/{age}",
                TODAY - timedelta(days=age),
                [ITEM, ITEM],
            )
            for age in [-1, 0, 13, 14, 27, 28, 89, 90]
        ]
        docs.append(
            (
                "https://other.org/story",
                TODAY,
                [dict(ITEM, name="KUBERNETES", companies=[], adoption_quote="")],
            )
        )
        tech, pairs = aggregate(docs, TODAY)
        self.assertEqual(len(tech), 1)
        self.assertEqual(len(pairs), 2)
        row = tech[0]
        self.assertEqual(row["number_of_appearances"], 8)
        self.assertEqual(row["number_of_appearances_over_past_two_weeks"], 3)
        self.assertEqual(row["number_of_appearances_over_previous_two_weeks"], 2)
        self.assertEqual(row["number_of_appearances_over_past_three_months"], 7)
        self.assertEqual(row["number_of_distinct_sources"], 2)
        self.assertEqual(row["number_of_adoption_mentions"], 7)
        for pair in pairs:
            self.assertEqual(pair["technology_id"], row["technology_id"])
            self.assertEqual(pair["number_of_joint_appearances"], 7)
            self.assertEqual(pair["number_of_joint_appearances_over_past_two_weeks"], 2)
        self.assertEqual(set(row), set(TABLES["raw_technologies"]))
        self.assertEqual(set(pairs[0]), set(TABLES["raw_company_technologies"]))

    def test_keep_first_issue(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "tldr"
            root.mkdir()
            for filename, day in [("a", 30), ("b", 20)]:
                (root / f"{filename}.txt").write_text(
                    f"Source: https://example.com/a\n\nTLDR: https://tldr.tech/ai/2026-12-{day}\nTitle: Example\n\nSummary"
                )
            self.assertEqual(
                articles(root, TODAY),
                {"https://example.com/a": (date(2026, 12, 20), "Example\n\nSummary")},
            )

    def test_cache_and_unsupported_quote(self) -> None:
        client = Mock()
        client.chat.return_value.message.content = json.dumps({"technologies": [ITEM]})
        with TemporaryDirectory() as tmp:
            for _ in range(2):
                result = extract(client, "Kubernetes est en projet.", Path(tmp))
                self.assertEqual(result[0]["adoption_quote"], "")
            client.chat.assert_called_once()
            self.assertIn(
                "English", client.chat.call_args.kwargs["messages"][0]["content"]
            )
            extract(client, "Kubernetes in production", Path(tmp))
            self.assertEqual(client.chat.call_count, 2)

    @patch("tech_trends.technology_insights.publish.get_bigquery_client")
    def test_publish_both_or_neither(self, get_client: Mock) -> None:
        with self.assertRaises(ValueError):
            publish([], [])
        get_client.assert_not_called()
        client = get_client.return_value
        client.project = "test-project"
        publish(*aggregate([("https://example.org", TODAY, [ITEM])], TODAY))
        self.assertEqual(client.create_table.call_count, 2)
        sql = client.query.call_args.args[0]
        self.assertTrue(sql.startswith("BEGIN TRANSACTION;"))
        self.assertEqual(sql.count("INSERT INTO"), 2)
        self.assertTrue(sql.endswith("COMMIT TRANSACTION;"))

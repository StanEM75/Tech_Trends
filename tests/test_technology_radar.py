import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import streamlit as st
from streamlit.testing.v1 import AppTest

from tech_trends.analytics.technology_trends import top_technologies

APP = Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py"
START = date(2026, 12, 7)
END = date(2026, 12, 21)


def sample() -> pd.DataFrame:
    return pd.DataFrame(
        [
            (START, "Alpha", 1, 2),
            (START, "Beta", 0, 2),
            (date(2026, 12, 8), "Alpha", 1, 8),
            (date(2026, 12, 8), "Beta", 3, 8),
            (END, "Alpha", 2, 4),
            (END, "Beta", 0, 4),
        ],
        columns=[
            "publication_date",
            "technology_name",
            "number_of_mentions",
            "total_documents",
        ],
    )


class RadarTests(unittest.TestCase):
    def setUp(self) -> None:
        st.cache_data.clear()
        self.addCleanup(st.cache_data.clear)

    def test_weighted_share_and_missing_week(self) -> None:
        frame, total = top_technologies(sample(), START, END, percentage=True)
        self.assertEqual(total, 14)
        self.assertEqual(frame["Trend"].tolist(), [[20, None, 50], [30, None, 0]])

    def test_limit_with_ties(self) -> None:
        data = pd.concat(
            [
                sample().iloc[:1].assign(technology_name=f"Technology {i:02}")
                for i in reversed(range(25))
            ]
        )
        frame, _ = top_technologies(data, START, END, percentage=False)
        self.assertEqual(len(frame), 20)
        self.assertEqual(
            frame["Technology"].tolist(), [f"Technology {i:02}" for i in range(20)]
        )

    def test_radar_without_rag(self) -> None:
        with (
            patch(
                "tech_trends.analytics.technology_trends.read_trends",
                return_value=sample(),
            ) as read,
            patch("tech_trends.storage.chroma.connect") as connect,
        ):
            app = AppTest.from_file(str(APP)).run()
            self.assertFalse(app.exception)
            self.assertEqual(app.dataframe[0].value["Mentions"].tolist(), [4, 3])
            app.radio[0].set_value("Share of articles (%)").run()
            app.date_input[0].set_value((START, date(2026, 12, 8))).run()
            self.assertEqual(
                app.dataframe[0].value["Technology"].tolist(), ["Beta", "Alpha"]
            )
            self.assertEqual(app.dataframe[0].value.iloc[0]["Trend"][0], 30)
            connect.assert_not_called()
            read.assert_called_once()

    def test_missing_credentials(self) -> None:
        with patch(
            "tech_trends.analytics.technology_trends.read_trends",
            side_effect=ValueError("private-token"),
        ):
            app = AppTest.from_file(str(APP)).run()
            self.assertNotIn("private-token", app.error[0].value)
            self.assertEqual(len(app.tabs), 2)

import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import streamlit as st
from langchain_core.documents import Document
from streamlit.testing.v1 import AppTest

APP = Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py"


class AppTests(unittest.TestCase):
    def setUp(self) -> None:
        st.cache_resource.clear()
        self.addCleanup(st.cache_resource.clear)
        self.connect = self.enter_patch("tech_trends.storage.chroma.connect")
        self.answer = self.enter_patch("tech_trends.llm.answer.generate_answer")
        self.search = self.connect.return_value.similarity_search
        self.search.return_value = [
            Document(
                page_content="La puce utilise la lumière.",
                metadata={"source": "example.txt"},
            )
        ]
        self.app = AppTest.from_file(str(APP), default_timeout=10)

        self.app.session_state["section"] = "AI Assistant"

    def enter_patch(self, target: str) -> Mock:
        patcher = patch(target)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def submit(self) -> None:
        self.app.run()
        self.app.text_input[0].set_value("Comment fonctionne la puce ?")
        self.app.button[0].click().run()
        self.assertFalse(self.app.exception)

    def test_answer_and_original_source(self) -> None:
        self.answer.return_value = "The chip uses light. [1]"
        self.submit()
        self.assertEqual(self.app.button[0].label, "Answer")
        self.assertEqual(self.app.text[0].value, self.answer.return_value)
        self.assertEqual(self.app.text[1].value, "La puce utilise la lumière.")
        self.assertIn("[1]", self.app.expander[0].label)

    def test_empty_collection(self) -> None:
        self.search.return_value = []
        self.submit()
        self.assertIn("No passages found", self.app.info[0].value)
        self.answer.assert_not_called()

    def test_unavailable_database(self) -> None:
        self.connect.side_effect = ConnectionError("private-token")
        self.app.run()
        self.assertIn("Could not connect", self.app.error[0].value)
        self.assertNotIn("private-token", self.app.error[0].value)

    def test_unavailable_model(self) -> None:
        self.answer.side_effect = ConnectionError("private-token")
        self.submit()
        self.assertIn("Could not generate", self.app.error[0].value)
        self.assertNotIn("private-token", self.app.error[0].value)

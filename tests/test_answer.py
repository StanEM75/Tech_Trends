import unittest
from unittest.mock import patch

from tech_trends.llm.answer import generate_answer


class AnswerTests(unittest.TestCase):
    def test_french_input_uses_one_english_instruction(self) -> None:
        with patch("tech_trends.llm.answer.Client") as client:
            chat = client.return_value.chat
            chat.return_value = {"message": {"content": "The chip uses light. [1]"}}
            answer = generate_answer(
                "Comment fonctionne la puce ?", "[1] La puce utilise la lumière."
            )
            self.assertIn("The chip", answer)
            chat.assert_called_once()
            system, user = chat.call_args.kwargs["messages"]
            self.assertEqual(system["role"], "system")
            self.assertIn("answer in English", system["content"])
            self.assertIn("La puce utilise la lumière.", user["content"])

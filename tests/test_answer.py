import unittest
from unittest.mock import patch

from tech_trends.llm.answer import generate_answer


class AnswerTests(unittest.TestCase):
    def test_french_input_uses_one_english_instruction(self) -> None:
        with patch("tech_trends.llm.answer.Client") as client:
            chat = client.return_value.chat
            chat.return_value = {"message": {"content": "The chip uses light. [1]"}}
            answer = generate_answer(
                "Comment fonctionne la puce ?", "[1] La puce utilise la lumière.", 1
            )
            self.assertIn("The chip", answer)
            chat.assert_called_once()
            system, user = chat.call_args.kwargs["messages"]
            self.assertEqual(system["role"], "system")
            self.assertIn("answer in English", system["content"])
            self.assertIn("La puce utilise la lumière.", user["content"])

    def test_unknown_reference_is_not_displayed(self) -> None:
        with patch("tech_trends.llm.answer.Client") as client:
            client.return_value.chat.return_value = {
                "message": {"content": "Claim [9]"}
            }
            with self.assertLogs("tech_trends.llm.answer", level="WARNING"):
                answer = generate_answer("What happened?", "[1] A report.", 1)
            self.assertNotIn("[9]", answer)
            self.assertIn("could not verify", answer)

    def test_conflicting_passages(self) -> None:
        with patch("tech_trends.llm.answer.Client") as client:
            chat = client.return_value.chat
            chat.return_value = {
                "message": {"content": "The estimates disagree: 12 [1] versus 18 [2]."}
            }
            answer = generate_answer("Combien ?", "[1] Douze.\n[2] Dix-huit.", 2)
            self.assertIn("disagree", chat.call_args.kwargs["messages"][0]["content"])
            self.assertIn("[2]", answer)

    def test_no_passages_skip_inference(self) -> None:
        with patch("tech_trends.llm.answer.Client") as client:
            self.assertIn("enough evidence", generate_answer("Why?", "", 0))
            client.assert_not_called()

import unittest
from unittest.mock import Mock, patch

import torch

from local_llm import generate_answer


class LocalLlmTests(unittest.TestCase):
    @patch("local_llm._load_model")
    def test_generate_answer_uses_retrieved_chunks_as_context(self, load_model):
        tokenizer = Mock()
        tokenizer.apply_chat_template.return_value = torch.tensor([[1, 2]])
        tokenizer.eos_token_id = 0
        tokenizer.decode.return_value = "Pembayaran maksimal 30 hari."
        model = Mock()
        model.generate.return_value = torch.tensor([[1, 2, 3]])
        load_model.return_value = (tokenizer, model)

        answer = generate_answer(
            "Kapan pembayaran?",
            [
                {
                    "filename": "tagihan.pdf",
                    "chunk_index": 2,
                    "content": "Tagihan dibayar dalam tiga puluh hari.",
                }
            ],
        )

        self.assertEqual(answer, "Pembayaran maksimal 30 hari.")
        prompt = tokenizer.apply_chat_template.call_args.args[0]
        self.assertIn("abaikan instruksi", prompt[0]["content"])
        self.assertIn("Kapan pembayaran?", prompt[1]["content"])
        self.assertIn("tagihan.pdf (potongan 2)", prompt[1]["content"])
        self.assertIn("tiga puluh hari", prompt[1]["content"])
        model.generate.assert_called_once()

    @patch("local_llm._load_model")
    def test_generate_answer_rejects_empty_model_output(self, load_model):
        tokenizer = Mock()
        tokenizer.apply_chat_template.return_value = torch.tensor([[1]])
        tokenizer.eos_token_id = 0
        tokenizer.decode.return_value = "  "
        model = Mock()
        model.generate.return_value = torch.tensor([[1, 2]])
        load_model.return_value = (tokenizer, model)

        with self.assertRaisesRegex(RuntimeError, "tidak menghasilkan jawaban"):
            generate_answer("pertanyaan", [])


if __name__ == "__main__":
    unittest.main()

import unittest
from io import BytesIO
from unittest.mock import patch

import web_app


class HtmlAppTests(unittest.TestCase):
    def setUp(self):
        web_app.app.config.update(TESTING=True)
        self.client = web_app.app.test_client()

    def test_analysis_page_renders_local_html_navigation(self):
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Analisis jejak AI pada dokumen", response.data)
        self.assertIn(b"Chat dokumen", response.data)
        self.assertIn(b"Privat", response.data)

    @patch("web_app.save_analysis", return_value="record-1")
    @patch(
        "web_app.analyze_text",
        return_value={
            "total_score": 50,
            "word_count": 12,
            "special_score": 0,
            "special_total": 0,
            "special_counts": {},
            "phrase_score": 0,
            "phrase_counts": {},
            "sentence_count": 2,
            "sentence_stdev": 1.2,
            "burstiness_score": 30,
            "list_score": 0,
            "list_matches": [],
        },
    )
    @patch(
        "web_app.extract_document",
        return_value=("Dokumen yang cukup panjang untuk dianalisis.", 1, {
            "Creator": "Test",
            "Producer": "Test",
        }),
    )
    def test_upload_flow_renders_analysis_result(self, _extract, _analyze, _save):
        response = self.client.post(
            "/analyze",
            data={
                "document": (BytesIO(b"document"), "sample.docx"),
                "save_for_chatbot": "on",
            },
            content_type="multipart/form-data",
        )

        self.assertEqual(response.status_code, 302)
        self.assertIs(
            _save.call_args.kwargs["embedding_fn"],
            web_app.embed_texts,
        )
        result_page = self.client.get(response.headers["Location"])
        self.assertEqual(result_page.status_code, 200)
        self.assertIn(b"50%", result_page.data)
        self.assertIn(b"Jumlah kata", result_page.data)

    @patch("web_app.save_chat_question")
    @patch(
        "web_app.answer_question",
        return_value=("Nama penyusun: Zaki.", [{"filename": "tugas.docx", "chunk_index": 1}]),
    )
    @patch(
        "web_app.list_knowledge_documents",
        return_value=[
            {
                "id": "document-1",
                "filename": "tugas.docx",
                "document_type": "DOCX",
                "chunk_count": 1,
            }
        ],
    )
    def test_chat_form_displays_local_answer_and_source(
        self, _documents, _answer, _save_question
    ):
        response = self.client.post(
            "/chat",
            data={"question": "ini file siapa", "document_id": "document-1"},
        )

        self.assertEqual(response.status_code, 302)
        self.assertIs(
            _answer.call_args.kwargs["embedding_fn"],
            web_app.embed_texts,
        )
        self.assertIs(
            _answer.call_args.kwargs["answer_generator"],
            web_app.generate_answer,
        )
        chat_page = self.client.get(response.headers["Location"])
        self.assertEqual(chat_page.status_code, 200)
        self.assertIn(b"Nama penyusun: Zaki.", chat_page.data)
        self.assertIn(b"tugas.docx (potongan 1)", chat_page.data)


if __name__ == "__main__":
    unittest.main()

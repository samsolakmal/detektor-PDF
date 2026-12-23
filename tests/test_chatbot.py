import unittest

from sqlalchemy import create_engine

from chatbot import answer_question
from database import Base, save_analysis


class ChatbotTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(self.engine)

    def tearDown(self):
        self.engine.dispose()

    def test_answer_question_returns_database_excerpt_and_sources(self):
        document_id = save_analysis(
            "docx",
            None,
            {"total_score": 0, "word_count": 5, "list_matches": []},
            filename="catatan.docx",
            document_text=(
                "Dokumen membahas keamanan basis data MySQL. "
                "Dokumen berikut menjelaskan pertandingan sepak bola. "
                "Keamanan database MySQL perlu diperiksa rutin."
            ),
            engine=self.engine,
        )

        answer, sources = answer_question(
            "keamanan",
            document_id=document_id,
            engine=self.engine,
        )

        self.assertIn("Menurut dokumen:", answer)
        self.assertIn("Dokumen membahas keamanan basis data MySQL.", answer)
        self.assertIn("Keamanan database MySQL perlu diperiksa rutin.", answer)
        self.assertNotIn("pertandingan sepak bola", answer)
        self.assertEqual(answer.count("."), 2)
        self.assertEqual(
            sources,
            [{"filename": "catatan.docx", "chunk_index": 1}],
        )

    def test_answer_question_returns_semantically_retrieved_excerpt(self):
        document_id = save_analysis(
            "docx",
            None,
            {"total_score": 0, "word_count": 12, "list_matches": []},
            filename="tagihan.docx",
            document_text=(
                "Tagihan harus dibayar paling lambat tiga puluh hari setelah diterima."
            ),
            engine=self.engine,
            embedding_fn=lambda chunks: [[1.0, 0.0] for _ in chunks],
        )

        answer, sources = answer_question(
            "kapan batas akhir bayar?",
            document_id=document_id,
            engine=self.engine,
            embedding_fn=lambda texts: [[1.0, 0.0] for _ in texts],
        )

        self.assertIn("paling lambat tiga puluh hari", answer)
        self.assertEqual(
            sources,
            [{"filename": "tagihan.docx", "chunk_index": 1}],
        )

    def test_answer_question_uses_answer_generator_for_retrieved_context(self):
        document_id = save_analysis(
            "docx",
            None,
            {"total_score": 0, "word_count": 12, "list_matches": []},
            filename="tagihan.docx",
            document_text="Tagihan harus dibayar paling lambat tiga puluh hari setelah diterima.",
            engine=self.engine,
            embedding_fn=lambda chunks: [[1.0, 0.0] for _ in chunks],
        )

        answer, sources = answer_question(
            "Kapan pembayaran harus dilakukan?",
            document_id=document_id,
            engine=self.engine,
            embedding_fn=lambda texts: [[1.0, 0.0] for _ in texts],
            answer_generator=lambda question, chunks: (
                "Pembayaran harus dilakukan dalam 30 hari."
                if question and "tiga puluh hari" in str(chunks[0]["content"])
                else ""
            ),
        )

        self.assertEqual(answer, "Pembayaran harus dilakukan dalam 30 hari.")
        self.assertEqual(
            sources,
            [{"filename": "tagihan.docx", "chunk_index": 1}],
        )

    def test_answer_question_reports_no_matching_database_chunks(self):
        answer, sources = answer_question("tidak ada", engine=self.engine)

        self.assertIn("Data ini belum pernah saya pelajari", answer)
        self.assertEqual(sources, [])

    def test_answer_question_reads_document_title_and_assignment_owner(self):
        document_id = save_analysis(
            "docx",
            None,
            {"total_score": 0, "word_count": 8, "list_matches": []},
            filename="tugas.docx",
            document_text=(
                "KASUS PELANGGARAN HAKI\n"
                "Nama\t: Samsul Akmal\n"
                "NIM\t: 25210135\n"
                "Pembahasan mengenai hak cipta."
            ),
            engine=self.engine,
        )

        title_answer, title_sources = answer_question(
            "isi file ini apa",
            document_id=document_id,
            engine=self.engine,
        )
        owner_answer, owner_sources = answer_question(
            "ini tugas siapa",
            document_id=document_id,
            engine=self.engine,
        )

        self.assertEqual(title_answer, "Isi file: KASUS PELANGGARAN HAKI")
        self.assertIn("Samsul Akmal", owner_answer)
        self.assertEqual(title_sources[0]["filename"], "tugas.docx")
        self.assertEqual(owner_sources[0]["filename"], "tugas.docx")

    def test_owner_and_subject_questions_return_different_people(self):
        document_id = save_analysis(
            "docx",
            None,
            {"total_score": 0, "word_count": 12, "list_matches": []},
            filename="biografi.docx",
            document_text=(
                "Nama: Rina Putri\n"
                "Makalah ini membahas tentang R.A. Kartini dan perjuangannya."
            ),
            engine=self.engine,
        )

        owner_answer, _ = answer_question(
            "ini file siapa",
            document_id=document_id,
            engine=self.engine,
        )
        subject_answer, subject_sources = answer_question(
            "file ini tentang siapa",
            document_id=document_id,
            engine=self.engine,
        )

        self.assertIn("Rina Putri", owner_answer)
        self.assertIn("R.A. Kartini", subject_answer)
        self.assertNotIn("Rina Putri", subject_answer)
        self.assertEqual(subject_sources[0]["filename"], "biografi.docx")

    def test_owner_question_reads_cover_name_on_following_line(self):
        document_id = save_analysis(
            "docx",
            None,
            {"total_score": 0, "word_count": 8, "list_matches": []},
            filename="proposal.docx",
            document_text="PROPOSAL SKRIPSI\nDisusun Oleh\nZaki Akmal\nNIM: 12345",
            engine=self.engine,
        )

        answer, _ = answer_question(
            "ini file siapa",
            document_id=document_id,
            engine=self.engine,
        )

        self.assertIn("Zaki Akmal", answer)

    def test_owner_question_uses_filename_only_as_an_uncertain_fallback(self):
        document_id = save_analysis(
            "docx",
            None,
            {"total_score": 0, "word_count": 8, "list_matches": []},
            filename="Proposal Skripsi zaki.docx",
            document_text="Proposal ini membahas metode penelitian.",
            engine=self.engine,
        )

        answer, sources = answer_question(
            "ini file siapa",
            document_id=document_id,
            engine=self.engine,
        )

        self.assertIn("Zaki", answer)
        self.assertIn("hanya perkiraan", answer)
        self.assertEqual(sources[0]["filename"], "Proposal Skripsi zaki.docx")

    def test_answer_question_returns_saved_ai_indicator_score(self):
        document_id = save_analysis(
            "pdf",
            1,
            {"total_score": 65, "word_count": 8, "list_matches": []},
            filename="tugas.pdf",
            document_text="Dokumen tugas untuk menghitung skor indikator.",
            engine=self.engine,
        )

        answer, sources = answer_question(
            "berapa persen ai file ini",
            document_id=document_id,
            engine=self.engine,
        )

        self.assertIn("65/100 (65%)", answer)
        self.assertIn("bukan probabilitas", answer)
        self.assertEqual(sources, [])

    def test_answer_question_returns_word_count_for_selected_or_all_documents(self):
        first_document_id = save_analysis(
            "docx",
            None,
            {"total_score": 0, "word_count": 8, "list_matches": []},
            filename="satu.docx",
            document_text="Dokumen pertama untuk chatbot lokal.",
            engine=self.engine,
        )
        save_analysis(
            "pdf",
            1,
            {"total_score": 0, "word_count": 5, "list_matches": []},
            filename="dua.pdf",
            document_text="Dokumen kedua untuk chatbot lokal.",
            engine=self.engine,
        )

        one_answer, _ = answer_question(
            "berapa teks file ini",
            document_id=first_document_id,
            engine=self.engine,
        )
        all_answer, _ = answer_question(
            "berapa teks semua file ini",
            engine=self.engine,
        )

        self.assertIn("dokumen ini: 8", one_answer)
        self.assertIn("semua dokumen tersimpan: 13", all_answer)

    def test_document_specific_question_asks_user_to_select_document(self):
        answer, sources = answer_question("ini tugas siapa", engine=self.engine)

        self.assertIn("Pilih satu dokumen", answer)
        self.assertEqual(sources, [])

    def test_answer_question_validates_input(self):
        with self.assertRaisesRegex(ValueError, "tidak boleh kosong"):
            answer_question("  ", engine=self.engine)
        with self.assertRaisesRegex(ValueError, "terlalu panjang"):
            answer_question("x" * 1001, engine=self.engine)


if __name__ == "__main__":
    unittest.main()

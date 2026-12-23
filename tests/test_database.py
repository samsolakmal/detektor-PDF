import os
import unittest
from unittest.mock import patch

from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker

from database import (
    Base,
    build_engine,
    DocumentChunk,
    get_engine,
    get_database_overview,
    list_database_records,
    list_knowledge_documents,
    list_recent_analyses,
    search_knowledge_chunks,
    save_analysis,
    delete_knowledge_document,
    split_document_text,
)


class AnalysisDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite+pysqlite:///:memory:")
        event.listen(
            self.engine,
            "connect",
            lambda connection, _: connection.execute("PRAGMA foreign_keys=ON"),
        )
        Base.metadata.create_all(self.engine)

    def tearDown(self):
        self.engine.dispose()

    def test_analysis_is_saved_and_listed_without_document_content(self):
        findings = {
            "total_score": 65,
            "word_count": 420,
            "special_score": 5,
            "special_counts": {"Em dash": 1},
            "phrase_score": 10,
            "phrase_counts": {"selain itu": 2},
            "sentence_count": 12,
            "sentence_stdev": 4.1,
            "burstiness_score": 30,
            "list_score": 0,
            "list_matches": ["1. Judul Pribadi: Nama Mahasiswa Contoh"],
        }

        record_id = save_analysis("docx", None, findings, engine=self.engine)
        total, average, history = list_recent_analyses(engine=self.engine)

        self.assertEqual(total, 1)
        self.assertEqual(average, 65.0)
        self.assertEqual(history[0]["ID"], record_id[:8])
        self.assertEqual(history[0]["Format"], "DOCX")
        self.assertEqual(history[0]["Kata"], 420)
        self.assertEqual(history[0]["Temuan"]["list_match_count"], 1)
        self.assertNotIn("list_matches", history[0]["Temuan"])
        self.assertNotIn("filename", history[0])
        self.assertNotIn("document_text", history[0])
        self.assertNotIn("Nama Mahasiswa Contoh", str(history[0]["Temuan"]))

        record_count, records = list_database_records(engine=self.engine)
        self.assertEqual(record_count, 1)
        self.assertEqual(records[0]["ID lengkap"], record_id)
        self.assertEqual(records[0]["Jenis file"], "DOCX")
        self.assertEqual(records[0]["Rincian indikator"]["list_match_count"], 1)

    def test_opted_in_document_text_can_be_searched_and_deleted(self):
        findings = {"total_score": 0, "word_count": 8, "list_matches": []}
        document_text = (
            "Panduan basis data MySQL menyimpan informasi penting. "
            "Gunakan MySQL untuk pencarian dokumen lokal."
        )

        record_id = save_analysis(
            "pdf",
            2,
            findings,
            filename="panduan.pdf",
            document_text=document_text,
            engine=self.engine,
        )

        documents = list_knowledge_documents(engine=self.engine)
        self.assertEqual(len(documents), 1)
        self.assertEqual(documents[0]["filename"], "panduan.pdf")
        self.assertGreaterEqual(documents[0]["chunk_count"], 1)

        matches = search_knowledge_chunks("MySQL", engine=self.engine)
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["filename"], "panduan.pdf")
        self.assertIn("MySQL", matches[0]["content"])

        self.assertTrue(delete_knowledge_document(record_id, engine=self.engine))
        self.assertEqual(list_knowledge_documents(engine=self.engine), [])
        self.assertEqual(search_knowledge_chunks("MySQL", engine=self.engine), [])
        total, records = list_database_records(engine=self.engine)
        self.assertEqual(total, 1)
        self.assertEqual(records[0]["ID lengkap"], record_id)

    def test_save_analysis_persists_embeddings_from_embedding_function(self):
        findings = {"total_score": 0, "word_count": 8, "list_matches": []}
        document_text = "Panduan pencarian vektor untuk dokumen lokal."

        record_id = save_analysis(
            "pdf",
            1,
            findings,
            filename="panduan.pdf",
            document_text=document_text,
            engine=self.engine,
            embedding_fn=lambda chunks: [[0.6, 0.8] for _ in chunks],
        )

        with sessionmaker(bind=self.engine)() as session:
            chunks = session.scalars(
                select(DocumentChunk).where(DocumentChunk.document_id == record_id)
            ).all()

        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0].embedding, [0.6, 0.8])

    def test_vector_search_ranks_semantically_matching_chunk(self):
        findings = {"total_score": 0, "word_count": 8, "list_matches": []}
        save_analysis(
            "pdf",
            1,
            findings,
            filename="tagihan.pdf",
            document_text="Tagihan harus lunas dalam tiga puluh hari setelah diterima.",
            engine=self.engine,
            embedding_fn=lambda chunks: [[1.0, 0.0] for _ in chunks],
        )
        save_analysis(
            "pdf",
            1,
            findings,
            filename="sepak-bola.pdf",
            document_text="Pertandingan sepak bola dimulai hari Minggu.",
            engine=self.engine,
            embedding_fn=lambda chunks: [[0.0, 1.0] for _ in chunks],
        )

        matches = search_knowledge_chunks(
            "batas akhir bayar",
            engine=self.engine,
            query_embedding=[1.0, 0.0],
        )

        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["filename"], "tagihan.pdf")
        self.assertAlmostEqual(matches[0]["similarity"], 1.0)

    def test_vector_search_falls_back_for_chunks_without_embeddings(self):
        save_analysis(
            "pdf",
            1,
            {"total_score": 0, "word_count": 8, "list_matches": []},
            filename="panduan.pdf",
            document_text="MySQL menyimpan dokumen lokal.",
            engine=self.engine,
        )

        matches = search_knowledge_chunks(
            "MySQL",
            engine=self.engine,
            query_embedding=[1.0, 0.0],
        )

        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["filename"], "panduan.pdf")
        self.assertNotIn("similarity", matches[0])

    def test_document_text_is_split_with_overlap(self):
        text = "satu dua tiga empat lima enam tujuh delapan sembilan sepuluh"

        chunks = split_document_text(text, chunk_size=24, overlap=5)

        self.assertGreater(len(chunks), 1)
        self.assertLessEqual(max(map(len, chunks)), 24)
        self.assertTrue(any(
            set(chunks[index].split()) & set(chunks[index + 1].split())
            for index in range(len(chunks) - 1)
        ))

    def test_database_overview_identifies_test_database(self):
        overview = get_database_overview(engine=self.engine)
        self.assertEqual(overview["server"], "sqlite (mode pengujian)")

    def test_empty_history(self):
        total, average, history = list_recent_analyses(engine=self.engine)
        self.assertEqual((total, average, history), (0, None, []))

    def test_build_engine_accepts_mysql_url(self):
        engine = build_engine(
            "mysql+pymysql://review_app:secret@127.0.0.1:3306/review_db"
        )
        try:
            self.assertEqual(engine.dialect.name, "mysql")
        finally:
            engine.dispose()

    def test_get_engine_accepts_mysql_url_from_environment(self):
        get_engine.cache_clear()
        with patch.dict(
            os.environ,
            {
                "DATABASE_URL": (
                    "mysql+pymysql://review_app:secret@127.0.0.1:3306/review_db"
                )
            },
        ):
            engine = get_engine()
            try:
                self.assertEqual(engine.dialect.name, "mysql")
            finally:
                engine.dispose()
                get_engine.cache_clear()

if __name__ == "__main__":
    unittest.main()

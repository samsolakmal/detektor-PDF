import re
from collections.abc import Callable

from sqlalchemy.engine import Engine

from database import (
    get_knowledge_document_chunks,
    get_knowledge_document_score,
    get_knowledge_document_word_count,
    search_knowledge_chunks,
)


MAX_QUESTION_LENGTH = 1000
MAX_ANSWER_SENTENCES = 2
MAX_ANSWER_SENTENCE_LENGTH = 300
STOPWORDS = {
    "apa",
    "apakah",
    "bagaimana",
    "berapa",
    "di",
    "dari",
    "dan",
    "dengan",
    "file",
    "ini",
    "itu",
    "isi",
    "jelaskan",
    "ke",
    "kapan",
    "kenapa",
    "mengapa",
    "pada",
    "sebutkan",
    "saya",
    "semua",
    "tentang",
    "teks",
    "untuk",
    "yang",
}
WORD_PATTERN = re.compile(r"[^\W_]+", re.UNICODE)
NO_MATCH_ANSWER = (
    "Data ini belum pernah saya pelajari—belum ada bagian yang cocok "
    "di dokumen database. Unggah dokumen yang memuat informasi tersebut "
    "atau coba kata kunci lain."
)
OWNER_FIELD_PATTERN = re.compile(
    r"(?im)^\s*(?:nama(?:\s+(?:mahasiswa|siswa|penulis))?|"
    r"disusun\s+oleh|dikerjakan\s+oleh|penyusun|penulis|"
    r"oleh(?=\s*[:\-]))"
    r"\s*(?:[:\-]\s*)?([^\r\n]*)$"
)
OWNER_LABEL_PATTERN = re.compile(
    r"^(?:nama(?:\s+(?:mahasiswa|siswa|penulis))?|"
    r"disusun\s+oleh|dikerjakan\s+oleh|penyusun|penulis|oleh)"
    r"\s*[:\-]?\s*$",
    re.IGNORECASE,
)
FILENAME_NOISE = {
    "bab",
    "cover",
    "draft",
    "dokumen",
    "file",
    "final",
    "laporan",
    "makalah",
    "pdf",
    "proposal",
    "revisi",
    "skripsi",
    "tugas",
    "word",
}
SUBJECT_NAME_PATTERN = re.compile(
    r"(?i:\b(?:tentang|mengenai|biografi(?:\s+dari)?|"
    r"riwayat\s+hidup(?:\s+dari)?|kehidupan(?:\s+dari)?|"
    r"membahas(?:\s+tentang)?|mengulas(?:\s+tentang)?|"
    r"menceritakan(?:\s+tentang)?)\s+)"
    r"([A-Z][\w.'’\-]*(?:\s+(?:[A-Z][\w.'’\-]*|dari|bin|binti)){0,4})"
)
METADATA_LINE_PATTERN = re.compile(
    r"^(?:nama(?:\s+(?:mahasiswa|siswa|penulis))?|nim|npm|dosen|"
    r"mata kuliah|mk|kelas|program studi|universitas)\s*[:\-]",
    re.IGNORECASE,
)


def _terms(text: str) -> set[str]:
    return {
        term.casefold()
        for term in WORD_PATTERN.findall(text)
        if term.casefold() not in STOPWORDS
    }


def _shorten_sentence(sentence: str) -> str:
    if len(sentence) <= MAX_ANSWER_SENTENCE_LENGTH:
        return sentence
    shortened = sentence[: MAX_ANSWER_SENTENCE_LENGTH - 1].rsplit(" ", 1)[0]
    return f"{shortened.rstrip(' ,;:')}…"


def _question_words(question: str) -> set[str]:
    return {word.casefold() for word in WORD_PATTERN.findall(question)}


def _is_document_summary_question(question: str) -> bool:
    words = _question_words(question)
    return bool(words & {"file", "dokumen"}) and bool(
        words & {"apa", "isi", "tentang", "membahas", "ringkasan", "ringkas"}
    )


def _is_document_owner_question(question: str) -> bool:
    words = _question_words(question)
    asks_who = "siapa" in words or bool(
        words & {"pemilik", "penyusun", "penulis", "mengerjakan"}
    )
    identifies_document = bool(words & {"tugas", "file", "dokumen"})
    asks_about_subject = bool(words & {"tentang", "mengenai"})
    return asks_who and identifies_document and not asks_about_subject


def _is_document_subject_question(question: str) -> bool:
    words = _question_words(question)
    asks_who = "siapa" in words
    identifies_document = bool(words & {"file", "dokumen"})
    asks_about_subject = bool(words & {"tentang", "mengenai"})
    return asks_who and identifies_document and asks_about_subject


def _is_ai_score_question(question: str) -> bool:
    words = _question_words(question)
    asks_for_score = bool(words & {"berapa", "persen", "persentase", "skor"})
    mentions_ai = bool(words & {"ai", "artificial"})
    return asks_for_score and mentions_ai


def _is_word_count_question(question: str) -> bool:
    words = _question_words(question)
    asks_for_count = bool(words & {"berapa", "jumlah", "banyak", "total"})
    asks_for_text_length = bool(words & {"kata", "teks", "word", "words"})
    return asks_for_count and asks_for_text_length


def _owner_names_from_chunks(
    chunks: list[dict[str, object]],
) -> list[tuple[str, dict[str, object]]]:
    names = []
    seen_names = set()
    for chunk in chunks:
        lines = str(chunk["content"]).splitlines()
        for line_index, line in enumerate(lines):
            for match in OWNER_FIELD_PATTERN.finditer(line):
                name = match.group(1).strip(" \t:;,.")
                if not name and OWNER_LABEL_PATTERN.match(line.strip()):
                    for following_line in lines[line_index + 1 :]:
                        candidate = following_line.strip(" \t:;,.")
                        if not candidate:
                            continue
                        if METADATA_LINE_PATTERN.match(candidate):
                            break
                        if len(candidate) <= 80 and len(candidate.split()) <= 8:
                            name = candidate
                        break
                if (
                    name
                    and len(name) <= 80
                    and not name.isdigit()
                    and name.casefold() not in seen_names
                ):
                    seen_names.add(name.casefold())
                    names.append(
                        (
                            name,
                            {
                                "filename": chunk["filename"],
                                "chunk_index": chunk["chunk_index"],
                            },
                        )
                    )
    return names


def _owner_name_from_filename(filename: str) -> str | None:
    stem = filename.rsplit(".", 1)[0].replace("_", " ").replace("-", " ")
    tokens = [
        token
        for token in WORD_PATTERN.findall(stem)
        if token.casefold() not in FILENAME_NOISE and not token.isdigit()
    ]
    if not tokens:
        return None
    return " ".join(token[:1].upper() + token[1:] for token in tokens)


def _selected_document_answer(
    question: str,
    document_id: str | None,
    engine: Engine | None,
) -> tuple[str, list[dict[str, object]]] | None:
    is_owner_question = _is_document_owner_question(question)
    is_subject_question = _is_document_subject_question(question)
    is_score_question = _is_ai_score_question(question)
    is_word_count_question = _is_word_count_question(question)
    if (
        not is_owner_question
        and not is_subject_question
        and not _is_document_summary_question(question)
        and not is_score_question
        and not is_word_count_question
    ):
        return None

    if is_word_count_question:
        word_count = get_knowledge_document_word_count(document_id, engine=engine)
        if word_count is None:
            return (
                "Data ini belum pernah saya pelajari—belum ada jumlah kata "
                "dokumen yang tersimpan.",
                [],
            )
        scope = "dokumen ini" if document_id is not None else "semua dokumen tersimpan"
        return f"Jumlah kata {scope}: {word_count}.", []

    if document_id is None:
        return (
            "Pilih satu dokumen di menu “Cari di” agar saya tahu file yang dimaksud.",
            [],
        )

    if is_score_question:
        score = get_knowledge_document_score(document_id, engine=engine)
        if score is None:
            return (
                "Skor analisis belum tersimpan untuk dokumen ini. Analisis ulang "
                "dokumennya terlebih dahulu.",
                [],
            )
        return (
            f"Skor indikasi: {score}/100 ({score}%). Ini bukan probabilitas "
            "bahwa file dibuat oleh AI.",
            [],
        )

    chunks = get_knowledge_document_chunks(document_id, engine=engine)
    if not chunks:
        return ("Data ini belum pernah saya pelajari—dokumen tidak ditemukan.", [])

    if is_owner_question:
        owners = _owner_names_from_chunks(chunks)
        names = [name for name, _ in owners]
        name_sources = [source for _, source in owners]
        if not names:
            filename = str(chunks[0]["filename"])
            filename_owner = _owner_name_from_filename(filename)
            if filename_owner:
                return (
                    f"Nama penyusun tidak terbaca jelas di isi dokumen. "
                    f"Nama file memuat “{filename_owner}”; ini hanya perkiraan, "
                    "belum tentu nama penyusunnya.",
                    [
                        {
                            "filename": filename,
                            "chunk_index": chunks[0]["chunk_index"],
                        }
                    ],
                )
            return (
                "Data ini belum pernah saya pelajari—nama penyusun tidak tercantum "
                "di dokumen ini.",
                [],
            )
        return f"Nama pada tugas: {', '.join(names[:3])}.", name_sources[:3]

    if is_subject_question:
        names = []
        name_sources = []
        seen_names = set()
        for chunk in chunks:
            for match in SUBJECT_NAME_PATTERN.finditer(str(chunk["content"])):
                name = match.group(1).strip(" \t:;,.")
                if name and name.casefold() not in seen_names:
                    seen_names.add(name.casefold())
                    names.append(name)
                    name_sources.append(
                        {
                            "filename": chunk["filename"],
                            "chunk_index": chunk["chunk_index"],
                        }
                    )
        if not names:
            return (
                "Nama orang atau tokoh yang dibahas tidak disebutkan secara "
                "jelas di dokumen ini.",
                [],
            )
        return f"Dokumen ini membahas: {', '.join(names[:3])}.", name_sources[:3]

    for chunk in chunks:
        for line in str(chunk["content"]).splitlines():
            heading = line.strip(" \t#")
            if heading and not METADATA_LINE_PATTERN.match(heading):
                source = {
                    "filename": chunk["filename"],
                    "chunk_index": chunk["chunk_index"],
                }
                return f"Isi file: {_shorten_sentence(heading)}", [source]
    return (
        "Data ini belum pernah saya pelajari—judul atau isi file tidak ditemukan.",
        [],
    )


def answer_question(
    question: str,
    document_id: str | None = None,
    engine: Engine | None = None,
    embedding_fn: Callable[[list[str]], list[list[float]]] | None = None,
    answer_generator: Callable[
        [str, list[dict[str, object]]], str
    ] | None = None,
) -> tuple[str, list[dict[str, object]]]:
    """Answer metadata questions or use retrieved document chunks for a reply."""
    normalized_question = question.strip()
    if not normalized_question:
        raise ValueError("Pertanyaan tidak boleh kosong.")
    if len(normalized_question) > MAX_QUESTION_LENGTH:
        raise ValueError(
            f"Pertanyaan terlalu panjang (maksimal {MAX_QUESTION_LENGTH} karakter)."
        )

    document_answer = _selected_document_answer(
        normalized_question,
        document_id,
        engine,
    )
    if document_answer is not None:
        return document_answer

    question_terms = _terms(normalized_question)
    if not question_terms:
        if embedding_fn is None:
            return NO_MATCH_ANSWER, []

    query_embedding = None
    if embedding_fn is not None:
        query_embeddings = embedding_fn([normalized_question])
        if len(query_embeddings) != 1:
            raise ValueError("Embedding pertanyaan harus menghasilkan satu vektor.")
        query_embedding = query_embeddings[0]

    chunks = search_knowledge_chunks(
        normalized_question,
        document_id=document_id,
        limit=5,
        engine=engine,
        query_embedding=query_embedding,
    )
    if not chunks:
        return NO_MATCH_ANSWER, []

    if answer_generator is not None:
        answer = answer_generator(normalized_question, chunks)
        if not answer.strip():
            raise RuntimeError("Generator jawaban lokal menghasilkan teks kosong.")
        sources = [
            {
                "filename": chunk["filename"],
                "chunk_index": chunk["chunk_index"],
            }
            for chunk in chunks
        ]
        return answer, sources

    ranked_sentences = []
    for chunk_position, chunk in enumerate(chunks):
        sentences = re.split(
            r"(?<=[.!?])\s+|\n+",
            str(chunk["content"]).strip(),
        )
        for sentence_position, sentence in enumerate(sentences):
            sentence = sentence.strip()
            if not sentence:
                continue
            overlap = len(question_terms & _terms(sentence))
            if overlap:
                ranked_sentences.append(
                    (
                        -overlap,
                        len(sentence),
                        chunk_position,
                        sentence_position,
                        sentence,
                    )
                )

    if not ranked_sentences:
        for chunk in chunks:
            if chunk.get("similarity") is None:
                continue
            sentences = re.split(
                r"(?<=[.!?])\s+|\n+",
                str(chunk["content"]).strip(),
            )
            sentence = next((item.strip() for item in sentences if item.strip()), None)
            if sentence is not None:
                return (
                    "Menurut dokumen:\n" + _shorten_sentence(sentence),
                    [
                        {
                            "filename": chunk["filename"],
                            "chunk_index": chunk["chunk_index"],
                        }
                    ],
                )
        return NO_MATCH_ANSWER, []

    ranked_sentences.sort()
    selected = ranked_sentences[:MAX_ANSWER_SENTENCES]

    answer = "Menurut dokumen:\n" + "\n".join(
        _shorten_sentence(item[4]) for item in selected
    )
    selected_chunk_positions = {item[2] for item in selected}
    sources = [
        {
            "filename": chunk["filename"],
            "chunk_index": chunk["chunk_index"],
        }
        for position, chunk in enumerate(chunks)
        if position in selected_chunk_positions
    ]
    return answer, sources

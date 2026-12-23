import os
from collections.abc import Callable
from datetime import datetime
from functools import lru_cache
from math import fsum, sqrt
from uuid import uuid4

from dotenv import load_dotenv
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    delete,
    func,
    select,
    text,
)
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


load_dotenv()

MIN_VECTOR_SIMILARITY = 0.3


class Base(DeclarativeBase):
    """Base metadata for Alembic and SQLAlchemy models."""

    pass


class AnalysisRecord(Base):
    __tablename__ = "analysis_records"
    __table_args__ = (
        CheckConstraint(
            "document_type IN ('pdf', 'docx')", name="ck_analysis_document_type"
        ),
        CheckConstraint("score BETWEEN 0 AND 100", name="ck_analysis_score_range"),
        CheckConstraint("word_count >= 0", name="ck_analysis_word_count"),
        Index("ix_analysis_records_created_at", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    document_type: Mapped[str] = mapped_column(String(10), nullable=False)
    score: Mapped[int] = mapped_column(Integer, nullable=False)
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    word_count: Mapped[int] = mapped_column(Integer, nullable=False)
    findings: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP")
    )


class KnowledgeDocument(Base):
    __tablename__ = "knowledge_documents"
    __table_args__ = (
        Index("ix_knowledge_documents_created_at", "created_at"),
    )

    id: Mapped[str] = mapped_column(
        ForeignKey("analysis_records.id", ondelete="CASCADE"), primary_key=True
    )
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    document_type: Mapped[str] = mapped_column(String(10), nullable=False)
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP")
    )


class DocumentChunk(Base):
    __tablename__ = "document_chunks"
    __table_args__ = (
        UniqueConstraint(
            "document_id", "chunk_index", name="uq_document_chunks_document_index"
        ),
        Index(
            "ft_document_chunks_content",
            "content",
            mysql_prefix="FULLTEXT",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[str] = mapped_column(
        ForeignKey("knowledge_documents.id", ondelete="CASCADE"), nullable=False
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[list[float] | None] = mapped_column(
        JSON(none_as_null=True), nullable=True
    )


def build_engine(database_url: str) -> Engine:
    """Create an engine with SQLite test support or a pooled SQL database."""
    if database_url.startswith("sqlite"):
        return create_engine(
            database_url,
            connect_args={"check_same_thread": False},
            pool_pre_ping=True,
        )
    return create_engine(
        database_url,
        pool_size=10,
        max_overflow=20,
        pool_timeout=30,
        pool_recycle=1800,
        pool_pre_ping=True,
    )


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    """Read and validate the Laragon MySQL URL once per application process."""
    database_url = os.getenv("DATABASE_URL", "").strip()
    if not database_url:
        raise ValueError(
            "DATABASE_URL belum diatur. Ikuti petunjuk Laragon di README.md."
        )
    if not database_url.startswith("mysql+pymysql://"):
        raise ValueError("DATABASE_URL harus menunjuk ke MySQL Laragon (PyMySQL).")
    return build_engine(database_url)


def check_database(engine: Engine | None = None) -> None:
    """Fail early if the configured database cannot answer a basic health query."""
    db_engine = engine or get_engine()
    with db_engine.connect() as connection:
        connection.execute(select(1))


def get_database_overview(engine: Engine | None = None) -> dict[str, object]:
    """Return the configured MySQL database name and server version."""
    db_engine = engine or get_engine()
    if db_engine.dialect.name == "mysql":
        with db_engine.connect() as connection:
            database_name, server_version = connection.execute(
                text("SELECT DATABASE(), VERSION()")
            ).one()
        return {
            "database": database_name or db_engine.url.database or "Tidak diketahui",
            "server": f"MySQL {server_version}",
        }
    if db_engine.dialect.name == "sqlite":
        return {
            "database": db_engine.url.database or "Tidak diketahui",
            "server": "sqlite (mode pengujian)",
        }
    raise ValueError("Overview database hanya mendukung MySQL dan SQLite untuk tes.")


def list_database_records(
    limit: int = 100, engine: Engine | None = None
) -> tuple[int, list[dict[str, object]]]:
    """Read actual stored rows for the database page, bounded to the newest records."""
    db_engine = engine or get_engine()
    with sessionmaker(bind=db_engine)() as session:
        total = session.scalar(select(func.count(AnalysisRecord.id))) or 0
        records = session.scalars(
            select(AnalysisRecord)
            .order_by(AnalysisRecord.created_at.desc())
            .limit(limit)
        ).all()
    rows = [
        {
            "ID lengkap": record.id,
            "Waktu dibuat": record.created_at,
            "Jenis file": record.document_type.upper(),
            "Skor": record.score,
            "Jumlah halaman": record.page_count,
            "Jumlah kata": record.word_count,
            "Rincian indikator": record.findings,
        }
        for record in records
    ]
    return total, rows


def save_analysis(
    document_type: str,
    page_count: int | None,
    findings: dict,
    filename: str | None = None,
    document_text: str | None = None,
    engine: Engine | None = None,
    embedding_fn: Callable[[list[str]], list[list[float]]] | None = None,
) -> str:
    """Persist analysis metrics and optionally index document text for chat."""
    if (filename is None) != (document_text is None):
        raise ValueError("filename dan document_text harus diberikan bersamaan.")

    db_engine = engine or get_engine()
    stored_findings = dict(findings)
    list_matches = stored_findings.pop("list_matches", [])
    stored_findings["list_match_count"] = len(list_matches)
    record = AnalysisRecord(
        document_type=document_type,
        score=findings["total_score"],
        page_count=page_count,
        word_count=findings["word_count"],
        findings=stored_findings,
    )
    chunks: list[str] = []
    embeddings: list[list[float] | None] = []
    if filename is not None and document_text is not None:
        chunks = split_document_text(document_text)
        if not chunks:
            raise ValueError("Teks dokumen kosong, tidak dapat disimpan untuk chatbot.")

        if embedding_fn is None:
            embeddings.extend([None] * len(chunks))
        else:
            generated_embeddings = embedding_fn(chunks)
            if len(generated_embeddings) != len(chunks):
                raise ValueError(
                    "Jumlah embedding harus sama dengan jumlah potongan dokumen."
                )
            embeddings.extend(generated_embeddings)

    with sessionmaker(bind=db_engine)() as session:
        session.add(record)
        if filename is not None and document_text is not None:
            session.flush()
            session.add(
                KnowledgeDocument(
                    id=record.id,
                    filename=filename[:255],
                    document_type=document_type,
                    page_count=page_count,
                )
            )
            session.flush()
            session.add_all(
                DocumentChunk(
                    document_id=record.id,
                    chunk_index=index,
                    content=chunk,
                    embedding=embedding,
                )
                for index, (chunk, embedding) in enumerate(
                    zip(chunks, embeddings), start=1
                )
            )
        session.commit()
        return record.id


def split_document_text(
    document_text: str, chunk_size: int = 1200, overlap: int = 150
) -> list[str]:
    """Split extracted text into searchable pieces with a small context overlap."""
    if chunk_size < 1 or overlap < 0 or overlap >= chunk_size:
        raise ValueError("Ukuran potongan dan overlap dokumen tidak valid.")

    text_to_split = document_text.strip()
    chunks = []
    start = 0
    while start < len(text_to_split):
        end = min(start + chunk_size, len(text_to_split))
        if end < len(text_to_split):
            boundary = text_to_split.rfind(" ", start, end)
            if boundary > start + chunk_size // 2:
                end = boundary

        chunk = text_to_split[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end == len(text_to_split):
            break
        start = max(end - overlap, start + 1)

    return chunks


def list_knowledge_documents(engine: Engine | None = None) -> list[dict[str, object]]:
    """List documents currently indexed for chatbot retrieval."""
    db_engine = engine or get_engine()
    with sessionmaker(bind=db_engine)() as session:
        documents = session.scalars(
            select(KnowledgeDocument).order_by(KnowledgeDocument.created_at.desc())
        ).all()
        counts = dict(
            session.execute(
                select(DocumentChunk.document_id, func.count(DocumentChunk.id))
                .group_by(DocumentChunk.document_id)
            ).all()
        )
    return [
        {
            "id": document.id,
            "filename": document.filename,
            "document_type": document.document_type.upper(),
            "page_count": document.page_count,
            "created_at": document.created_at,
            "chunk_count": counts.get(document.id, 0),
        }
        for document in documents
    ]


def get_knowledge_document_chunks(
    document_id: str, engine: Engine | None = None
) -> list[dict[str, object]]:
    """Return all stored chunks for one selected chatbot document."""
    db_engine = engine or get_engine()
    with sessionmaker(bind=db_engine)() as session:
        rows = session.execute(
            select(
                KnowledgeDocument.filename,
                DocumentChunk.chunk_index,
                DocumentChunk.content,
            )
            .join(
                KnowledgeDocument,
                KnowledgeDocument.id == DocumentChunk.document_id,
            )
            .where(DocumentChunk.document_id == document_id)
            .order_by(DocumentChunk.chunk_index)
        ).mappings().all()
    return [
        {
            "filename": row["filename"],
            "chunk_index": row["chunk_index"],
            "content": row["content"],
        }
        for row in rows
    ]


def get_knowledge_document_score(
    document_id: str, engine: Engine | None = None
) -> int | None:
    """Return the saved rule-based score for a document indexed by the chatbot."""
    db_engine = engine or get_engine()
    with sessionmaker(bind=db_engine)() as session:
        return session.scalar(
            select(AnalysisRecord.score).where(AnalysisRecord.id == document_id)
        )


def get_knowledge_document_word_count(
    document_id: str | None = None, engine: Engine | None = None
) -> int | None:
    """Return word counts for one indexed document or all indexed documents."""
    db_engine = engine or get_engine()
    statement = (
        select(func.sum(AnalysisRecord.word_count))
        .join(KnowledgeDocument, KnowledgeDocument.id == AnalysisRecord.id)
    )
    if document_id is not None:
        statement = statement.where(AnalysisRecord.id == document_id)
    with sessionmaker(bind=db_engine)() as session:
        word_count = session.scalar(statement)
    return int(word_count) if word_count is not None else None


def search_knowledge_chunks(
    query: str,
    document_id: str | None = None,
    limit: int = 5,
    engine: Engine | None = None,
    query_embedding: list[float] | None = None,
) -> list[dict[str, object]]:
    """Retrieve document chunks by vector similarity, with keyword fallback."""
    normalized_query = query.strip()
    if not normalized_query:
        return []
    if limit < 1:
        raise ValueError("limit harus lebih besar dari nol.")

    db_engine = engine or get_engine()
    if query_embedding is not None:
        if not query_embedding:
            raise ValueError("Embedding pertanyaan tidak boleh kosong.")
        if not all(isinstance(value, (int, float)) for value in query_embedding):
            raise ValueError("Embedding pertanyaan harus berisi angka.")

        query_norm = sqrt(fsum(value * value for value in query_embedding))
        if query_norm == 0:
            raise ValueError("Embedding pertanyaan tidak boleh berupa vektor nol.")

        if db_engine.dialect.name not in {"mysql", "sqlite"}:
            raise ValueError("Pencarian dokumen hanya mendukung MySQL dan SQLite.")

        statement = (
            select(
                KnowledgeDocument.filename,
                DocumentChunk.document_id,
                DocumentChunk.chunk_index,
                DocumentChunk.content,
                DocumentChunk.embedding,
            )
            .join(
                KnowledgeDocument,
                KnowledgeDocument.id == DocumentChunk.document_id,
            )
            .where(DocumentChunk.embedding.is_not(None))
        )
        if document_id is not None:
            statement = statement.where(DocumentChunk.document_id == document_id)

        with sessionmaker(bind=db_engine)() as session:
            rows = session.execute(statement).mappings().all()

        ranked_chunks = []
        for row in rows:
            chunk_embedding = row["embedding"]
            if chunk_embedding is None:
                continue
            if not isinstance(chunk_embedding, list) or not all(
                isinstance(value, (int, float)) for value in chunk_embedding
            ):
                raise ValueError("Embedding dokumen tersimpan dalam format tidak valid.")
            if len(chunk_embedding) != len(query_embedding):
                raise ValueError(
                    "Dimensi embedding pertanyaan dan dokumen tidak sama. "
                    "Buat ulang embedding dokumen dengan model yang sama."
                )

            chunk_norm = sqrt(fsum(value * value for value in chunk_embedding))
            if chunk_norm == 0:
                continue
            similarity = fsum(
                query_value * chunk_value
                for query_value, chunk_value in zip(query_embedding, chunk_embedding)
            ) / (query_norm * chunk_norm)
            if similarity >= MIN_VECTOR_SIMILARITY:
                ranked_chunks.append(
                    {
                        "filename": row["filename"],
                        "chunk_index": row["chunk_index"],
                        "content": row["content"],
                        "similarity": similarity,
                    }
                )

        ranked_chunks.sort(key=lambda chunk: float(chunk["similarity"]), reverse=True)
        results = ranked_chunks[:limit]
        if len(results) < limit:
            keyword_chunks = _search_keyword_knowledge_chunks(
                normalized_query,
                document_id=document_id,
                limit=limit,
                engine=db_engine,
            )
            seen = {
                (chunk["filename"], chunk["chunk_index"], chunk["content"])
                for chunk in results
            }
            for chunk in keyword_chunks:
                key = (chunk["filename"], chunk["chunk_index"], chunk["content"])
                if key not in seen:
                    results.append(chunk)
                    seen.add(key)
                if len(results) == limit:
                    break
        return results

    return _search_keyword_knowledge_chunks(
        normalized_query,
        document_id=document_id,
        limit=limit,
        engine=db_engine,
    )


def _search_keyword_knowledge_chunks(
    normalized_query: str,
    document_id: str | None,
    limit: int,
    engine: Engine,
) -> list[dict[str, object]]:
    """Keep lexical search available for chunks without stored embeddings."""
    if engine.dialect.name == "mysql":
        statement = """
            SELECT d.filename, c.chunk_index, c.content
            FROM document_chunks AS c
            JOIN knowledge_documents AS d ON d.id = c.document_id
            WHERE MATCH(c.content) AGAINST (:query IN NATURAL LANGUAGE MODE)
        """
        params: dict[str, object] = {"query": normalized_query, "limit": limit}
        if document_id is not None:
            statement += " AND d.id = :document_id"
            params["document_id"] = document_id
        statement += """
            ORDER BY MATCH(c.content) AGAINST (:query IN NATURAL LANGUAGE MODE) DESC
            LIMIT :limit
        """
        with engine.connect() as connection:
            rows = connection.execute(text(statement), params).mappings().all()
        return [
            {
                "filename": row["filename"],
                "chunk_index": row["chunk_index"],
                "content": row["content"],
            }
            for row in rows
        ]

    if engine.dialect.name == "sqlite":
        with sessionmaker(bind=engine)() as session:
            statement = (
                select(DocumentChunk, KnowledgeDocument.filename)
                .join(KnowledgeDocument, KnowledgeDocument.id == DocumentChunk.document_id)
                .where(DocumentChunk.content.contains(normalized_query, autoescape=True))
                .order_by(DocumentChunk.document_id, DocumentChunk.chunk_index)
                .limit(limit)
            )
            if document_id is not None:
                statement = statement.where(DocumentChunk.document_id == document_id)
            rows = session.execute(statement).all()
        return [
            {
                "filename": filename,
                "chunk_index": chunk.chunk_index,
                "content": chunk.content,
            }
            for chunk, filename in rows
        ]

    raise ValueError("Pencarian dokumen hanya mendukung MySQL dan SQLite.")


def delete_knowledge_document(
    document_id: str, engine: Engine | None = None
) -> bool:
    """Delete indexed text while preserving the analysis summary."""
    db_engine = engine or get_engine()
    with sessionmaker(bind=db_engine)() as session:
        document = session.get(KnowledgeDocument, document_id)
        if document is None:
            return False
        session.execute(
            delete(DocumentChunk).where(DocumentChunk.document_id == document_id)
        )
        session.delete(document)
        session.commit()
        return True


def list_recent_analyses(
    limit: int = 50, engine: Engine | None = None
) -> tuple[int, float | None, list[dict]]:
    """Return dashboard totals and a bounded list of recent findings."""
    db_engine = engine or get_engine()
    with sessionmaker(bind=db_engine)() as session:
        total, average = session.execute(
            select(func.count(AnalysisRecord.id), func.avg(AnalysisRecord.score))
        ).one()
        records = session.scalars(
            select(AnalysisRecord)
            .order_by(AnalysisRecord.created_at.desc())
            .limit(limit)
        ).all()
        history = [
            {
                "ID": record.id[:8],
                "Waktu": record.created_at,
                "Format": record.document_type.upper(),
                "Skor": record.score,
                "Halaman": record.page_count if record.page_count is not None else "—",
                "Kata": record.word_count,
                "Temuan": record.findings,
            }
            for record in records
        ]
    return total, float(average) if average is not None else None, history

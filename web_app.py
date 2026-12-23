import json
import logging
import os
import secrets
from datetime import datetime
from pathlib import Path

from flask import Flask, flash, redirect, render_template, request, session, url_for
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.utils import secure_filename

from chatbot import answer_question
from database import (
    delete_knowledge_document,
    get_database_overview,
    list_database_records,
    list_knowledge_documents,
    list_recent_analyses,
    save_analysis,
)
from detector import analyze_text, extract_document
from embeddings import embed_texts
from local_llm import generate_answer
from model_errors import LocalModelUnavailableError


logger = logging.getLogger(__name__)
CHAT_HISTORY_FILE = Path(__file__).with_name("chat_history.json")
STATUS_TEXT = {
    "high": {
        "label": "Indikasi tinggi",
        "description": (
            "Sejumlah pola penulisan terdeteksi. Tinjau temuan sebelum "
            "mengambil keputusan."
        ),
    },
    "mixed": {
        "label": "Perlu ditinjau",
        "description": (
            "Beberapa pola ditemukan, tetapi hasil belum menunjukkan "
            "kecenderungan yang kuat."
        ),
    },
    "low": {
        "label": "Indikasi rendah",
        "description": "Sedikit pola yang diperiksa terdeteksi pada dokumen ini.",
    },
}

app = Flask(__name__)
app.config["SECRET_KEY"] = os.getenv("FLASK_SECRET_KEY") or secrets.token_hex(32)
app.config["MAX_CONTENT_LENGTH"] = 30 * 1024 * 1024
ANALYSIS_RESULTS: dict[str, dict] = {}


class UploadedDocument:
    """Adapt an in-memory browser upload to the document extractor interface."""

    def __init__(self, filename: str, content: bytes):
        self.name = filename
        self._content = content

    def getvalue(self) -> bytes:
        return self._content


def load_chat_history() -> list[dict[str, str]]:
    if not CHAT_HISTORY_FILE.exists():
        return []
    try:
        history = json.loads(CHAT_HISTORY_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        logger.exception("Failed to read chatbot history file")
        return []
    return history if isinstance(history, list) else []


def save_chat_question(question: str, document_name: str) -> None:
    history = load_chat_history()
    history.append(
        {
            "timestamp": datetime.now().astimezone().isoformat(timespec="seconds"),
            "question": question,
            "document": document_name,
        }
    )
    CHAT_HISTORY_FILE.write_text(
        json.dumps(history, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def database_error_message(error: Exception) -> str:
    logger.exception("Database operation failed", exc_info=error)
    return "Database lokal belum dapat diakses. Pastikan MySQL Laragon aktif."


def analysis_context(analysis: dict | None = None) -> dict:
    if analysis is None:
        analysis_id = session.get("current_analysis_id")
        analysis = ANALYSIS_RESULTS.get(analysis_id)
    return {
        "analysis": analysis,
        "status_text": STATUS_TEXT,
    }


@app.get("/")
def analysis_page():
    return render_template("analysis.html", **analysis_context())


@app.post("/analyze")
def analyze_upload():
    uploaded = request.files.get("document")
    if uploaded is None or not uploaded.filename:
        flash("Pilih file PDF atau Word terlebih dahulu.", "error")
        return redirect(url_for("analysis_page"))

    filename = secure_filename(uploaded.filename)
    document_type = filename.rsplit(".", 1)[-1].lower()
    if document_type not in {"pdf", "docx"}:
        flash("Format yang didukung hanya PDF dan Word (.docx).", "error")
        return redirect(url_for("analysis_page"))

    try:
        file_content = uploaded.read()
        document, page_count, metadata = extract_document(
            UploadedDocument(filename, file_content)
        )
        findings = analyze_text(document)
        save_for_chatbot = request.form.get("save_for_chatbot") == "on"
        record_id = save_analysis(
            document_type,
            page_count,
            findings,
            filename=filename if save_for_chatbot else None,
            document_text=document if save_for_chatbot else None,
            embedding_fn=embed_texts if save_for_chatbot else None,
        )
    except LocalModelUnavailableError as error:
        logger.exception("A required local model is unavailable")
        flash(str(error), "error")
        return redirect(url_for("analysis_page"))
    except ValueError as error:
        flash(f"Dokumen belum dapat dianalisis. {error}", "error")
        return redirect(url_for("analysis_page"))
    except SQLAlchemyError as error:
        flash(database_error_message(error), "error")
        return redirect(url_for("analysis_page"))

    ANALYSIS_RESULTS[record_id] = {
        "record_id": record_id,
        "document_type": document_type,
        "page_count": page_count,
        "metadata": metadata,
        "findings": findings,
        "saved_for_chatbot": save_for_chatbot,
    }
    session["current_analysis_id"] = record_id
    flash("Analisis dokumen selesai.", "success")
    return redirect(url_for("analysis_page"))


@app.get("/chat")
def chat_page():
    try:
        documents = list_knowledge_documents()
    except (SQLAlchemyError, ValueError) as error:
        documents = []
        flash(database_error_message(error), "error")
    return render_template(
        "chat.html",
        documents=documents,
        selected_document_id=request.args.get("document_id", ""),
        messages=session.get("chat_messages", []),
        question_history=list(reversed(load_chat_history()[-20:])),
    )


@app.get("/chat-history.json")
def download_chat_history():
    response = app.response_class(
        json.dumps(load_chat_history(), ensure_ascii=False, indent=2),
        mimetype="application/json",
    )
    response.headers["Content-Disposition"] = (
        'attachment; filename="chat_history.json"'
    )
    return response


@app.post("/chat")
def ask_chatbot():
    question = request.form.get("question", "").strip()
    document_id = request.form.get("document_id", "").strip() or None
    try:
        documents = list_knowledge_documents()
        document_by_id = {document["id"]: document for document in documents}
        if document_id is not None and document_id not in document_by_id:
            raise ValueError("Dokumen pilihan tidak ditemukan. Muat ulang halaman.")
        answer, sources = answer_question(
            question,
            document_id=document_id,
            embedding_fn=embed_texts,
            answer_generator=generate_answer,
        )
    except LocalModelUnavailableError as error:
        logger.exception("A required local model is unavailable")
        flash(str(error), "error")
        return redirect(url_for("chat_page", document_id=document_id or ""))
    except ValueError as error:
        flash(str(error), "error")
        return redirect(url_for("chat_page", document_id=document_id or ""))
    except SQLAlchemyError as error:
        flash(database_error_message(error), "error")
        return redirect(url_for("chat_page", document_id=document_id or ""))

    document_name = (
        document_by_id[document_id]["filename"]
        if document_id is not None
        else "Semua dokumen"
    )
    try:
        save_chat_question(question, document_name)
    except OSError as error:
        logger.exception("Failed to save chatbot question history")
        flash("Pertanyaan terjawab, tetapi gagal dicatat ke chat_history.json.", "error")

    messages = session.get("chat_messages", [])
    messages.extend(
        [
            {"role": "user", "content": question},
            {"role": "assistant", "content": answer, "sources": sources},
        ]
    )
    session["chat_messages"] = messages[-4:]
    return redirect(url_for("chat_page", document_id=document_id or ""))


@app.post("/documents/<document_id>/delete")
def remove_chat_document(document_id: str):
    if request.form.get("confirm_delete") != "on":
        flash("Centang konfirmasi sebelum menghapus teks dokumen.", "error")
        return redirect(url_for("chat_page"))
    try:
        deleted = delete_knowledge_document(document_id)
    except SQLAlchemyError as error:
        flash(database_error_message(error), "error")
        return redirect(url_for("chat_page"))
    if deleted:
        flash("Teks dokumen dihapus. Ringkasan analisis tetap tersimpan.", "success")
    else:
        flash("Dokumen tidak ditemukan.", "error")
    return redirect(url_for("chat_page"))


@app.get("/history")
def history_page():
    try:
        total, average, history = list_recent_analyses()
    except SQLAlchemyError as error:
        total, average, history = 0, None, []
        flash(database_error_message(error), "error")
    return render_template(
        "history.html",
        total=total,
        average=average,
        history=history,
    )


@app.get("/database")
def database_page():
    try:
        overview = get_database_overview()
        total, records = list_database_records()
    except SQLAlchemyError as error:
        overview, total, records = None, 0, []
        flash(database_error_message(error), "error")
    except ValueError as error:
        overview, total, records = None, 0, []
        flash(str(error), "error")
    return render_template(
        "database.html",
        overview=overview,
        total=total,
        records=records,
    )


@app.errorhandler(413)
def request_entity_too_large(_error):
    flash("Ukuran file maksimal 30 MB.", "error")
    return redirect(url_for("analysis_page"))


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)

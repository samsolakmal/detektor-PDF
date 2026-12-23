from functools import lru_cache

from sentence_transformers import SentenceTransformer

from model_errors import LocalModelUnavailableError


MODEL_NAME = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"


@lru_cache(maxsize=1)
def _load_model() -> SentenceTransformer:
    try:
        return SentenceTransformer(MODEL_NAME, local_files_only=True)
    except OSError as error:
        raise LocalModelUnavailableError(
            "Model embedding belum tersedia secara lokal. Jalankan "
            "`python download_models.py` sekali saat internet tersedia."
        ) from error


def embed_texts(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []

    cleaned_texts = [text.strip() for text in texts]
    if any(not text for text in cleaned_texts):
        raise ValueError("Teks untuk dibuatkan embedding tidak boleh kosong.")

    vectors = _load_model().encode(
        cleaned_texts,
        normalize_embeddings=True,
        convert_to_numpy=True,
    )
    return vectors.tolist()
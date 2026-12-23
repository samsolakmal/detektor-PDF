from huggingface_hub import snapshot_download

from embeddings import MODEL_NAME as EMBEDDING_MODEL_NAME
from local_llm import MODEL_NAME as LANGUAGE_MODEL_NAME


def main() -> None:
    for model_name in (EMBEDDING_MODEL_NAME, LANGUAGE_MODEL_NAME):
        print(f"Menyiapkan model lokal: {model_name}")
        model_path = snapshot_download(repo_id=model_name)
        print(f"Model tersedia di: {model_path}")


if __name__ == "__main__":
    main()

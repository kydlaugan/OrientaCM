"""Script d'indexation des 1 711 chunks dans la base vectorielle locale ChromaDB (embeddings multilingues ONNX)."""

from __future__ import annotations

import contextlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from config import Config
from services.retriever_service import normalize_region


def flatten_meta(chunk: dict) -> dict:
    """ChromaDB n'accepte que des métadonnées scalaires (str, int, float, bool)."""
    meta = chunk.get("metadata", {})
    out: dict = {
        "doc_type": str(chunk.get("doc_type", "")),
        "title": str(chunk.get("title", ""))[:300],
    }
    region = meta.get("region")
    if region:
        out["region_norm"] = normalize_region(str(region))
    for k, v in meta.items():
        if isinstance(v, list):
            out[k] = ", ".join(str(x) for x in v)
        elif v is not None:
            out[k] = v
    return out


def embed_batch(texts: list[str], provider: str) -> list[list[float]]:
    if provider == "local":
        model_name = Config.LOCAL_EMBEDDING_MODEL
        use_e5_prefix = "e5" in model_name.lower()
        prefixed = [f"passage: {t}" if use_e5_prefix else t for t in texts]

        # 1. FastEmbed (ONNX Runtime, rapide et léger en RAM sur CPU)
        if not hasattr(embed_batch, "_backend"):
            try:
                from fastembed import TextEmbedding

                print(f"Chargement du modèle d'embeddings local (FastEmbed ONNX) : {model_name} ...")
                embed_batch._fe_model = TextEmbedding(
                    model_name=model_name,
                    cache_dir=Config.FASTEMBED_CACHE_DIR,
                )
                embed_batch._backend = "fastembed"
            except Exception as exc:
                print(f"FastEmbed indisponible ({exc}), tentative avec sentence-transformers...")
                from sentence_transformers import SentenceTransformer

                print(f"Chargement du modèle d'embeddings local (SentenceTransformers) : {model_name} ...")
                embed_batch._st_model = SentenceTransformer(model_name)
                embed_batch._backend = "sentence-transformers"

        if embed_batch._backend == "fastembed":
            return [vec.tolist() for vec in embed_batch._fe_model.embed(prefixed)]
        return embed_batch._st_model.encode(prefixed, normalize_embeddings=True).tolist()

    if provider == "gemini":
        from google import genai

        client = genai.Client(api_key=Config.GEMINI_API_KEY)
        return [
            client.models.embed_content(model="text-embedding-004", contents=t).embeddings[0].values
            for t in texts
        ]

    if provider == "openai":
        from openai import OpenAI

        client = OpenAI(api_key=Config.OPENAI_API_KEY, base_url=Config.OPENAI_BASE_URL)
        resp = client.embeddings.create(model="text-embedding-3-small", input=texts)
        return [d.embedding for d in resp.data]

    raise ValueError(f"EMBEDDING_PROVIDER inconnu : {provider}")


def main() -> None:
    import chromadb

    t0 = time.time()
    chunks = [json.loads(line) for line in Config.CHUNKS_PATH.open("r", encoding="utf-8") if line.strip()]
    print(f"Indexation de {len(chunks)} chunks dans ChromaDB ({Config.CHROMA_PERSIST_DIR}) ...")

    client = chromadb.PersistentClient(path=Config.CHROMA_PERSIST_DIR)
    # Recréation propre si les dimensions/modèles ont changé
    with contextlib.suppress(Exception):
        client.delete_collection(name=Config.CHROMA_COLLECTION)
    collection = client.get_or_create_collection(
        name=Config.CHROMA_COLLECTION,
        metadata={"hnsw:space": "cosine"},
    )

    batch_size = 64
    for i in range(0, len(chunks), batch_size):
        batch = chunks[i : i + batch_size]
        texts = [f"{c.get('title', '')}\n{c['text']}" for c in batch]
        embeddings = embed_batch(texts, Config.EMBEDDING_PROVIDER)
        collection.upsert(
            ids=[c["chunk_id"] for c in batch],
            documents=[c["text"] for c in batch],
            embeddings=embeddings,
            metadatas=[flatten_meta(c) for c in batch],
        )
        print(f"  -> {min(i + batch_size, len(chunks))}/{len(chunks)} chunks indexés ({time.time() - t0:.1f}s)")

    print(
        f"Indexation ChromaDB terminée ({collection.count()} vecteurs en {time.time() - t0:.1f}s) ! "
        "Activez USE_CHROMADB=true dans votre fichier .env."
    )


if __name__ == "__main__":
    main()

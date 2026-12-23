"""Configuration centralisée chargée depuis les variables d'environnement (.env)."""

import os
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

BASE_DIR = Path(__file__).resolve().parent


class Config:
    # Chemins des données
    RAG_DATA_DIR = Path(os.getenv("RAG_DATA_DIR", str(BASE_DIR / "rag_data"))).resolve()
    CHUNKS_PATH = RAG_DATA_DIR / "rag_chunks.jsonl"
    IPES_PATH = RAG_DATA_DIR / "ipes_structured.json"
    CADRE_PATH = RAG_DATA_DIR / "cadre_reglementaire_et_stats.json"
    INDEXES_DIR = RAG_DATA_DIR / "indexes"

    # LLM
    LLM_PROVIDER = os.getenv("LLM_PROVIDER", "gemini").strip().lower()
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
    GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
    GEMINI_FALLBACK_MODELS = [
        m.strip()
        for m in os.getenv("GEMINI_FALLBACK_MODELS", "gemini-3.1-flash-lite").split(",")
        if m.strip()
    ]

    OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
    OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip()
    OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "").strip() or None

    # RAG / Vector DB optionnelle
    USE_CHROMADB = os.getenv("USE_CHROMADB", "true").strip().lower() in ("1", "true", "yes")
    CHROMA_PERSIST_DIR = str(Path(os.getenv("CHROMA_PERSIST_DIR", str(BASE_DIR / "chroma_ipes_db"))).resolve())
    CHROMA_COLLECTION = os.getenv("CHROMA_COLLECTION", "ipes_cameroun_2022").strip()
    EMBEDDING_PROVIDER = os.getenv("EMBEDDING_PROVIDER", "local").strip().lower()
    LOCAL_EMBEDDING_MODEL = os.getenv(
        "LOCAL_EMBEDDING_MODEL", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    ).strip()
    FASTEMBED_CACHE_DIR = str(
        Path(os.getenv("FASTEMBED_CACHE_PATH", str(BASE_DIR / ".cache" / "fastembed"))).resolve()
    )

    # Django & Persistance
    FLASK_HOST = os.getenv("FLASK_HOST", "127.0.0.1")
    FLASK_PORT = int(os.getenv("FLASK_PORT", "5000"))
    FLASK_DEBUG = os.getenv("FLASK_DEBUG", "true").strip().lower() in ("1", "true", "yes")
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-key-ipes-cm")
    DATABASE_PATH = str(
        Path(os.getenv("DJANGO_DB_PATH", str(BASE_DIR / "data" / "scoguide.sqlite3"))).resolve()
    )
    TOKEN_MAX_AGE_SECONDS = int(os.getenv("TOKEN_MAX_AGE_SECONDS", str(60 * 60 * 24 * 7)))

    # Agent & LangGraph
    MAX_TOOL_STEPS = int(os.getenv("MAX_TOOL_STEPS", "4"))
    MAX_HISTORY_TURNS = int(os.getenv("MAX_HISTORY_TURNS", "12"))
    ENABLE_WEB_SEARCH = os.getenv("ENABLE_WEB_SEARCH", "true").strip().lower() in ("1", "true", "yes")
    WEB_SEARCH_TIMEOUT_SECONDS = float(os.getenv("WEB_SEARCH_TIMEOUT_SECONDS", "6.0"))
    WEB_SEARCH_MAX_RESULTS = int(os.getenv("WEB_SEARCH_MAX_RESULTS", "5"))

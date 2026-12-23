"""Moteur de recherche Hybride (BM25+ sans accent + expansion de synonymes + ChromaDB RRF optionnel)."""

from __future__ import annotations

import json
import logging
import math
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from config import Config

logger = logging.getLogger(__name__)

# Mots vides FR/EN courants pour améliorer la précision BM25
STOPWORDS = {
    "le", "la", "les", "un", "une", "des", "de", "du", "d", "au", "aux", "en", "et", "ou",
    "a", "est", "sont", "pour", "par", "sur", "dans", "avec", "sans", "que", "qui", "quoi",
    "quel", "quelle", "quels", "quelles", "je", "tu", "il", "elle", "nous", "vous", "ils",
    "mon", "ma", "mes", "ce", "cet", "cette", "ces", "se", "ne", "pas", "plus", "veux",
    "voudrais", "faire", "etudier", "ecole", "ecoles", "institut", "instituts", "cameroun",
    "the", "and", "for", "with", "from", "that", "this", "what", "which", "where", "want",
    "study", "school", "schools", "in", "of", "to", "on", "at", "by", "or", "is", "are",
}

# Expansion légère de synonymes métier (langage naturel d'un élève de Terminale -> vocabulaire MINESUP)
ORIENTATION_SYNONYMS: dict[str, list[str]] = {
    "developpeur": ["genie", "logiciel", "software", "informatique", "web"],
    "programmeur": ["genie", "logiciel", "software", "informatique"],
    "codeur": ["genie", "logiciel", "software", "informatique"],
    "cybersecurite": ["reseaux", "securite", "network", "security", "telecom"],
    "ia": ["informatique", "logiciel", "systemes", "information", "data"],
    "infirmier": ["infirmieres", "nursing", "medico", "sanitaires", "sante"],
    "infirmiere": ["infirmieres", "nursing", "medico", "sanitaires", "sante"],
    "medecine": ["medico", "sanitaires", "biomedicales", "sante", "medical"],
    "pharmacie": ["pharmaceutiques", "pharmacy", "biomedicales", "sante"],
    "sage": ["sage", "femme", "midwifery", "medico"],
    "kine": ["kinesitherapie", "physiotherapy", "medico"],
    "labo": ["laboratoire", "laboratory", "biomedicales", "analyse"],
    "comptable": ["comptabilite", "accountancy", "gestion", "finance", "audit"],
    "banquier": ["banque", "banking", "finance", "microfinance", "assurance"],
    "rh": ["ressources", "humaines", "human", "resource", "management"],
    "avocat": ["droit", "juridiques", "legal", "law", "judiciaire"],
    "juriste": ["droit", "juridiques", "legal", "law", "affaires"],
    "douane": ["douane", "transit", "customs", "logistique", "transport"],
    "btp": ["genie", "civil", "batiment", "travaux", "publics", "topographe"],
    "architecte": ["architecture", "urbanisme", "genie", "civil", "batiment"],
    "electricien": ["electrotechnique", "genie", "electrique", "electrical"],
    "mecanicien": ["mecanique", "mechanical", "automobile", "mecatronique"],
    "agriculture": ["agriculture", "agronomie", "production", "vegetale", "animale", "agropastoral"],
    "agronome": ["agronomie", "agriculture", "elevage", "production", "rurale"],
    "journaliste": ["journalisme", "journalism", "communication", "audiovisuel"],
    "hotel": ["hotellerie", "hotel", "tourisme", "restauration", "catering"],
    "cuisine": ["restauration", "culinaire", "gastronomique", "catering", "hotellerie"],
    "prepa": ["preparatoires", "cpge", "mpsi", "pcsi", "ecs", "concours"],
    "cpge": ["preparatoires", "cpge", "mpsi", "pcsi", "tsi", "bcpst", "ecs"],
    "ingenieur": ["ingenieur", "polytechnique", "engineering", "cycle"],
    "bilingue": ["bts", "hnd", "bilingual", "bilingue"],
    "etat": ["etat", "etats", "publique", "publiques", "universites", "liste"],
    "etats": ["etat", "publique", "publiques", "universites", "liste"],
    "universite": ["universites", "etat", "faculte", "minesup"],
    "universites": ["universite", "etat", "faculte", "minesup"],
    "publique": ["publiques", "etat", "universites"],
    "publiques": ["publique", "etat", "universites"],
    "pubic": ["public", "publique", "publiques", "etat", "universites"],
    "prive": ["privee", "privees", "ipes", "universites"],
    "privees": ["prive", "privee", "ipes", "universites"],
}


def normalize_text(text: Any) -> str:
    """Supprime les accents et met en minuscules."""
    if not text:
        return ""
    if not isinstance(text, str):
        text = str(text)
    nfkd = unicodedata.normalize("NFD", text)
    return "".join(c for c in nfkd if unicodedata.category(c) != "Mn").lower()


def normalize_language(langue: Any) -> str:
    """Normalise un filtre de langue (FR/EN/Bilingue et alias courants)."""
    l_norm = normalize_text(langue).strip()
    if not l_norm:
        return ""
    if l_norm in ("fr", "french", "francais", "francophone"):
        return "francais"
    if l_norm in ("en", "eng", "english", "anglais", "anglophone"):
        return "anglais"
    if l_norm in ("bilingue", "bilingual", "fr/en", "en/fr", "francais/anglais"):
        return "bilingue"
    return l_norm


def language_matches(query_langue: Any, candidate_langs: list[str]) -> bool:
    """Vérifie si les langues d'un IPES/chunk correspondent au filtre demandé."""
    l_norm = normalize_language(query_langue)
    if not l_norm:
        return True
    langs = [normalize_text(x) for x in (candidate_langs or []) if x]
    if l_norm == "bilingue":
        return "francais" in langs and "anglais" in langs
    return any(l_norm in x for x in langs)


def normalize_region(text: str) -> str:
    """Normalise un nom de région camerounaise (sans accents, tirets/espaces unifiés)."""
    return re.sub(r"[\s\-_]+", " ", normalize_text(text)).strip()


def region_matches(query_region: str, candidate_region: str) -> bool:
    """Évite les faux positifs entre 'Ouest'/'Nord-Ouest', 'Nord'/'Extrême-Nord', 'Sud'/'Sud-Ouest'."""
    q = normalize_region(query_region)
    c = normalize_region(candidate_region)
    if not q:
        return True
    return q == c


def tokenize(text: str, remove_stopwords: bool = True) -> list[str]:
    norm = normalize_text(text)
    tokens = re.findall(r"[a-z0-9]{2,}", norm)
    if remove_stopwords:
        filtered = [t for t in tokens if t not in STOPWORDS]
        return filtered or tokens
    return tokens


def expand_query_tokens(tokens: list[str]) -> list[str]:
    expanded = list(tokens)
    seen = set(tokens)
    for tok in tokens:
        for syn in ORIENTATION_SYNONYMS.get(tok, []):
            if syn not in seen:
                expanded.append(syn)
                seen.add(syn)
    return expanded


class HybridRetriever:
    """Moteur RAG hybride : BM25+ en mémoire + fusion RRF avec ChromaDB si activé."""

    def __init__(self, chunks_path: Path | None = None, use_chromadb: bool | None = None):
        self.chunks_path = chunks_path or Config.CHUNKS_PATH
        self.use_chromadb = Config.USE_CHROMADB if use_chromadb is None else use_chromadb

        self.chunks: list[dict[str, Any]] = []
        self.chunk_by_id: dict[str, dict[str, Any]] = {}

        # Structures BM25
        self.doc_freqs: dict[str, int] = defaultdict(int)
        self.doc_term_freqs: list[Counter[str]] = []
        self.doc_lengths: list[int] = []
        self.avg_doc_len: float = 1.0
        self.inverted_index: dict[str, list[int]] = defaultdict(list)

        # ChromaDB optionnel (recherche vectorielle dense locale)
        self.chroma_collection = None
        self.embed_fn = None
        self.vector_count: int = 0
        self.embedding_backend: str = "bm25-only"

        self._load_chunks()
        self._build_bm25_index()
        if self.use_chromadb:
            self._init_chromadb()

    def _load_chunks(self) -> None:
        if not self.chunks_path.exists():
            raise FileNotFoundError(f"Fichier RAG chunks introuvable : {self.chunks_path}")
        with self.chunks_path.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                item = json.loads(line)
                self.chunks.append(item)
                self.chunk_by_id[item["chunk_id"]] = item

    def _build_bm25_index(self) -> None:
        total_len = 0
        for idx, ch in enumerate(self.chunks):
            # Indexer titre + texte + métadonnées clés pour un rappel maximal
            meta = ch.get("metadata", {})
            meta_boost = " ".join(
                str(v)
                for k in ("denomination", "sigle", "region", "ville", "faculte", "diplomes", "domaines")
                if (v := meta.get(k))
            )
            tokens = tokenize(f"{ch.get('title', '')} {meta_boost} {ch.get('text', '')}")
            tf = Counter(tokens)
            self.doc_term_freqs.append(tf)
            dlen = len(tokens)
            self.doc_lengths.append(dlen)
            total_len += dlen
            for term in tf:
                self.doc_freqs[term] += 1
                self.inverted_index[term].append(idx)
        self.avg_doc_len = total_len / max(1, len(self.chunks))

    def _init_chromadb(self) -> None:
        """Initialise ChromaDB si disponible et indexé ; bascule silencieusement en BM25 sinon."""
        try:
            import chromadb

            client = chromadb.PersistentClient(path=Config.CHROMA_PERSIST_DIR)
            collection = client.get_collection(name=Config.CHROMA_COLLECTION)
            count = collection.count()
            if count == 0:
                print("[HybridRetriever] Collection ChromaDB vide, utilisation du mode BM25+.")
                return
            embed_fn, backend_label = self._build_query_embedder()
            if embed_fn is None:
                print("[HybridRetriever] Aucun moteur d'embeddings disponible, utilisation du mode BM25+.")
                return
            self.chroma_collection = collection
            self.embed_fn = embed_fn
            self.vector_count = count
            self.embedding_backend = backend_label
        except Exception as exc:
            print(f"[HybridRetriever] ChromaDB indisponible ({exc}), utilisation du mode BM25+.")
            self.chroma_collection = None

    @staticmethod
    def _build_query_embedder():
        provider = Config.EMBEDDING_PROVIDER
        if provider == "local":
            model_name = Config.LOCAL_EMBEDDING_MODEL
            # 1. FastEmbed (ONNX Runtime léger, rapide sur CPU)
            try:
                from fastembed import TextEmbedding

                fe_model = TextEmbedding(
                    model_name=model_name,
                    cache_dir=Config.FASTEMBED_CACHE_DIR,
                )
                use_e5_prefix = "e5" in model_name.lower()

                def _fe_embed(q: str) -> list[float]:
                    inp = f"query: {q}" if use_e5_prefix else q
                    vec = next(fe_model.embed([inp]))
                    return vec.tolist()

                return _fe_embed, f"fastembed:{model_name}"
            except Exception as exc:
                logger.debug("FastEmbed indisponible (%s), bascule vers sentence-transformers.", exc)
            # 2. Fallback sentence-transformers si installé
            from sentence_transformers import SentenceTransformer

            model = SentenceTransformer(model_name)
            use_e5_prefix = "e5" in model_name.lower()
            return (
                lambda q: model.encode(
                    [f"query: {q}" if use_e5_prefix else q], normalize_embeddings=True
                )[0].tolist(),
                f"sentence-transformers:{model_name}",
            )
        if provider == "gemini":
            from google import genai

            client = genai.Client(api_key=Config.GEMINI_API_KEY)
            return (
                lambda q: client.models.embed_content(
                    model="text-embedding-004", contents=q
                ).embeddings[0].values,
                "gemini:text-embedding-004",
            )
        if provider == "openai":
            from openai import OpenAI

            client = OpenAI(api_key=Config.OPENAI_API_KEY, base_url=Config.OPENAI_BASE_URL)
            return (
                lambda q: client.embeddings.create(
                    model="text-embedding-3-small", input=q
                ).data[0].embedding,
                "openai:text-embedding-3-small",
            )
        return None, "none"

    @staticmethod
    def _matches_filters(
        chunk: dict[str, Any],
        doc_type: str | None = None,
        region: str | None = None,
        ville: str | None = None,
        diplome: str | None = None,
        langue: str | None = None,
    ) -> bool:
        meta = chunk.get("metadata", {})
        if doc_type and chunk.get("doc_type") != doc_type:
            return False
        if region and not region_matches(region, str(meta.get("region", ""))):
            return False
        if ville:
            c_ville = normalize_text(str(meta.get("ville", "")))
            c_text = normalize_text(chunk.get("text", "")[:250])
            v_norm = normalize_text(ville)
            if v_norm not in c_ville and v_norm not in c_text:
                return False
        if diplome:
            d_norm = normalize_text(diplome)
            dipls = [normalize_text(d) for d in meta.get("diplomes", []) if d]
            if not any(d_norm in d or d in d_norm for d in dipls):
                return False
        return not langue or language_matches(langue, meta.get("langues", []))

    def _bm25_search(
        self,
        query: str,
        top_k: int = 20,
        doc_type: str | None = None,
        region: str | None = None,
        ville: str | None = None,
        diplome: str | None = None,
        langue: str | None = None,
    ) -> list[tuple[str, float]]:
        raw_tokens = tokenize(query)
        q_tokens = expand_query_tokens(raw_tokens)
        if not q_tokens:
            return []

        n_docs = len(self.chunks)
        k1, b = 1.5, 0.75
        scores: dict[int, float] = defaultdict(float)
        orig_set = set(raw_tokens)

        for term in q_tokens:
            postings = self.inverted_index.get(term)
            if not postings:
                continue
            df = self.doc_freqs[term]
            idf = math.log((n_docs - df + 0.5) / (df + 0.5) + 1.0)
            # Les mots d'origine pèsent 1.0, les synonymes ajoutés 0.45
            weight = 1.0 if term in orig_set else 0.45
            for doc_idx in postings:
                tf = self.doc_term_freqs[doc_idx][term]
                dl = self.doc_lengths[doc_idx]
                denom = tf + k1 * (1.0 - b + b * dl / self.avg_doc_len)
                scores[doc_idx] += weight * idf * (tf * (k1 + 1.0) / denom)

        ranked: list[tuple[str, float]] = []
        for doc_idx, sc in sorted(scores.items(), key=lambda kv: -kv[1]):
            ch = self.chunks[doc_idx]
            if not self._matches_filters(ch, doc_type, region, ville, diplome, langue):
                continue
            ranked.append((ch["chunk_id"], round(sc, 4)))
            if len(ranked) >= top_k:
                break
        return ranked

    def _dense_search(
        self,
        query: str,
        top_k: int = 30,
        doc_type: str | None = None,
        region: str | None = None,
    ) -> list[tuple[str, float]]:
        if not self.chroma_collection:
            return []
        try:
            where_clauses: list[dict[str, Any]] = []
            if doc_type:
                where_clauses.append({"doc_type": doc_type})
            if region:
                where_clauses.append({"region_norm": normalize_region(region)})
            where: dict[str, Any] | None = None
            if len(where_clauses) == 1:
                where = where_clauses[0]
            elif len(where_clauses) > 1:
                where = {"$and": where_clauses}

            kwargs: dict[str, Any] = {"n_results": min(top_k, max(1, self.vector_count))}
            if where:
                kwargs["where"] = where

            if self.embed_fn:
                emb = self.embed_fn(query)
                res = self.chroma_collection.query(query_embeddings=[emb], **kwargs)
            else:
                res = self.chroma_collection.query(query_texts=[query], **kwargs)
            ids = res.get("ids", [[]])[0]
            dists = res.get("distances", [[]])[0]
            return [(cid, round(1.0 / (1.0 + max(0.0, d)), 4)) for cid, d in zip(ids, dists, strict=False)]
        except Exception:
            return []

    def search(
        self,
        query: str,
        top_k: int = 6,
        doc_type: str | None = None,
        region: str | None = None,
        ville: str | None = None,
        diplome: str | None = None,
        langue: str | None = None,
    ) -> list[dict[str, Any]]:
        """Recherche hybride Sémantique (ChromaDB) + BM25+ fusionnée par RRF pondéré."""
        bm25_hits = self._bm25_search(
            query, top_k=max(25, top_k * 4), doc_type=doc_type,
            region=region, ville=ville, diplome=diplome, langue=langue
        )

        if self.chroma_collection:
            # Pool plus large si filtres ville/diplôme/langue actifs (filtrage post-Chroma)
            pool_size = max(45, top_k * 6) if (ville or diplome or langue) else max(25, top_k * 4)
            dense_raw = self._dense_search(query, top_k=pool_size, doc_type=doc_type, region=region)
            dense_hits = [
                (cid, sc)
                for cid, sc in dense_raw
                if cid in self.chunk_by_id
                and self._matches_filters(self.chunk_by_id[cid], doc_type, region, ville, diplome, langue)
            ]
            # Reciprocal Rank Fusion (RRF) équilibré : sémantique ChromaDB (1.15) + lexical BM25+ (1.10)
            # + léger bonus de couverture lexicale exacte pour ne jamais noyer les sigles/entités précis (ex: CPGE, IUC)
            rrf: dict[str, float] = defaultdict(float)
            for rank, (cid, _) in enumerate(dense_hits, 1):
                rrf[cid] += 1.15 / (55.0 + rank)
            for rank, (cid, _) in enumerate(bm25_hits, 1):
                rrf[cid] += 1.10 / (55.0 + rank)

            raw_q_tokens = set(tokenize(query))
            if raw_q_tokens:
                for cid in list(rrf.keys()):
                    ch = self.chunk_by_id[cid]
                    ch_blob = normalize_text(f"{ch.get('title', '')} {ch.get('text', '')}")
                    matched = sum(1 for tok in raw_q_tokens if tok in ch_blob)
                    coverage = matched / len(raw_q_tokens)
                    if coverage >= 0.5:
                        rrf[cid] += 0.012 * coverage

            ordered = sorted(rrf.items(), key=lambda kv: -kv[1])[:top_k]
        else:
            ordered = bm25_hits[:top_k]

        results = []
        for cid, score in ordered:
            ch = self.chunk_by_id[cid]
            results.append({
                "chunk_id": cid,
                "doc_type": ch["doc_type"],
                "title": ch["title"],
                "score": round(score, 4),
                "text": ch["text"],
                "metadata": ch["metadata"],
            })
        return results

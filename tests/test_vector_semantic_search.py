"""Tests de la recherche sémantique vectorielle locale (ChromaDB + FastEmbed ONNX multilingue)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from config import Config
from services.retriever_service import HybridRetriever


CHROMA_READY = (Path(Config.CHROMA_PERSIST_DIR) / "chroma.sqlite3").exists()


@unittest.skipUnless(
    CHROMA_READY,
    "Base ChromaDB non encore indexée (lancez scripts/build_vector_index.py).",
)
class TestVectorSemanticSearch(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.retriever = HybridRetriever(use_chromadb=True)

    def test_chromadb_collection_active_and_complete(self) -> None:
        self.assertIsNotNone(self.retriever.chroma_collection)
        self.assertEqual(self.retriever.vector_count, len(self.retriever.chunks))
        self.assertGreaterEqual(self.retriever.vector_count, 1743)
        self.assertTrue(
            self.retriever.embedding_backend.startswith(("fastembed:", "sentence-transformers:")),
            f"Backend inattendu : {self.retriever.embedding_backend}",
        )

    def test_semantic_colloquial_queries_understood(self) -> None:
        # 1. Langage courant sans mot-clé exact MINESUP -> Sage-femme / Santé
        hits_maternite = self.retriever.search(
            query="je veux aider les femmes enceintes à accoucher et soigner les bébés",
            top_k=6,
        )
        self.assertGreater(len(hits_maternite), 0)
        blob1 = " ".join(h["text"].lower() for h in hits_maternite)
        self.assertTrue(
            any(k in blob1 for k in ("sage-femme", "sage femme", "midwifery", "infirmi", "médico", "medico", "santé", "sante")),
            f"Aucun résultat santé/sage-femme trouvé : {blob1[:300]}",
        )

        # 2. Langage courant -> Génie Civil / BTP
        hits_btp = self.retriever.search(
            query="construire des ponts, des routes et des grands immeubles",
            top_k=6,
        )
        self.assertGreater(len(hits_btp), 0)
        blob2 = " ".join(h["text"].lower() for h in hits_btp)
        self.assertTrue(
            any(k in blob2 for k in ("génie civil", "genie civil", "bâtiment", "batiment", "travaux publics", "topograph")),
            f"Aucun résultat génie civil/BTP trouvé : {blob2[:300]}",
        )

        # 3. Requête en anglais -> Génie Logiciel / Software Engineering
        hits_en = self.retriever.search(
            query="I want to develop mobile applications and computer programs",
            top_k=6,
        )
        self.assertGreater(len(hits_en), 0)
        blob3 = " ".join(h["text"].lower() for h in hits_en)
        self.assertTrue(
            any(k in blob3 for k in ("software", "génie logiciel", "genie logiciel", "informatique", "computer")),
            f"Aucun résultat informatique/software trouvé : {blob3[:300]}",
        )

    def test_native_chromadb_small_region_and_doc_type_filters(self) -> None:
        # Adamaoua n'a que 4 IPES -> teste que le filtrage natif ChromaDB ne les rate pas
        hits_ada = self.retriever.search(
            query="gestion informatique comptabilité santé",
            region="Adamaoua",
            top_k=5,
        )
        self.assertGreater(len(hits_ada), 0)
        for h in hits_ada:
            self.assertEqual(h["metadata"].get("region"), "Adamaoua")

        # Filtre strict doc_type="legal_text"
        hits_law = self.retriever.search(
            query="âge limite pour entrer en classe préparatoire aux grandes écoles",
            doc_type="legal_text",
            top_k=5,
        )
        self.assertGreater(len(hits_law), 0)
        for h in hits_law:
            self.assertEqual(h["doc_type"], "legal_text")
        self.assertIn("21", " ".join(h["text"] for h in hits_law))

    def test_no_duplicate_chunk_ids_in_rrf_results(self) -> None:
        hits = self.retriever.search(query="réseaux télécommunications Douala", top_k=8)
        ids = [h["chunk_id"] for h in hits]
        self.assertEqual(len(ids), len(set(ids)))


if __name__ == "__main__":
    unittest.main(verbosity=2)

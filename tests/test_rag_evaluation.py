"""Tests d'évaluation automatisée du RAG sur le jeu de référence (Golden Dataset)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts.evaluate_rag import evaluate_retriever
from services.retriever_service import HybridRetriever


class TestRAGGoldenEvaluation(unittest.TestCase):
    def test_bm25_golden_dataset_quality(self) -> None:
        retriever = HybridRetriever(use_chromadb=False)
        report = evaluate_retriever(retriever, top_k=6)
        self.assertEqual(report["filter_violations"], 0, f"Fuites de filtre : {report['details']}")
        self.assertGreaterEqual(
            report["hit_rate"],
            0.90,
            f"Score BM25 trop bas ({report['hit_rate']}): {[d for d in report['details'] if not d['passed']]}",
        )

    def test_hybrid_chromadb_golden_dataset_quality(self) -> None:
        retriever = HybridRetriever(use_chromadb=True)
        if not retriever.chroma_collection:
            self.skipTest("ChromaDB non actif dans cet environnement.")
        report = evaluate_retriever(retriever, top_k=6)
        self.assertEqual(report["filter_violations"], 0, f"Fuites de filtre : {report['details']}")
        self.assertGreaterEqual(
            report["hit_rate"],
            0.95,
            f"Score Hybride trop bas ({report['hit_rate']}): {[d for d in report['details'] if not d['passed']]}",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)

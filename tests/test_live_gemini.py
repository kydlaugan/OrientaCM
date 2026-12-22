"""Tests d'intégration temps réel avec l'API Gemini sur Django (RUN_LIVE_LLM_TESTS=1)."""

from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "scoguide_project.settings")
import django

django.setup()

from django.test import Client

from config import Config
from scoguide.runtime import runtime


@unittest.skipUnless(
    os.getenv("RUN_LIVE_LLM_TESTS") == "1",
    "Tests live LLM désactivés par défaut (lancez avec RUN_LIVE_LLM_TESTS=1).",
)
class TestLiveGeminiIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        runtime.reset()
        cls.client = Client()

    def test_live_provider_is_gemini(self) -> None:
        res = self.client.get("/api/health")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["framework"], "django")
        self.assertEqual(data["llm_provider"], "gemini")
        self.assertEqual(data["llm_model"], Config.GEMINI_MODEL)

    def test_live_french_orientation_uses_tools_and_returns_sources(self) -> None:
        res = self.client.post(
            "/api/chat",
            data=json.dumps({
                "message": "Je viens d'avoir le Bac D et je veux faire Sciences Infirmières (BTS) à Yaoundé. Quelles IPES sont autorisées ?",
                "filters": {"ville": "Yaoundé", "diplome": "BTS"},
            }),
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 200, res.content.decode())
        data = res.json()
        self.assertIn(data["provider"], ("gemini", "offline-fallback"))
        self.assertGreater(len(data["tools_used"]), 0)
        self.assertGreater(len(data["sources"]), 0)
        self.assertIn("Yaoundé", data["reply"])

    def test_live_legal_cpge_question_grounded(self) -> None:
        res = self.client.post(
            "/api/chat",
            data=json.dumps({
                "message": "Quelles sont les conditions d'âge et de diplôme pour entrer en CPGE au Cameroun selon l'arrêté du MINESUP ?",
            }),
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 200, res.content.decode())
        data = res.json()
        self.assertGreater(len(data["tools_used"]), 0)
        self.assertIn("21", data["reply"])


if __name__ == "__main__":
    unittest.main()

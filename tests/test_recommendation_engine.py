"""Tests unitaires et d'intégration du moteur Neuro-Symbolique XAI ScoGuide & API Django /api/orientation/*."""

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

from scoguide.models import Conversation, ScoGuideUser, StudentOrientationProfile
from scoguide.rate_limit import clear_rate_limits
from scoguide.runtime import configure_runtime
from services.agent_service import OrientationAgent
from services.ipes_service import IPESKnowledgeTools
from services.recommendation_engine import AcademicRecommendationEngine
from services.retriever_service import HybridRetriever


class TestNeuroSymbolicRecommendationEngine(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.retriever = HybridRetriever(use_chromadb=False)
        cls.tools = IPESKnowledgeTools(retriever=cls.retriever)
        cls.engine = AcademicRecommendationEngine(tools=cls.tools)

    def test_hidden_practical_strength_detected_from_technical_bulletin(self) -> None:
        analysis = self.engine.analyze({
            "level": "lycee_seconde_premiere",
            "system": "francophone",
            "series": "Seconde F4 Génie Civil",
            "ville": "Douala",
            "mobility": "ville",
            "budget_max_fcfa": 450000,
            "preferred_track": "court_pro",
            "interests_text": "J'aime les chantiers, travaux pratiques, topographie et construction",
            "subjects": [
                {"matiere": "Mathématiques", "note": 4.5, "coef": 4, "groupe": "Groupe A : Ens. Général"},
                {"matiere": "Sciences Physiques", "note": 6.5, "coef": 4, "groupe": "Groupe A : Ens. Général"},
                {"matiere": "Informatique", "note": 13.0, "coef": 2, "groupe": "Groupe A : Ens. Général"},
                {"matiere": "Métier et Formation", "note": 17.5, "coef": 2, "groupe": "Groupe B : Ens. Professionnel"},
                {"matiere": "Travaux Pratiques", "note": 14.5, "coef": 4, "groupe": "Groupe B : Ens. Professionnel"},
                {"matiere": "Sols et Matériaux", "note": 10.5, "coef": 5, "groupe": "Groupe B : Ens. Professionnel"},
                {"matiere": "Topographie", "note": 10.0, "coef": 3, "groupe": "Groupe B : Ens. Professionnel"},
            ],
        })

        acad = analysis["academic_analysis"]
        self.assertGreater(len(acad["group_stats"]), 1)
        self.assertEqual(acad["group_stats"][0]["groupe"], "Groupe B : Ens. Professionnel")
        self.assertGreater(acad["group_stats"][0]["ecart_vs_generale"], 1.0)
        self.assertTrue(any(i["type"] in ("strength", "hidden_talent") for i in acad["hidden_insights"]))
        self.assertEqual(analysis["recommended_cursus"][0]["id"], "genie_civil_btp")
        self.assertGreater(len(analysis["recommended_institutions"]), 0)
        dims = analysis["recommended_cursus"][0]["dimensions"]
        for key in ("academique", "trajectoire", "interets_nlp", "budget", "proximite", "employabilite"):
            self.assertIn(key, dims)
        self.assertGreaterEqual(len(analysis["recommended_cursus"][0]["justifications"]), 3)

    def test_budget_and_proximity_prioritize_public_and_local_schools(self) -> None:
        analysis = self.engine.analyze({
            "level": "terminale_bac",
            "system": "francophone",
            "series": "Bac C",
            "moyenne_anterieure": 12.0,
            "ville": "Yaoundé",
            "mobility": "ville",
            "budget_max_fcfa": 100000,
            "preferred_track": "universite_etat",
            "interests_text": "programmation, génie logiciel, informatique et réseaux",
            "subjects": [
                {"matiere": "Mathématiques", "note": 15.0, "coef": 6, "groupe": "1er Groupe (Sciences)"},
                {"matiere": "Informatique", "note": 16.5, "coef": 2, "groupe": "1er Groupe (Sciences)"},
                {"matiere": "Physique", "note": 14.0, "coef": 5, "groupe": "1er Groupe (Sciences)"},
                {"matiere": "Anglais", "note": 11.5, "coef": 3, "groupe": "2e Groupe (Lettres)"},
            ],
        })
        self.assertEqual(analysis["recommended_cursus"][0]["id"], "informatique_ia")
        self.assertGreater(analysis["academic_analysis"]["progression"], 1.0)
        top_inst = analysis["recommended_institutions"][0]
        self.assertEqual(top_inst["category"], "public")
        self.assertIn("Yaoundé", top_inst["ville"])
        self.assertTrue(top_inst["budget_compatible"])

    def test_text_bulletin_parser_extracts_csv_and_freeform_lines(self) -> None:
        csv_text = "Mathématiques;15.5;6;1er Groupe\nInformatique;16;2;1er Groupe\nAnglais;11.5;3;2e Groupe\n"
        parsed = self.engine.parse_bulletin(filename="bulletin.csv", text_content=csv_text)
        self.assertTrue(parsed["ok"])
        self.assertEqual(len(parsed["subjects"]), 3)
        self.assertEqual(parsed["subjects"][0]["matiere"], "Mathématiques")
        self.assertEqual(parsed["subjects"][0]["note"], 15.5)


class TestOrientationAPIEndpoints(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.retriever = HybridRetriever(use_chromadb=False)
        cls.tools = IPESKnowledgeTools(retriever=cls.retriever)
        cls.agent = OrientationAgent(tools=cls.tools, provider="offline")
        cls.engine = AcademicRecommendationEngine(tools=cls.tools)
        configure_runtime(tools=cls.tools, agent=cls.agent, recommendation_engine=cls.engine)

    def setUp(self) -> None:
        clear_rate_limits()
        StudentOrientationProfile.objects.all().delete()
        Conversation.objects.all().delete()
        ScoGuideUser.objects.all().delete()
        self.client = Client()

    def _post_json(self, url: str, data: dict):
        return self.client.post(url, data=json.dumps(data), content_type="application/json")

    def test_guest_cannot_get_personalized_recommendations_but_can_access_public_info(self) -> None:
        r_presets = self.client.get("/api/orientation/presets")
        self.assertEqual(r_presets.status_code, 200)
        self.assertGreaterEqual(len(r_presets.json()["presets"]), 8)

        r_conc = self.client.get("/api/orientation/concours?niveau=bac")
        self.assertEqual(r_conc.status_code, 200)
        self.assertGreater(r_conc.json()["total"], 5)

        r_univ = self.client.get("/api/orientation/universities?category=public")
        self.assertEqual(r_univ.status_code, 200)
        self.assertEqual(r_univ.json()["public_count"], 11)

        r_chat = self._post_json("/api/chat", {"message": "salut"})
        self.assertEqual(r_chat.status_code, 200)

        r_anal_guest = self._post_json("/api/orientation/analyze", {"series": "Bac D"})
        self.assertEqual(r_anal_guest.status_code, 401)
        self.assertTrue(r_anal_guest.json().get("auth_required"))

        r_parse_guest = self._post_json("/api/orientation/parse-bulletin", {"text": "Maths;14;4"})
        self.assertEqual(r_parse_guest.status_code, 401)

    def test_authenticated_onboarding_analyze_profile_and_parse_bulletin_flow(self) -> None:
        reg = self._post_json(
            "/api/auth/register",
            {
                "full_name": "Amina Ndongo",
                "email": "amina.scoguide@test.cm",
                "password": "password123",
                "bac_series": "Terminale D",
            },
        )
        self.assertEqual(reg.status_code, 201)

        r_parse = self._post_json(
            "/api/orientation/parse-bulletin",
            {"filename": "notes.txt", "text": "Physique : 14/20 coef 4\nChimie : 15.5/20 coef 3\n"},
        )
        self.assertEqual(r_parse.status_code, 200)
        self.assertTrue(r_parse.json()["ok"])
        self.assertEqual(len(r_parse.json()["subjects"]), 2)

        r_anal = self._post_json(
            "/api/orientation/analyze",
            {
                "level": "terminale_bac",
                "system": "francophone",
                "series": "Bac D",
                "ville": "Yaoundé",
                "mobility": "region",
                "budget_max_fcfa": 500000,
                "preferred_track": "mixte",
                "interests_text": "médecine, biologie, santé publique, soins infirmiers",
                "subjects": [
                    {"matiere": "SVT", "note": 16.0, "coef": 4, "groupe": "Sciences"},
                    {"matiere": "Chimie", "note": 15.0, "coef": 3, "groupe": "Sciences"},
                    {"matiere": "Physique", "note": 13.5, "coef": 3, "groupe": "Sciences"},
                    {"matiere": "Mathématiques", "note": 12.0, "coef": 4, "groupe": "Sciences"},
                ],
            },
        )
        self.assertEqual(r_anal.status_code, 200)
        data = r_anal.json()
        self.assertTrue(data["saved"])
        self.assertIn("kpis", data["analysis"])
        self.assertGreater(len(data["analysis"]["recommended_cursus"]), 0)

        r_prof = self.client.get("/api/orientation/profile")
        self.assertEqual(r_prof.status_code, 200)
        self.assertTrue(r_prof.json()["saved"])
        self.assertEqual(r_prof.json()["profile"]["series"], "Bac D")


if __name__ == "__main__":
    unittest.main()

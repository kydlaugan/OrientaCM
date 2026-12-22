"""Tests d'intégration HTTP complets de l'API Django ScoGuide (Web, Auth, Conversations, Admin, Chat JSON/SSE, IPES)."""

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

from services.ipes_service import IPESKnowledgeTools
from scoguide.models import ChatMessage, Conversation, ScoGuideUser, StudentOrientationProfile
from scoguide.runtime import configure_runtime
from services.agent_service import OrientationAgent
from services.recommendation_engine import AcademicRecommendationEngine
from services.retriever_service import HybridRetriever


class TestDjangoAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.retriever = HybridRetriever(use_chromadb=False)
        cls.tools = IPESKnowledgeTools(retriever=cls.retriever)
        cls.agent = OrientationAgent(tools=cls.tools, provider="offline")
        cls.engine = AcademicRecommendationEngine(tools=cls.tools)
        configure_runtime(tools=cls.tools, agent=cls.agent, recommendation_engine=cls.engine)

    def setUp(self) -> None:
        StudentOrientationProfile.objects.all().delete()
        ChatMessage.objects.all().delete()
        Conversation.objects.all().delete()
        ScoGuideUser.objects.all().delete()
        self.client = Client()

    def _post(self, url: str, data: dict, **headers):
        return self.client.post(url, data=json.dumps(data), content_type="application/json", **headers)

    def _patch(self, url: str, data: dict, **headers):
        return self.client.patch(url, data=json.dumps(data), content_type="application/json", **headers)

    def test_index_html_and_django_admin_served(self) -> None:
        res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        body = res.content.decode("utf-8")
        self.assertIn("ScoGuide", body)
        self.assertIn("/static/app.js", body)
        self.assertIn("/static/dashboard.js", body)

        res_admin = self.client.get("/admin/login/")
        self.assertEqual(res_admin.status_code, 200)

    def test_swagger_and_openapi_endpoints(self) -> None:
        res_spec = self.client.get("/api/openapi.json")
        self.assertEqual(res_spec.status_code, 200)
        spec = res_spec.json()
        self.assertEqual(spec["openapi"], "3.0.3")
        for path in (
            "/api/health",
            "/api/metadata",
            "/api/auth/register",
            "/api/auth/login",
            "/api/auth/me",
            "/api/conversations",
            "/api/conversations/{conv_id}",
            "/api/users",
            "/api/users/{user_id}",
            "/api/chat",
            "/api/chat/stream",
            "/api/chat/reset",
            "/api/search",
            "/api/ipes/{ipes_id}",
        ):
            self.assertIn(path, spec["paths"])

        res_docs = self.client.get("/api/docs")
        self.assertEqual(res_docs.status_code, 200)
        docs_html = res_docs.content.decode("utf-8")
        self.assertIn("SwaggerUIBundle", docs_html)
        self.assertIn("/api/openapi.json", docs_html)

        res_redir = self.client.get("/swagger")
        self.assertEqual(res_redir.status_code, 302)
        self.assertIn("/api/docs", res_redir["Location"])

    def test_health_and_metadata_utf8(self) -> None:
        res = self.client.get("/api/health")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["framework"], "django")
        self.assertEqual(data["total_ipes"], 413)
        self.assertGreaterEqual(data["total_chunks"], 1743)
        self.assertEqual(data["llm_provider"], "offline")

        res_meta = self.client.get("/api/metadata")
        self.assertEqual(res_meta.status_code, 200)
        raw = res_meta.content.decode("utf-8")
        self.assertIn("Yaoundé", raw)
        self.assertNotIn("\\u00e9", raw)
        meta = res_meta.json()
        self.assertEqual(len(meta["regions"]), 10)
        self.assertIn("BTS", meta["diplomes"])
        self.assertEqual(meta["langues"], ["français", "anglais", "bilingue"])

    def test_search_and_ipes_detail(self) -> None:
        res = self.client.get("/api/search?q=genie+logiciel&ville=Douala&diplome=BTS&limit=5")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertGreater(data["ipes"]["total_trouve"], 10)
        self.assertLessEqual(len(data["ipes"]["resultats"]), 5)
        self.assertGreater(data["passages_rag"]["nb_resultats"], 0)

        res_sigle = self.client.get("/api/ipes/IUC")
        self.assertEqual(res_sigle.status_code, 200)
        iuc = res_sigle.json()
        self.assertEqual(iuc["ville"], "Douala")

        res_404 = self.client.get("/api/ipes/INEXISTANT_XYZ")
        self.assertEqual(res_404.status_code, 404)

    def test_auth_lifecycle_bearer_and_first_user_admin(self) -> None:
        reg_admin = self._post(
            "/api/auth/register",
            {
                "full_name": "Admin ScoGuide",
                "email": "admin@scoguide.cm",
                "password": "password123",
                "bac_series": "Bac C",
            },
        )
        self.assertEqual(reg_admin.status_code, 201)
        admin_data = reg_admin.json()
        self.assertEqual(admin_data["user"]["role"], "admin")
        admin_token = admin_data["token"]

        # Doublon email -> 409
        dup = self._post(
            "/api/auth/register",
            {"full_name": "Autre", "email": "ADMIN@scoguide.cm", "password": "password123"},
        )
        self.assertEqual(dup.status_code, 409)

        # Déconnexion + reconnexion via Bearer token
        self.assertEqual(self._post("/api/auth/logout", {}).status_code, 200)
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)

        me_bearer = self.client.get("/api/auth/me", HTTP_AUTHORIZATION=f"Bearer {admin_token}")
        self.assertEqual(me_bearer.status_code, 200)
        self.assertEqual(me_bearer.json()["user"]["email"], "admin@scoguide.cm")

        # Connexion session + PATCH profil
        login = self._post("/api/auth/login", {"email": "admin@scoguide.cm", "password": "password123"})
        self.assertEqual(login.status_code, 200)

        upd = self._patch(
            "/api/auth/me",
            {
                "full_name": "Admin Mis à Jour",
                "bac_series": "Bac D",
                "current_password": "password123",
                "new_password": "newpassword456",
            },
        )
        self.assertEqual(upd.status_code, 200)
        self.assertEqual(upd.json()["user"]["full_name"], "Admin Mis à Jour")
        self.assertEqual(upd.json()["user"]["bac_series"], "Bac D")

    def test_admin_user_crud_and_protections(self) -> None:
        reg_admin = self._post(
            "/api/auth/register",
            {"full_name": "Root Admin", "email": "root@scoguide.cm", "password": "password123"},
        )
        admin_id = reg_admin.json()["user"]["id"]

        # Impossible de supprimer/désactiver le dernier admin
        self.assertEqual(self.client.delete(f"/api/users/{admin_id}").status_code, 400)
        self.assertEqual(self._patch(f"/api/users/{admin_id}", {"is_active": False}).status_code, 400)

        # Création d'un utilisateur normal
        created = self._post(
            "/api/users",
            {
                "full_name": "Paul Mbarga",
                "email": "paul@scoguide.cm",
                "password": "password123",
                "role": "user",
                "bac_series": "Bac TI",
            },
        )
        self.assertEqual(created.status_code, 201)
        uid = created.json()["user"]["id"]

        listed = self.client.get("/api/users?q=Paul")
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(listed.json()["total"], 1)

        # Désactivation + rejet 403 au login
        self.assertEqual(self._patch(f"/api/users/{uid}", {"is_active": False}).status_code, 200)
        c2 = Client()
        blocked = c2.post(
            "/api/auth/login",
            data=json.dumps({"email": "paul@scoguide.cm", "password": "password123"}),
            content_type="application/json",
        )
        self.assertEqual(blocked.status_code, 403)

        # Suppression réussie
        self.assertEqual(self.client.delete(f"/api/users/{uid}").status_code, 200)

    def test_conversations_crud_chat_json_and_sse_streaming(self) -> None:
        self._post(
            "/api/auth/register",
            {"full_name": "Claire Fotso", "email": "claire@scoguide.cm", "password": "password123"},
        )

        # Chat JSON persiste automatiquement une conversation
        chat_res = self._post("/api/chat", {"message": "Je veux faire génie logiciel à Douala"})
        self.assertEqual(chat_res.status_code, 200)
        chat_data = chat_res.json()
        self.assertIn("conversation_id", chat_data)
        self.assertTrue(chat_data["reply"])
        conv_id = chat_data["conversation_id"]

        # Liste & récupération avec messages
        convs = self.client.get("/api/conversations")
        self.assertEqual(convs.status_code, 200)
        self.assertEqual(convs.json()["total"], 1)

        detail = self.client.get(f"/api/conversations/{conv_id}")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(len(detail.json()["conversation"]["messages"]), 2)

        # Renommage
        ren = self._patch(f"/api/conversations/{conv_id}", {"title": "Mon projet Douala"})
        self.assertEqual(ren.status_code, 200)
        self.assertEqual(ren.json()["conversation"]["title"], "Mon projet Douala")

        # Streaming SSE
        stream_res = self._post(
            "/api/chat/stream",
            {"message": "Quelles sont les universités d'État ?", "conversation_id": conv_id},
        )
        self.assertEqual(stream_res.status_code, 200)
        self.assertIn("text/event-stream", stream_res["Content-Type"])
        sse_body = b"".join(stream_res.streaming_content).decode("utf-8")
        self.assertIn("event: done", sse_body)

        # Vérifie que les 2 messages supplémentaires du stream ont été sauvegardés (4 au total)
        detail2 = self.client.get(f"/api/conversations/{conv_id}")
        self.assertEqual(len(detail2.json()["conversation"]["messages"]), 4)

        # Suppression + 404
        self.assertEqual(self.client.delete(f"/api/conversations/{conv_id}").status_code, 200)
        self.assertEqual(self.client.get(f"/api/conversations/{conv_id}").status_code, 404)

    def test_api_405_and_validation_errors(self) -> None:
        self.assertEqual(self.client.get("/api/chat").status_code, 405)
        self.assertEqual(self._post("/api/chat", {"message": ""}).status_code, 400)
        self.assertEqual(self.client.get("/api/route-inexistante").status_code, 404)


if __name__ == "__main__":
    unittest.main()

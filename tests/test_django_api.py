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

from scoguide.models import ChatMessage, Conversation, ScoGuideUser, StudentOrientationProfile
from scoguide.rate_limit import clear_rate_limits
from scoguide.runtime import configure_runtime
from services.agent_service import OrientationAgent
from services.ipes_service import IPESKnowledgeTools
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
        clear_rate_limits()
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
        routes = [
            ("/", "landing"),
            ("/dashboard/", "dashboard"),
            ("/onboarding/", "onboarding"),
            ("/chat/", "chat"),
            ("/universites/", "universites-etat"),
            ("/universites-etat/", "universites-etat"),
            ("/universites-privees/", "universites-privees"),
            ("/ipes/", "ipes"),
            ("/concours/", "concours"),
            ("/profil/", "profile"),
            ("/administration/", "admin"),
            ("/administration/rag/", "admin-rag"),
        ]
        for path, expected_route in routes:
            res = self.client.get(path)
            self.assertEqual(res.status_code, 200, f"Route {path} failed")
            body = res.content.decode("utf-8")
            self.assertIn("ScoGuide", body)
            self.assertIn(f'data-initial-route="{expected_route}"', body)
            self.assertIn("/static/app.js", body)
            self.assertIn("/static/dashboard.js", body)
            # Vérifie l'équilibre strict des balises structurelles HTML
            for tag in ("section", "header", "footer", "main", "aside", "div"):
                self.assertEqual(
                    body.count(f"<{tag} ") + body.count(f"<{tag}>"),
                    body.count(f"</{tag}>"),
                    f"Balise <{tag}> déséquilibrée sur {path}",
                )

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

        # Filtres séparés : Universités d'État, Universités privées & IPES paginés
        res_pub = self.client.get("/api/orientation/universities?category=public&systeme=anglophone")
        self.assertEqual(res_pub.status_code, 200)
        self.assertGreaterEqual(res_pub.json()["public_count"], 2)

        res_priv = self.client.get("/api/orientation/universities?category=private&private_type=universite")
        self.assertEqual(res_priv.status_code, 200)
        self.assertGreaterEqual(res_priv.json()["private_count"], 5)

        res_ipes = self.client.get("/api/orientation/universities?category=ipes&page=1&per_page=6")
        self.assertEqual(res_ipes.status_code, 200)
        self.assertEqual(len(res_ipes.json()["ipes_sample"]), 6)
        self.assertGreater(res_ipes.json()["ipes_total_pages"], 10)

    def test_auth_lifecycle_bearer_and_public_register_always_simple_user(self) -> None:
        # Toute inscription publique depuis le web crée un compte simple utilisateur,
        # même pour le premier compte et même si le payload tente d'envoyer role="admin".
        reg_user = self._post(
            "/api/auth/register",
            {
                "full_name": "Yvan Etudiant",
                "email": "yvan@scoguide.cm",
                "password": "password123",
                "bac_series": "Bac C",
                "role": "admin",
            },
        )
        self.assertEqual(reg_user.status_code, 201)
        user_data = reg_user.json()
        self.assertEqual(user_data["user"]["role"], "user")
        db_user = ScoGuideUser.objects.get(email="yvan@scoguide.cm")
        self.assertFalse(db_user.is_staff)
        self.assertFalse(db_user.is_superuser)
        # Un simple utilisateur n'a pas accès à la gestion globale (/api/users, /api/admin/overview et /api/admin/rag/*)
        self.assertEqual(self.client.get("/api/users").status_code, 403)
        self.assertEqual(self.client.get("/api/admin/overview").status_code, 403)
        self.assertEqual(self.client.get("/api/admin/rag/status").status_code, 403)
        self.assertEqual(
            self._post("/api/admin/rag/upsert", {"category": "ipes", "nom": "Test"}).status_code,
            403,
        )
        user_token = user_data["token"]

        # Doublon email -> 409
        dup = self._post(
            "/api/auth/register",
            {"full_name": "Autre", "email": "YVAN@scoguide.cm", "password": "password123"},
        )
        self.assertEqual(dup.status_code, 409)

        # Déconnexion -> l'ancien token Bearer doit être immédiatement révoqué (401) !
        self.assertEqual(self._post("/api/auth/logout", {}).status_code, 200)
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)
        self.assertEqual(
            self.client.get("/api/auth/me", HTTP_AUTHORIZATION=f"Bearer {user_token}").status_code,
            401,
        )

        # Reconnexion -> nouveau token valide
        login = self._post("/api/auth/login", {"email": "yvan@scoguide.cm", "password": "password123"})
        self.assertEqual(login.status_code, 200)
        fresh_token = login.json()["token"]
        me_bearer = self.client.get("/api/auth/me", HTTP_AUTHORIZATION=f"Bearer {fresh_token}")
        self.assertEqual(me_bearer.status_code, 200)
        self.assertEqual(me_bearer.json()["user"]["email"], "yvan@scoguide.cm")

        # Changement de mot de passe -> révoque fresh_token et renvoie un nouveau token
        upd = self._patch(
            "/api/auth/me",
            {
                "full_name": "Yvan Mis à Jour",
                "bac_series": "Bac D",
                "current_password": "password123",
                "new_password": "newpassword456",
            },
        )
        self.assertEqual(upd.status_code, 200)
        self.assertEqual(upd.json()["user"]["full_name"], "Yvan Mis à Jour")
        self.assertEqual(upd.json()["user"]["bac_series"], "Bac D")
        self.assertIn("token", upd.json())
        self.assertEqual(
            self.client.get("/api/auth/me", HTTP_AUTHORIZATION=f"Bearer {fresh_token}").status_code,
            401,
        )

    def test_admin_user_crud_and_protections(self) -> None:
        # Un compte admin est créé via Django Admin / createsuperuser
        root_admin = ScoGuideUser.objects.create_superuser(
            email="root@scoguide.cm",
            full_name="Root Admin",
            password="password123",
        )
        admin_id = str(root_admin.id)
        login_admin = self._post("/api/auth/login", {"email": "root@scoguide.cm", "password": "password123"})
        self.assertEqual(login_admin.status_code, 200)
        self.assertEqual(login_admin.json()["user"]["role"], "admin")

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

        # Dashboard Admin Overview : KPIs globaux + état détaillé de chaque utilisateur + pagination serveur
        overview = self.client.get("/api/admin/overview")
        self.assertEqual(overview.status_code, 200)
        ov_data = overview.json()
        self.assertEqual(ov_data["stats"]["total_users"], 2)
        self.assertEqual(ov_data["stats"]["admin_count"], 1)
        self.assertEqual(ov_data["stats"]["simple_user_count"], 1)
        self.assertEqual(ov_data["total"], 2)
        self.assertEqual(ov_data["page"], 1)
        self.assertEqual(ov_data["total_pages"], 1)
        self.assertIn("bilan_completed", ov_data["users"][0])

        # Vérification pagination serveur (page=1 & page=2 avec per_page=1)
        ov_p1 = self.client.get("/api/admin/overview?page=1&per_page=1").json()
        ov_p2 = self.client.get("/api/admin/overview?page=2&per_page=1").json()
        self.assertEqual(ov_p1["page"], 1)
        self.assertEqual(ov_p1["per_page"], 1)
        self.assertEqual(ov_p1["total"], 2)
        self.assertEqual(ov_p1["total_pages"], 2)
        self.assertEqual(len(ov_p1["users"]), 1)
        self.assertEqual(ov_p2["page"], 2)
        self.assertEqual(len(ov_p2["users"]), 1)
        self.assertNotEqual(ov_p1["users"][0]["id"], ov_p2["users"][0]["id"])

        # Statut de la base RAG accessible aux administrateurs
        rag_st = self.client.get("/api/admin/rag/status")
        self.assertEqual(rag_st.status_code, 200)
        rag_data = rag_st.json()
        self.assertGreater(rag_data["stats"]["total_chunks"], 1000)
        self.assertEqual(rag_data["stats"]["public_universities_count"], 11)
        self.assertGreaterEqual(rag_data["stats"]["ipes_count"], 413)

        # Détail enrichi d'un utilisateur (profil + bilan + conversations)
        user_det = self.client.get(f"/api/users/{uid}")
        self.assertEqual(user_det.status_code, 200)
        self.assertIn("orientation_profile", user_det.json())
        self.assertEqual(user_det.json()["user"]["bilan_completed"], False)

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

    def test_security_hardening_headers_csrf_sync_rbac_magic_bytes_and_ratelimit(self) -> None:
        # 1. En-têtes de sécurité HTTP (CSP, Referrer-Policy, X-Frame-Options, nosniff)
        res_home = self.client.get("/")
        self.assertEqual(res_home.status_code, 200)
        self.assertIn("Content-Security-Policy", res_home)
        self.assertEqual(res_home["X-Frame-Options"], "DENY")
        self.assertEqual(res_home["X-Content-Type-Options"], "nosniff")
        self.assertIn("Permissions-Policy", res_home)

        # 2. Protection CSRF active sur les requêtes session sans X-CSRFToken
        csrf_client = Client(enforce_csrf_checks=True)
        r_no_csrf = csrf_client.post(
            "/api/auth/login",
            data=json.dumps({"email": "x@y.cm", "password": "password123"}),
            content_type="application/json",
        )
        self.assertEqual(r_no_csrf.status_code, 403)

        # 3. POST /api/orientation/concours/sync interdit aux anonymes (401) et users non-admin (403)
        self.assertEqual(self._post("/api/orientation/concours/sync", {}).status_code, 401)

        # Crée 1 admin puis 1 user standard
        self._post(
            "/api/auth/register",
            {"full_name": "Admin Sec", "email": "admin.sec@scoguide.cm", "password": "password123"},
        )
        c_user = Client()
        c_user.post(
            "/api/auth/register",
            data=json.dumps({"full_name": "User Sec", "email": "user.sec@scoguide.cm", "password": "password123"}),
            content_type="application/json",
        )
        r_sync_user = c_user.post("/api/orientation/concours/sync", data="{}", content_type="application/json")
        self.assertEqual(r_sync_user.status_code, 403)

        # 4. Validation des magic bytes sur /api/orientation/parse-bulletin (rejette faux PNG base64)
        import base64

        fake_img_b64 = base64.b64encode(b"NOT_A_REAL_PNG_FILE_PAYLOAD").decode("ascii")
        r_fake_img = c_user.post(
            "/api/orientation/parse-bulletin",
            data=json.dumps({"filename": "fake.png", "image_base64": fake_img_b64}),
            content_type="application/json",
        )
        self.assertEqual(r_fake_img.status_code, 400)

        # 5. Rate limiting sur /api/auth/login (>10 tentatives/min -> 429)
        clear_rate_limits()
        c_bf = Client()
        statuses = []
        for _ in range(11):
            r = c_bf.post(
                "/api/auth/login",
                data=json.dumps({"email": "nope@scoguide.cm", "password": "wrongpassword"}),
                content_type="application/json",
            )
            statuses.append(r.status_code)
        self.assertIn(429, statuses)


if __name__ == "__main__":
    unittest.main()

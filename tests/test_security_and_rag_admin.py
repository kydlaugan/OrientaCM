"""Tests complets de sécurité applicative (OWASP, RBAC, IDOR, CSRF, XSS/URLs, Rate-limit) et Admin RAG."""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "scoguide_project.settings")
import django

django.setup()

from django.test import Client

import services.rag_update_service as rus
from config import Config
from scoguide.models import ChatMessage, Conversation, ScoGuideUser, StudentOrientationProfile
from scoguide.rate_limit import clear_rate_limits
from scoguide.runtime import configure_runtime
from services.agent_service import OrientationAgent
from services.ipes_service import IPESKnowledgeTools
from services.recommendation_engine import AcademicRecommendationEngine
from services.retriever_service import HybridRetriever


class TestSecurityAndAdminRag(unittest.TestCase):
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

    @staticmethod
    def _post_json(client: Client, url: str, data: dict, **headers):
        return client.post(url, data=json.dumps(data), content_type="application/json", **headers)

    def _create_admin_client(self, email: str = "sec.admin@scoguide.cm") -> tuple[Client, ScoGuideUser]:
        admin = ScoGuideUser.objects.create_superuser(
            email=email,
            full_name="Sec Admin",
            password="password123",
        )
        c = Client()
        r = self._post_json(c, "/api/auth/login", {"email": email, "password": "password123"})
        self.assertEqual(r.status_code, 200)
        return c, admin

    def _create_user_client(self, email: str = "sec.user@scoguide.cm") -> tuple[Client, str]:
        c = Client()
        r = self._post_json(
            c,
            "/api/auth/register",
            {"full_name": "Sec User", "email": email, "password": "password123"},
        )
        self.assertEqual(r.status_code, 201)
        return c, r.json()["token"]

    def test_security_headers_csp_coop_and_frame_options(self) -> None:
        c = Client()
        for path in ("/", "/administration/", "/administration/rag/", "/universites-etat/", "/ipes/"):
            res = c.get(path)
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res["X-Frame-Options"], "DENY")
            self.assertEqual(res["X-Content-Type-Options"], "nosniff")
            self.assertEqual(res["Cross-Origin-Opener-Policy"], "same-origin")
            csp = res["Content-Security-Policy"]
            self.assertIn("object-src 'none'", csp)
            self.assertIn("form-action 'self'", csp)
            self.assertIn("frame-ancestors 'none'", csp)

    def test_idor_protection_on_conversations_and_chat_reset(self) -> None:
        c_alice, _ = self._create_user_client("alice@scoguide.cm")
        c_bob, _ = self._create_user_client("bob@scoguide.cm")
        c_anon = Client()

        # Alice crée une conversation persistée
        r_chat = self._post_json(c_alice, "/api/chat", {"message": "Quels IPES font BTS Génie Logiciel à Douala ?"})
        self.assertEqual(r_chat.status_code, 200)
        conv_id = r_chat.json()["conversation_id"]

        # Bob ne peut ni lire, ni modifier, ni supprimer, ni réinitialiser la session d'Alice
        self.assertEqual(c_bob.get(f"/api/conversations/{conv_id}").status_code, 404)
        self.assertEqual(
            c_bob.patch(
                f"/api/conversations/{conv_id}",
                data=json.dumps({"title": "Hack"}),
                content_type="application/json",
            ).status_code,
            404,
        )
        self.assertEqual(c_bob.delete(f"/api/conversations/{conv_id}").status_code, 404)
        self.assertEqual(self._post_json(c_bob, "/api/chat/reset", {"session_id": conv_id}).status_code, 403)
        self.assertEqual(self._post_json(c_anon, "/api/chat/reset", {"session_id": conv_id}).status_code, 403)

        # Alice peut réinitialiser sa propre session
        self.assertEqual(self._post_json(c_alice, "/api/chat/reset", {"session_id": conv_id}).status_code, 200)

    def test_rbac_on_all_admin_rag_endpoints(self) -> None:
        c_anon = Client()
        c_user, _ = self._create_user_client("normal@scoguide.cm")

        for client_obj, expected in ((c_anon, 401), (c_user, 403)):
            self.assertEqual(client_obj.get("/api/admin/rag/status").status_code, expected)
            self.assertEqual(
                self._post_json(client_obj, "/api/admin/rag/upsert", {"category": "ipes", "nom": "Test"}).status_code,
                expected,
            )
            self.assertEqual(self._post_json(client_obj, "/api/admin/rag/reindex", {}).status_code, expected)
            self.assertEqual(client_obj.get("/api/admin/rag/jobs/rag-inexistant").status_code, expected)

    def test_admin_rag_validation_blocks_xss_urls_and_bad_categories(self) -> None:
        c_admin, _ = self._create_admin_client()

        # Catégorie invalide -> 400
        r_bad_cat = self._post_json(c_admin, "/api/admin/rag/upsert", {"category": "hack", "nom": "Test"})
        self.assertEqual(r_bad_cat.status_code, 400)

        # Nom trop court -> 400
        r_short = self._post_json(c_admin, "/api/admin/rag/upsert", {"category": "ipes", "nom": "A"})
        self.assertEqual(r_short.status_code, 400)

        # Schéma URL malveillant javascript: ou data: -> 400
        for bad_url in ("javascript:alert(1)", "data:text/html,<script>alert(1)</script>", "ftp://evil.cm"):
            r_xss = self._post_json(
                c_admin,
                "/api/admin/rag/upsert",
                {"category": "ipes", "nom": "Institut Sécurité", "site_web": bad_url},
            )
            self.assertEqual(r_xss.status_code, 400, f"Bad URL {bad_url} should be rejected")

    def test_admin_rag_upsert_and_reindex_isolated_with_metadata_compatibility(self) -> None:
        """Teste l'upsert Public/Privé/IPES et la réindexation en isolant les fichiers sur disque."""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            shutil.copytree(Config.INDEXES_DIR, tmp / "indexes")
            shutil.copy(Config.IPES_PATH, tmp / "ipes_structured.json")
            shutil.copy(rus.UNIVERSITIES_PATH, tmp / "universites_publiques_et_privees_cm.json")
            shutil.copy(Config.CHUNKS_PATH, tmp / "rag_chunks.jsonl")

            with (
                patch.object(Config, "IPES_PATH", tmp / "ipes_structured.json"),
                patch.object(Config, "CHUNKS_PATH", tmp / "rag_chunks.jsonl"),
                patch.object(Config, "INDEXES_DIR", tmp / "indexes"),
                patch.object(Config, "USE_CHROMADB", False),
                patch.object(rus, "UNIVERSITIES_PATH", tmp / "universites_publiques_et_privees_cm.json"),
                patch.object(rus, "JOBS_LOG_PATH", tmp / "admin_rag_jobs.json"),
            ):
                svc = rus.RagUpdateService()

                # 1. Mise à jour d'une Université d'État (sans web pour déterminisme CI)
                job_pub = svc.start_upsert_job(
                    {
                        "category": "public",
                        "nom": "Université de Douala",
                        "filieres": "Intelligence Artificielle",
                        "site_web": "https://www.univ-douala.cm",
                        "enrich_web": False,
                    },
                    admin_email="sec.admin@scoguide.cm",
                    run_sync=True,
                )
                self.assertEqual(job_pub["status"], "completed")
                self.assertEqual(job_pub["result_summary"]["action"], "updated")

                # 2. Ajout d'une Université privée
                job_priv = svc.start_upsert_job(
                    {
                        "category": "private",
                        "nom": "Université Privée Test Douala",
                        "ville": "Douala",
                        "region": "Littoral",
                        "domaines": "Informatique, Gestion",
                        "enrich_web": False,
                    },
                    admin_email="sec.admin@scoguide.cm",
                    run_sync=True,
                )
                self.assertEqual(job_priv["status"], "completed")
                self.assertEqual(job_priv["result_summary"]["action"], "created")

                # 3. Ajout d'un IPES + reconstruction des index + vérification compatibilité /api/metadata
                job_ipes = svc.start_upsert_job(
                    {
                        "category": "ipes",
                        "nom": "Institut Supérieur Sécurité Yaoundé",
                        "sigle": "ISSY",
                        "ville": "Yaoundé",
                        "region": "Centre",
                        "diplomes": "BTS, Licence Professionnelle",
                        "domaines": "Informatique, Réseaux & Télécoms",
                        "enrich_web": False,
                    },
                    admin_email="sec.admin@scoguide.cm",
                    run_sync=True,
                )
                self.assertEqual(job_ipes["status"], "completed")
                self.assertEqual(job_ipes["result_summary"]["action"], "created")

                # 4. Vérifie que summary_stats.json contient toutes les clés requises par /api/metadata
                stats = json.loads((tmp / "indexes" / "summary_stats.json").read_text(encoding="utf-8"))
                self.assertEqual(stats["total_ipes"], 414)
                self.assertIn("unique_specialites_indexed", stats)
                self.assertIn("ipes_by_city_top20", stats)
                self.assertIn("ipes_by_diploma", stats)
                self.assertIn("ipes_by_domain", stats)

                # 5. Réindexation complète synchrone
                job_re = svc.start_full_reindex_job(admin_email="sec.admin@scoguide.cm", run_sync=True)
                self.assertEqual(job_re["status"], "completed")

                # 6. Statut paginé (4 tâches créées, per_page=2 -> 2 pages)
                st_p1 = svc.get_status_payload(page=1, per_page=2)
                st_p2 = svc.get_status_payload(page=2, per_page=2)
                self.assertEqual(st_p1["total_jobs"], 4)
                self.assertEqual(st_p1["total_pages"], 2)
                self.assertEqual(len(st_p1["jobs"]), 2)
                self.assertEqual(len(st_p2["jobs"]), 2)
                self.assertNotEqual(st_p1["jobs"][0]["id"], st_p2["jobs"][0]["id"])

                # Restaure le runtime sur les données réelles après le test isolé
                configure_runtime(tools=self.tools, agent=self.agent, recommendation_engine=self.engine)

    def test_admin_rag_http_endpoints_202_409_429_and_job_lookup(self) -> None:
        c_admin, _ = self._create_admin_client("rag.http@scoguide.cm")

        fake_job = {
            "id": "rag-demo1234",
            "type": "upsert",
            "category": "ipes",
            "target_name": "Institut Demo",
            "status": "queued",
            "progress": 5,
            "step_label": "En file",
            "steps_log": [],
            "web_sources": [],
        }
        with patch.object(rus.rag_update_service, "start_upsert_job", return_value=fake_job):
            r_up = self._post_json(
                c_admin,
                "/api/admin/rag/upsert",
                {"category": "ipes", "nom": "Institut Demo", "site_web": "https://demo.cm"},
            )
            self.assertEqual(r_up.status_code, 202)
            self.assertEqual(r_up.json()["job"]["id"], "rag-demo1234")

        # Consultation d'une tâche existante vs inexistante
        with patch.object(rus.rag_update_service, "get_job", return_value=fake_job):
            self.assertEqual(c_admin.get("/api/admin/rag/jobs/rag-demo1234").status_code, 200)
        self.assertEqual(c_admin.get("/api/admin/rag/jobs/inexistant").status_code, 404)

        # Concurrence sur réindexation complète -> 409 Conflict
        with patch.object(rus.rag_update_service, "has_active_reindex", return_value=True):
            self.assertEqual(self._post_json(c_admin, "/api/admin/rag/reindex", {}).status_code, 409)

        # Réindexation complète -> 202 puis cooldown -> 429
        with (
            patch.object(rus.rag_update_service, "has_active_reindex", return_value=False),
            patch.object(rus.rag_update_service, "start_full_reindex_job", return_value=fake_job),
        ):
            self.assertEqual(self._post_json(c_admin, "/api/admin/rag/reindex", {}).status_code, 202)
            self.assertEqual(self._post_json(c_admin, "/api/admin/rag/reindex", {}).status_code, 429)

    def test_auth_validation_short_password_and_invalid_email(self) -> None:
        c = Client()
        # E-mail invalide -> 400
        r_bad_email = self._post_json(
            c,
            "/api/auth/register",
            {"full_name": "Test User", "email": "pas-un-email", "password": "password123"},
        )
        self.assertEqual(r_bad_email.status_code, 400)

        # Mot de passe < 6 caractères -> 400
        r_short_pw = self._post_json(
            c,
            "/api/auth/register",
            {"full_name": "Test User", "email": "short@scoguide.cm", "password": "12345"},
        )
        self.assertEqual(r_short_pw.status_code, 400)

        # Mot de passe = 6 caractères sans caractère spécial -> 201
        r_ok_pw = self._post_json(
            c,
            "/api/auth/register",
            {"full_name": "Test User", "email": "sixchars@scoguide.cm", "password": "abc123"},
        )
        self.assertEqual(r_ok_pw.status_code, 201)


if __name__ == "__main__":
    unittest.main()

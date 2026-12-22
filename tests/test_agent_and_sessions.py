"""Tests unitaires de l'agent OrientaCM : sessions thread-safe, boucles Tool-Calling Gemini/OpenAI mockées."""

from __future__ import annotations

import sys
import threading
import types as pytypes
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from services.ipes_service import IPESKnowledgeTools
from services.agent_service import OrientationAgent, SessionStore
from services.retriever_service import HybridRetriever


class TestSessionStore(unittest.TestCase):
    def test_max_turns_sliding_window(self) -> None:
        store = SessionStore(max_turns=2)
        for i in range(5):
            store.append("s1", "user", f"q{i}")
            store.append("s1", "assistant", f"a{i}")
        hist = store.get_history("s1")
        self.assertEqual(len(hist), 4)
        self.assertEqual(hist[0]["content"], "q3")
        self.assertEqual(hist[-1]["content"], "a4")

    def test_lru_max_sessions_eviction(self) -> None:
        store = SessionStore(max_turns=4, max_sessions=3)
        store.append("s1", "user", "m1")
        store.append("s2", "user", "m2")
        store.append("s3", "user", "m3")
        # Rafraîchir s1 pour que s2 devienne la plus ancienne
        _ = store.get_history("s1")
        store.append("s4", "user", "m4")

        self.assertEqual(len(store.get_history("s2")), 0)
        self.assertEqual(len(store.get_history("s1")), 1)
        self.assertEqual(len(store.get_history("s3")), 1)
        self.assertEqual(len(store.get_history("s4")), 1)

    def test_invalid_session_ids_ignored_safely(self) -> None:
        store = SessionStore()
        store.append("", "user", "hi")
        store.append(None, "user", "hi")  # type: ignore[arg-type]
        self.assertEqual(store.get_history(""), [])
        self.assertEqual(store.get_history(None), [])  # type: ignore[arg-type]
        store.reset(None)  # type: ignore[arg-type]

    def test_thread_safety_concurrent_sessions(self) -> None:
        store = SessionStore(max_turns=50, max_sessions=100)
        errors: list[Exception] = []

        def worker(idx: int) -> None:
            try:
                sid = f"thread-{idx % 10}"
                for j in range(25):
                    store.append(sid, "user", f"msg-{idx}-{j}")
                    _ = store.get_history(sid)
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(20)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])


class TestAgentFlows(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.retriever = HybridRetriever(use_chromadb=False)
        cls.tools = IPESKnowledgeTools(retriever=cls.retriever)

    def test_offline_legal_query_and_dirty_filters(self) -> None:
        agent = OrientationAgent(tools=self.tools, provider="offline")
        resp = agent.chat(
            message="Quelles sont les conditions d'admission en CPGE selon l'arrêté ?",
            filters={"region": None, "ville": 123},  # type: ignore[dict-item]
        )
        self.assertEqual(resp["provider"], "offline")
        self.assertTrue(any(t["tool"] == "search_knowledge_base" for t in resp["tools_used"]))
        self.assertIn("CPGE", resp["reply"].upper())

    def test_extract_sources_handles_correspondance_principale(self) -> None:
        sources = OrientationAgent._extract_sources(
            "get_ipes_details",
            {
                "correspondance_principale": {
                    "id": "IPES-LIT-081",
                    "denomination": "INSTITUT UNIVERSITAIRE DE LA CÔTE",
                    "ville": "Douala",
                    "region": "Littoral",
                    "pages_source": [200],
                },
                "autres_candidats": [],
            },
        )
        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0]["id"], "IPES-LIT-081")

    def test_mocked_gemini_multi_step_tool_calling_and_retry(self) -> None:
        agent = OrientationAgent(tools=self.tools, provider="gemini")

        fc = pytypes.SimpleNamespace(
            name="search_ipes",
            args={"mot_cle": "Génie Logiciel", "ville": "Douala", "diplome": "BTS", "limit": 3},
        )
        from google.genai import types as gtypes

        first_resp = pytypes.SimpleNamespace(
            function_calls=[fc],
            candidates=[
                pytypes.SimpleNamespace(
                    content=gtypes.Content(
                        role="model",
                        parts=[gtypes.Part.from_function_call(name=fc.name, args=fc.args)],
                    )
                )
            ],
            text="",
        )
        second_resp = pytypes.SimpleNamespace(
            function_calls=[],
            candidates=[],
            text="Voici des IPES autorisés en Génie Logiciel (BTS) à Douala selon le Répertoire MINESUP 2022.",
        )

        mock_client = MagicMock()
        # 1er appel: 503 transitoire -> retry -> first_resp (tool call) -> second_resp (texte final)
        mock_client.models.generate_content.side_effect = [
            RuntimeError("503 UNAVAILABLE"),
            first_resp,
            second_resp,
        ]
        agent._gemini_client = mock_client

        with patch("time.sleep", return_value=None):
            res = agent.chat(message="Je veux faire génie logiciel BTS à Douala", session_id="gem-1")

        self.assertEqual(res["provider"], "gemini")
        self.assertIn("Douala", res["reply"])
        self.assertEqual(len(res["tools_used"]), 1)
        self.assertEqual(res["tools_used"][0]["tool"], "search_ipes")
        self.assertGreater(len(res["sources"]), 0)
        self.assertEqual(mock_client.models.generate_content.call_count, 3)

    def test_mocked_gemini_persistent_503_graceful_offline_fallback(self) -> None:
        agent = OrientationAgent(tools=self.tools, provider="gemini")
        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = RuntimeError("503 UNAVAILABLE")
        agent._gemini_client = mock_client

        with patch("time.sleep", return_value=None):
            res = agent.chat(
                message="Conditions d'admission CPGE 21 ans",
                session_id="gem-503",
            )

        self.assertEqual(res["provider"], "offline-fallback")
        self.assertIn("surchargé", res["reply"])
        self.assertIn("21", res["reply"])
        self.assertGreater(len(res["sources"]), 0)
        # 2 tentatives sur le modèle principal + 1 tentative sur le modèle de secours
        self.assertEqual(mock_client.models.generate_content.call_count, 3)

    def test_mocked_gemini_switches_to_fallback_model_on_503(self) -> None:
        agent = OrientationAgent(tools=self.tools, provider="gemini")
        ok_resp = pytypes.SimpleNamespace(
            function_calls=[],
            candidates=[],
            text="Avec un Bac C, tu peux viser les CPGE, le Génie Logiciel ou le Génie Civil.",
        )
        mock_client = MagicMock()
        # 2x 503 sur gemini-3.5-flash-lite -> succès immédiat sur gemini-3.1-flash-lite
        mock_client.models.generate_content.side_effect = [
            RuntimeError("503 UNAVAILABLE"),
            RuntimeError("503 UNAVAILABLE"),
            ok_resp,
        ]
        agent._gemini_client = mock_client

        with patch("time.sleep", return_value=None):
            res = agent.chat(message="il y a quoi au cameroun pour un eleve avec un bac c", session_id="gem-fb")

        self.assertEqual(res["provider"], "gemini")
        self.assertIn("Bac C", res["reply"])
        called_models = [c.kwargs["model"] for c in mock_client.models.generate_content.call_args_list]
        self.assertEqual(called_models, ["gemini-3.5-flash-lite", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"])

    def test_offline_bac_series_orientation_never_empty(self) -> None:
        agent = OrientationAgent(tools=self.tools, provider="offline")
        res_c = agent.chat(message="il y a quoi au cameroun pour un eleve avec un bac c")
        self.assertNotIn("Aucun résultat trouvé", res_c["reply"])
        self.assertIn("série C", res_c["reply"])
        self.assertIn("CPGE", res_c["reply"])
        self.assertGreater(len(res_c["sources"]), 0)

        res_d = agent.chat(message="Je viens d'avoir le Bac D, que puis-je faire à Yaoundé ?", filters={"ville": "Yaoundé"})
        self.assertNotIn("Aucun résultat trouvé", res_d["reply"])
        self.assertIn("série D", res_d["reply"])
        self.assertGreater(len(res_d["sources"]), 0)

        res_gce = agent.chat(message="What can I study with GCE A-Level in Buea?", filters={"ville": "Buea"})
        self.assertNotIn("Aucun résultat trouvé", res_gce["reply"])
        self.assertIn("GCE Advanced Level", res_gce["reply"])

    def test_mocked_gemini_duplicate_tool_call_breaks_loop_and_synthesizes(self) -> None:
        agent = OrientationAgent(tools=self.tools, provider="gemini")
        from google.genai import types as gtypes

        fc = pytypes.SimpleNamespace(
            name="search_knowledge_base",
            args={"query": "CPGE 21 ans", "doc_type": "legal_text"},
        )
        loop_resp = pytypes.SimpleNamespace(
            function_calls=[fc],
            candidates=[
                pytypes.SimpleNamespace(
                    content=gtypes.Content(
                        role="model",
                        parts=[gtypes.Part.from_function_call(name=fc.name, args=fc.args)],
                    )
                )
            ],
            text="",
        )
        final_resp = pytypes.SimpleNamespace(
            function_calls=[],
            candidates=[],
            text="Selon l'arrêté MINESUP, l'âge maximal d'admission en CPGE est de 21 ans.",
        )

        mock_client = MagicMock()
        # 2 appels identiques d'outil -> boucle interrompue -> appel final forcé avec mode NONE
        mock_client.models.generate_content.side_effect = [loop_resp, loop_resp, final_resp]
        agent._gemini_client = mock_client

        res = agent.chat(message="Âge d'admission en CPGE ?", session_id="gem-dup")
        self.assertEqual(res["provider"], "gemini")
        self.assertIn("21 ans", res["reply"])
        self.assertEqual(len(res["tools_used"]), 1)
        self.assertEqual(mock_client.models.generate_content.call_count, 3)

    def test_mocked_openai_tool_calling_and_bad_json_args(self) -> None:
        agent = OrientationAgent(tools=self.tools, provider="openai")

        tool_call = MagicMock()
        tool_call.id = "call_1"
        tool_call.function.name = "get_ipes_statistics"
        tool_call.function.arguments = "{invalid-json"

        msg1 = MagicMock()
        msg1.tool_calls = [tool_call]
        msg1.model_dump.return_value = {"role": "assistant", "content": None, "tool_calls": []}

        msg2 = MagicMock()
        msg2.tool_calls = None
        msg2.content = "Le Cameroun compte 413 IPES autorisés dans le répertoire MINESUP 2022."

        resp1 = MagicMock(choices=[MagicMock(message=msg1)])
        resp2 = MagicMock(choices=[MagicMock(message=msg2)])

        mock_openai = MagicMock()
        mock_openai.chat.completions.create.side_effect = [resp1, resp2]
        agent._openai_client = mock_openai

        res = agent.chat(message="Combien d'IPES au Cameroun ?", session_id="oa-1")
        self.assertEqual(res["provider"], "openai")
        self.assertIn("413", res["reply"])
        self.assertEqual(res["tools_used"][0]["tool"], "get_ipes_statistics")


if __name__ == "__main__":
    unittest.main(verbosity=2)

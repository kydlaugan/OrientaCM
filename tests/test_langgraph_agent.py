"""Tests unitaires du workflow LangGraph multi-options (FR/EN, web sémantique, fallback hors-ligne)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from services.agent_service import OrientationAgent
from services.ipes_service import IPESKnowledgeTools
from services.langgraph_workflow import OrientationLangGraph
from services.retriever_service import HybridRetriever
from services.web_search_service import CameroonWebSearchService


class TestLangGraphOrientationWorkflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.retriever = HybridRetriever(use_chromadb=False)
        cls.tools = IPESKnowledgeTools(retriever=cls.retriever)

    def test_francophone_high_perf_selects_cpge_engineer(self) -> None:
        lg = OrientationLangGraph(
            tools=self.tools,
            web_search=CameroonWebSearchService(enabled=False),
        )
        state = lg.run(
            "J'ai un Bac C avec mention Très Bien (16/20), je vise l'excellence en ingénierie informatique et un double diplôme international.",
            enable_web_search=False,
        )
        self.assertEqual(state["profile"]["edu_system"], "francophone")
        self.assertEqual(state["profile"]["series"], "Bac C")
        self.assertEqual(state["profile"]["performance_level"], "elevee")
        self.assertEqual(state["best_option"]["id"], "voie_excellence_cpge_ingenieur")
        self.assertEqual(len(state["candidate_options"]), 3)
        self.assertEqual(state["graph_steps"], ["analyze_profile", "explore_local_rag", "evaluate_options"])

    def test_budget_conscious_student_selects_short_pro_pathway(self) -> None:
        lg = OrientationLangGraph(
            tools=self.tools,
            web_search=CameroonWebSearchService(enabled=False),
        )
        state = lg.run(
            "J'ai un Bac D avec un petit budget abordable (300 000 FCFA) et je veux faire Sciences Infirmières à Yaoundé.",
            enable_web_search=False,
        )
        self.assertEqual(state["profile"]["budget_profile"], "economique")
        self.assertEqual(state["profile"]["ville"], "Yaoundé")
        self.assertEqual(state["best_option"]["id"], "voie_courte_pro")
        self.assertGreater(len(state["ipes_matches"]), 0)

    def test_anglophone_gce_student_detected_and_recommended(self) -> None:
        lg = OrientationLangGraph(
            tools=self.tools,
            web_search=CameroonWebSearchService(enabled=False),
        )
        state = lg.run(
            "I have GCE A-Level with 4 papers and want to study Nursing HND in Buea. Which authorized school is best?",
            enable_web_search=False,
        )
        self.assertEqual(state["profile"]["language"], "en")
        self.assertEqual(state["profile"]["edu_system"], "anglophone")
        self.assertEqual(state["profile"]["series"], "GCE A-Level")
        self.assertEqual(state["profile"]["ville"], "Buea")
        self.assertIn("HND", state["best_option"]["nom"])

    def test_conditional_web_search_and_semantic_condensation(self) -> None:
        mock_web = CameroonWebSearchService(enabled=True)
        mock_web._raw_ddg_search = MagicMock(
            return_value=[
                {
                    "title": "Frais de scolarité IUC Douala 2026",
                    "url": "https://myiuc.com/tarifs-2026",
                    "snippet": "BTS à l'IUC Douala au Cameroun : 350 000 à 450 000 FCFA par an, paiement en tranches.",
                },
                {
                    "title": "Unrelated article about gardening",
                    "url": "https://example.org/gardening",
                    "snippet": "How to plant tomatoes in summer.",
                },
            ]
        )

        lg = OrientationLangGraph(tools=self.tools, web_search=mock_web)
        state = lg.run(
            "Quel est le prix actualisé 2026 pour un BTS à l'IUC Douala ?",
            enable_web_search=True,
        )
        self.assertTrue(state["needs_web_search"])
        self.assertIn("web_search_and_condense", state["graph_steps"])
        self.assertGreaterEqual(len(state["web_results"]), 1)
        self.assertEqual(state["web_results"][0]["domain"], "myiuc.com")
        self.assertIn("350 000", state["web_condensed_summary"])
        self.assertTrue(any(s.get("type") == "web" for s in state["sources"]))

    def test_automatic_offline_fallback_on_network_disconnection(self) -> None:
        agent = OrientationAgent(tools=self.tools, provider="gemini")
        # Simule une coupure réseau / DNS sur l'appel Gemini streamé
        agent._stream_gemini = MagicMock(side_effect=ConnectionError("Failed to resolve generativelanguage.googleapis.com"))
        agent._langgraph = OrientationLangGraph(
            tools=self.tools,
            web_search=CameroonWebSearchService(enabled=False),
        )

        events = list(agent.chat_stream("J'ai un Bac D et je veux faire Sciences Infirmières à Yaoundé"))
        types_seen = [e["type"] for e in events]
        self.assertIn("status", types_seen)
        self.assertIn("chunk", types_seen)
        self.assertIn("done", types_seen)
        done = [e for e in events if e["type"] == "done"][-1]
        self.assertEqual(done["provider"], "offline-fallback")
        self.assertIn("graph_steps", done)
        self.assertIsNotNone(done["best_option"])

    def test_greeting_smalltalk_skips_heavy_rag_and_responds_briefly(self) -> None:
        lg = OrientationLangGraph(
            tools=self.tools,
            web_search=CameroonWebSearchService(enabled=False),
        )
        state = lg.run("salut", enable_web_search=False)
        self.assertTrue(state["is_smalltalk"])
        self.assertEqual(state["smalltalk_kind"], "greeting")
        self.assertEqual(state["graph_steps"], ["analyze_profile"])
        self.assertEqual(state["sources"], [])

        agent = OrientationAgent(tools=self.tools, provider="offline")
        events = list(agent.chat_stream("salut"))
        done = [e for e in events if e["type"] == "done"][-1]
        self.assertEqual(done["sources"], [])
        self.assertEqual(done["graph_steps"], ["analyze_profile"])
        self.assertLess(len(done["reply"]), 350)
        self.assertIn("ScoGuide", done["reply"])

    def test_multi_turn_followup_inherits_previous_topic(self) -> None:
        lg = OrientationLangGraph(
            tools=self.tools,
            web_search=CameroonWebSearchService(enabled=False),
        )
        history = [
            {"role": "user", "content": "Quelles IPES proposent Génie Logiciel en BTS à Douala ?"},
            {"role": "assistant", "content": "Voici plusieurs IPES à Douala pour le BTS Génie Logiciel…"},
        ]
        state = lg.run("Et à Yaoundé ?", history=history, enable_web_search=False)
        self.assertEqual(state["profile"]["ville"], "Yaoundé")
        self.assertIn("Génie Logiciel", state["effective_query"])
        self.assertGreater(len(state["ipes_matches"]), 0)
        self.assertTrue(all("yaound" in ip["ville"].lower() for ip in state["ipes_matches"]))

    def test_focused_school_query_is_direct_without_unsolicited_pathway_comparison(self) -> None:
        lg = OrientationLangGraph(
            tools=self.tools,
            web_search=CameroonWebSearchService(enabled=False),
        )
        state = lg.run("Donne-moi les contacts et le site web de JFN-HUI", enable_web_search=False)
        self.assertEqual(state["profile"]["primary_intent"], "ecole_precise")
        self.assertIsNotNone(state["ipes_detail"])
        self.assertEqual(state["ipes_detail"]["id"], "IPES-LIT-080")
        self.assertNotIn("COMPARAISON DES PARCOURS ÉVALUÉS", state["decision_brief"])

    def test_unknown_school_triggers_anti_hallucination_guard(self) -> None:
        lg = OrientationLangGraph(
            tools=self.tools,
            web_search=CameroonWebSearchService(enabled=False),
        )
        state = lg.run(
            "Donne-moi la fiche, le téléphone et les frais de l'Institut Fantôme XYZ 2099",
            enable_web_search=False,
        )
        self.assertIsNone(state["ipes_detail"])
        self.assertEqual(state["ipes_matches"], [])
        self.assertGreater(len(state["grounding_gaps"]), 0)
        self.assertIn("GARDE-FOUS ANTI-HALLUCINATION", state["decision_brief"])

        offline_reply = OrientationAgent._synthesize_offline_from_graph(state)
        self.assertIn("aucun établissement", offline_reply.lower())
        self.assertIn("minesup.gov.cm", offline_reply.lower())

    def test_who_am_i_guest_and_authenticated_no_hallucination(self) -> None:
        agent = OrientationAgent(tools=self.tools, provider="offline")
        # Invité -> admet honnêtement qu'il ne connaît pas l'utilisateur, 0 source
        events_guest = list(agent.chat_stream("et moi je suis qui ?"))
        done_guest = [e for e in events_guest if e["type"] == "done"][-1]
        self.assertEqual(done_guest["sources"], [])
        self.assertEqual(done_guest["graph_steps"], ["analyze_profile"])
        self.assertIn("ne sais pas encore qui tu es", done_guest["reply"].lower())

        # Utilisateur connecté -> renvoie uniquement les vraies données du compte
        user_info = {"full_name": "Yvan Mbarga", "email": "yvan@cm.test", "bac_series": "Terminale C"}
        events_auth = list(agent.chat_stream("et moi je suis qui ?", user_info=user_info))
        done_auth = [e for e in events_auth if e["type"] == "done"][-1]
        self.assertEqual(done_auth["sources"], [])
        self.assertIn("Yvan Mbarga", done_auth["reply"])
        self.assertIn("Terminale C", done_auth["reply"])

    def test_off_topic_query_routes_to_conversational_without_rag_dump(self) -> None:
        lg = OrientationLangGraph(
            tools=self.tools,
            web_search=CameroonWebSearchService(enabled=False),
        )
        for trick in ("Quelle est la capitale du Japon ?", "raconte-moi une blague", "j'ai faim"):
            state = lg.run(trick, enable_web_search=False)
            self.assertEqual(state["route_mode"], "conversational", f"Failed for: {trick}")
            self.assertEqual(state["sources"], [])
            self.assertEqual(state["graph_steps"], ["analyze_profile"])

    def test_response_format_templates_adapt_to_intent_language_and_deep_mode(self) -> None:
        ecole_fr = OrientationAgent._build_response_format_instruction("ecole_precise", lang="fr")
        self.assertIn("Fiche IPES", ecole_fr)
        self.assertIn("Formations clés", ecole_fr)

        orient_fr = OrientationAgent._build_response_format_instruction("orientation_parcours", lang="fr")
        self.assertIn("Option recommandée", orient_fr)
        self.assertIn("Alternatives rapides", orient_fr)

        rank_en = OrientationAgent._build_response_format_instruction("classement", lang="en")
        self.assertIn("Compact table", rank_en)

        tarifs_fr = OrientationAgent._build_response_format_instruction("tarifs", lang="fr")
        self.assertIn("Repères de frais", tarifs_fr)

        deep_fr = OrientationAgent._build_response_format_instruction("ecole_precise", lang="fr", deep_analysis=True)
        self.assertIn("analyse approfondie", deep_fr.lower())

        # Vérifie que chat_stream injecte bien le micro-template adapté dans le prompt envoyé au LLM
        agent = OrientationAgent(tools=self.tools, provider="gemini")
        captured_prompts: list[str] = []

        def fake_stream(prompt, history, tools_used, sources, direct_synthesis=False):
            captured_prompts.append(prompt)
            yield {"type": "chunk", "delta": "Fiche synthétique JFN-HUI."}
            yield {"type": "_final_reply", "reply": "Fiche synthétique JFN-HUI."}

        agent._stream_gemini = fake_stream  # type: ignore[method-assign]
        agent._langgraph = OrientationLangGraph(
            tools=self.tools,
            web_search=CameroonWebSearchService(enabled=False),
        )
        _ = list(agent.chat_stream("Donne-moi les contacts et infos sur JFN-HUI"))
        self.assertEqual(len(captured_prompts), 1)
        self.assertIn("Fiche IPES concise", captured_prompts[0])

    def test_state_universities_list_returns_all_11_without_unrelated_ipes(self) -> None:
        lg = OrientationLangGraph(
            tools=self.tools,
            web_search=CameroonWebSearchService(enabled=False),
        )
        state = lg.run("listes moi les universite d;etats au cameroun", enable_web_search=False)
        self.assertEqual(state["profile"]["primary_intent"], "universites_panorama")
        self.assertTrue(state["profile"]["public_only"])
        self.assertEqual(state["ipes_matches"], [])
        self.assertFalse(any(s.get("type") == "ipes" for s in state["sources"]))
        brief = state["decision_brief"]
        for expected in (
            "Yaoundé I", "Yaoundé II", "Douala", "Dschang", "Ngaoundéré",
            "Buea", "Bamenda", "Maroua", "Bertoua", "Ebolowa", "Garoua",
        ):
            self.assertIn(expected, brief, f"Missing state university: {expected}")

    def test_followup_je_veux_la_liste_inherits_state_universities_topic(self) -> None:
        lg = OrientationLangGraph(
            tools=self.tools,
            web_search=CameroonWebSearchService(enabled=False),
        )
        history = [
            {"role": "user", "content": "listes moi les universite d;etats au cameroun"},
            {"role": "assistant", "content": "Le Cameroun compte 11 universités d'État."},
        ]
        state = lg.run("je veux la liste", history=history, enable_web_search=False)
        self.assertEqual(state["profile"]["primary_intent"], "universites_panorama")
        self.assertIn("Bertoua", state["decision_brief"])
        self.assertIn("Garoua", state["decision_brief"])
        self.assertFalse(any(s.get("type") == "ipes" for s in state["sources"]))

    def test_public_and_private_universities_panorama_has_both_blocks_without_random_ipes(self) -> None:
        lg = OrientationLangGraph(
            tools=self.tools,
            web_search=CameroonWebSearchService(enabled=False),
        )
        state = lg.run(
            "je veux la liste des universites au cameourn prive et pubic, ipes",
            enable_web_search=False,
        )
        self.assertEqual(state["profile"]["primary_intent"], "universites_panorama")
        self.assertTrue(state["profile"]["includes_public"])
        self.assertTrue(state["profile"]["includes_private"])
        self.assertEqual(state["ipes_matches"], [])
        self.assertIn("Garoua", state["decision_brief"])
        self.assertIn("UCAC", state["decision_brief"])
        self.assertIn("413", state["decision_brief"])

    def test_specific_public_university_query_returns_exact_faculties_and_schools(self) -> None:
        lg = OrientationLangGraph(
            tools=self.tools,
            web_search=CameroonWebSearchService(enabled=False),
        )
        state = lg.run(
            "Quelles facultés et grandes écoles à l'Université de Douala ?",
            enable_web_search=False,
        )
        self.assertEqual(state["profile"]["primary_intent"], "universites_panorama")
        self.assertTrue(state["profile"]["public_only"])
        self.assertIn("ENSPD", state["decision_brief"])
        self.assertIn("ESSEC", state["decision_brief"])
        self.assertFalse(any(s.get("type") == "ipes" for s in state["sources"]))

    def test_full_cameroon_school_orientation_topics_routed_and_grounded(self) -> None:
        lg = OrientationLangGraph(
            tools=self.tools,
            web_search=CameroonWebSearchService(enabled=False),
        )
        cases = [
            ("Je suis en 3ème et j'hésite entre Seconde C, D et TI, que choisir ?", ("Série C", "Série D", "Série TI")),
            ("Je n'ai pas eu le Bac, quelles formations MINEFOP ou alternatives sans le Bac au Cameroun ?", ("MINEFOP", "CQP", "Capacité en Droit")),
            ("Comment obtenir une bourse d'études ou faire Campus France depuis le Cameroun ?", ("Campus France", "MINESUP")),
            ("Comment obtenir l'équivalence d'un diplôme étranger au MINESUP et authentifier un Bac à l'OBC ?", ("OBC", "CNEFDE")),
        ]
        for query, expected_terms in cases:
            state = lg.run(query, enable_web_search=False)
            self.assertEqual(state["route_mode"], "domain", f"Wrong route for: {query}")
            self.assertEqual(state["profile"]["primary_intent"], "orientation_scolaire", f"Wrong intent for: {query}")
            self.assertFalse(any(s.get("type") == "ipes" for s in state["sources"]), f"Unexpected IPES pollution for: {query}")
            for term in expected_terms:
                self.assertIn(term, state["decision_brief"], f"Missing '{term}' for: {query}")

    def test_ngoa_ekelle_and_est_ce_que_yaounde1_routing_no_region_bug(self) -> None:
        lg = OrientationLangGraph(
            tools=self.tools,
            web_search=CameroonWebSearchService(enabled=False),
        )
        st1 = lg.run("je veux faire informatique a ngo ekele quelle sont les modalite", enable_web_search=False)
        self.assertEqual(st1["profile"]["matched_public_univ"], "Université de Yaoundé I")
        self.assertEqual(st1["profile"]["ville"], "Yaoundé")
        self.assertEqual(st1["profile"]["region"], "")
        self.assertTrue(st1["profile"]["public_only"])
        self.assertEqual(st1["ipes_matches"], [])
        self.assertIn("preinscriptions.uninet.cm", st1["decision_brief"])

        st2 = lg.run("est ce qu;l ya des critere specifique a l;universite de Yaounde 1 ?", enable_web_search=False)
        self.assertEqual(st2["profile"]["matched_public_univ"], "Université de Yaoundé I")
        self.assertEqual(st2["profile"]["ville"], "Yaoundé")
        self.assertEqual(st2["profile"]["region"], "")
        self.assertTrue(st2["profile"]["public_only"])
        self.assertIn("preinscriptions.uninet.cm", st2["decision_brief"])
        self.assertIn("ENSPY", st2["decision_brief"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

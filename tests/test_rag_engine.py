"""Tests automatisés du moteur RAG hybride, des outils structurés et de l'intégrité des données."""

from __future__ import annotations

import inspect
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from services.ipes_service import IPESKnowledgeTools
from services.agent_service import OrientationAgent
from services.retriever_service import (
    HybridRetriever,
    expand_query_tokens,
    language_matches,
    normalize_region,
    normalize_text,
    region_matches,
    tokenize,
)


class TestDataIntegrityAndNormalization(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.retriever = HybridRetriever(use_chromadb=False)
        cls.tools = IPESKnowledgeTools(retriever=cls.retriever)

    def test_chunks_and_ipes_loaded(self) -> None:
        self.assertEqual(len(self.tools.ipes_list), 413)
        self.assertGreaterEqual(len(self.retriever.chunks), 1743)
        self.assertEqual(len(self.tools.ipes_by_id), 413)
        self.assertEqual(len(self.retriever.chunk_by_id), len(self.retriever.chunks))

    def test_every_ipes_has_required_schema_fields(self) -> None:
        required = {
            "id", "denomination", "sigle", "region", "ville", "quartier_adresse",
            "promoteur", "diplomes_offerts", "domaines", "langues",
            "tutelles_academiques", "contacts", "formations", "pages_source",
        }
        seen_ids = set()
        for ip in self.tools.ipes_list:
            self.assertTrue(required.issubset(ip.keys()), f"Champs manquants sur {ip.get('id')}")
            self.assertNotIn(ip["id"], seen_ids)
            seen_ids.add(ip["id"])
            self.assertTrue(ip["denomination"].strip())
            self.assertTrue(ip["region"].strip())

    def test_region_counts_sum_to_total_ipes(self) -> None:
        regions = list(self.tools.by_region_city.keys())
        self.assertEqual(len(regions), 10)
        total = sum(self.tools.get_ipes_statistics(r)["total_ipes"] for r in regions)
        self.assertEqual(total, 413)

    def test_text_region_and_language_normalization(self) -> None:
        self.assertEqual(normalize_text("Yaoundé — Génie Électrique"), "yaounde — genie electrique")
        self.assertEqual(normalize_text(None), "")
        self.assertEqual(normalize_text(123), "123")

        self.assertEqual(normalize_region("Extrême-Nord"), "extreme nord")
        self.assertTrue(region_matches("Sud-Ouest", "Sud Ouest"))
        self.assertFalse(region_matches("Ouest", "Nord-Ouest"))
        self.assertFalse(region_matches("Nord", "Extrême-Nord"))
        self.assertFalse(region_matches("Sud", "Sud-Ouest"))

        self.assertTrue(language_matches("fr", ["français"]))
        self.assertTrue(language_matches("french", ["français"]))
        self.assertTrue(language_matches("english", ["anglais"]))
        self.assertTrue(language_matches("bilingual", ["français", "anglais"]))
        self.assertFalse(language_matches("bilingue", ["français"]))

    def test_tokenization_and_synonym_expansion(self) -> None:
        toks = tokenize("Je veux devenir développeur ou infirmier à Yaoundé")
        self.assertIn("developpeur", toks)
        self.assertIn("infirmier", toks)
        self.assertNotIn("veux", toks)
        expanded = expand_query_tokens(toks)
        self.assertIn("logiciel", expanded)
        self.assertIn("nursing", expanded)


class TestRAGOrientationEngine(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.retriever = HybridRetriever(use_chromadb=False)
        cls.tools = IPESKnowledgeTools(retriever=cls.retriever)
        cls.agent = OrientationAgent(tools=cls.tools, provider="offline")

    def test_search_ipes_software_douala_bts(self) -> None:
        res = self.tools.search_ipes(mot_cle="Génie Logiciel", ville="Douala", diplome="BTS")
        self.assertGreater(res["total_trouve"], 10)
        for item in res["resultats"]:
            self.assertEqual(item["ville"], "Douala")
            self.assertIn("BTS", item["diplomes_offerts"])

    def test_search_ipes_language_filters_and_aliases(self) -> None:
        bilingue = self.tools.search_ipes(langue="bilingual", region="Centre", limit=10)
        self.assertGreater(bilingue["total_trouve"], 10)
        for item in bilingue["resultats"]:
            self.assertIn("français", item["langues"])
            self.assertIn("anglais", item["langues"])

        en_only = self.tools.search_ipes(langue="english", region="Sud-Ouest", limit=10)
        self.assertGreater(en_only["total_trouve"], 10)
        for item in en_only["resultats"]:
            self.assertEqual(item["region"], "Sud-Ouest")
            self.assertIn("anglais", item["langues"])

    def test_search_ipes_short_token_no_false_substring_collision(self) -> None:
        # 'rh' doit matcher Ressources Humaines (via synonymes/token), pas un simple sous-mot arbitraire
        res = self.tools.search_ipes(mot_cle="rh", ville="Douala", limit=5)
        self.assertGreater(res["total_trouve"], 0)
        # Mot-clé absurde inexistant -> 0 résultat
        none_res = self.tools.search_ipes(mot_cle="zyxwvut999inexistant")
        self.assertEqual(none_res["total_trouve"], 0)
        self.assertEqual(none_res["resultats"], [])

    def test_search_ipes_limit_clamping_and_invalid_limit(self) -> None:
        res_bad = self.tools.search_ipes(ville="Douala", limit="not_a_number")  # type: ignore[arg-type]
        self.assertEqual(res_bad["affiches"], 10)
        res_high = self.tools.search_ipes(ville="Douala", limit=999)
        self.assertEqual(res_high["affiches"], 25)
        res_low = self.tools.search_ipes(ville="Douala", limit=-5)
        self.assertEqual(res_low["affiches"], 1)

    def test_find_schools_by_specialty_nursing_buea(self) -> None:
        res = self.tools.find_schools_by_specialty(specialite="Nursing", ville="Buea", diplome="HND")
        self.assertGreater(res["total_etablissements"], 3)
        self.assertTrue(any("Nursing" in s for s in res["specialites_correspondantes"]))

    def test_find_schools_by_specialty_empty_guard(self) -> None:
        res = self.tools.find_schools_by_specialty(specialite="   ")
        self.assertEqual(res["total_etablissements"], 0)
        self.assertIn("erreur", res)

    def test_get_ipes_details_by_sigle_id_and_errors(self) -> None:
        iuc = self.tools.get_ipes_details("IUC")
        self.assertIn("INSTITUT UNIVERSITAIRE DE LA CÔTE", iuc["denomination"])
        self.assertEqual(iuc["ville"], "Douala")
        self.assertGreater(len(iuc["formations"]), 5)

        # Recherche par ID insensible à la casse et nom partiel
        by_id = self.tools.get_ipes_details(iuc["id"].lower())
        self.assertEqual(by_id["id"], iuc["id"])
        siantou = self.tools.get_ipes_details("Siantou")
        self.assertNotIn("erreur", siantou)

        # Entrée vide, ID IPES inexistant ou nom fictif
        self.assertIn("erreur", self.tools.get_ipes_details(""))
        self.assertIn("erreur", self.tools.get_ipes_details("IPES-CEN-999"))
        self.assertIn("erreur", self.tools.get_ipes_details("ECOLE_QUI_N_EXISTE_PAS_XYZ"))

    def test_legal_cpge_retrieval(self) -> None:
        kb = self.tools.search_knowledge_base(
            query="conditions d'admission âge 21 ans baccalauréat parcours MPSI PCSI CPGE",
            doc_type="legal_text",
            top_k=5,
        )
        self.assertGreater(kb["nb_resultats"], 0)
        combined = " ".join(p["text"] for p in kb["passages"])
        self.assertIn("MPSI", combined)
        self.assertIn("21 ans", combined)

    def test_retriever_filters_strict_region_and_diplome(self) -> None:
        hits = self.retriever.search(
            query="comptabilité gestion",
            region="Ouest",
            diplome="BTS",
            top_k=5,
        )
        self.assertGreater(len(hits), 0)
        for h in hits:
            self.assertEqual(h["metadata"].get("region"), "Ouest")
            self.assertTrue(
                any("bts" in normalize_text(d) for d in h["metadata"].get("diplomes", []))
            )

    def test_statistics_and_region_disambiguation(self) -> None:
        stats_all = self.tools.get_ipes_statistics()
        self.assertEqual(stats_all["total_ipes"], 413)
        # Vérifie qu'il n'y a aucune confusion entre Ouest/Nord-Ouest, Nord/Extrême-Nord, Sud/Sud-Ouest
        self.assertEqual(self.tools.get_ipes_statistics("Ouest")["total_ipes"], 41)
        self.assertEqual(self.tools.get_ipes_statistics("Nord-Ouest")["total_ipes"], 33)
        self.assertEqual(self.tools.get_ipes_statistics("Nord")["total_ipes"], 6)
        self.assertEqual(self.tools.get_ipes_statistics("Extrême-Nord")["total_ipes"], 4)
        self.assertEqual(self.tools.get_ipes_statistics("Sud")["total_ipes"], 14)
        self.assertEqual(self.tools.get_ipes_statistics("Sud-Ouest")["total_ipes"], 51)

        # Région inconnue -> erreur explicite (ne retourne pas les 413 nationaux par erreur)
        unknown = self.tools.get_ipes_statistics("Atlantis")
        self.assertIn("erreur", unknown)
        self.assertEqual(len(unknown["regions_disponibles"]), 10)

    def test_execute_tool_dispatch_and_schemas_match_signatures(self) -> None:
        schemas = self.tools.get_tool_schemas()
        self.assertEqual(len(schemas), 5)
        for schema in schemas:
            fn = getattr(self.tools, schema["name"])
            sig = inspect.signature(fn)
            props = schema["parameters"]["properties"]
            for prop_name in props:
                self.assertIn(prop_name, sig.parameters)
            for req in schema["parameters"].get("required", []):
                self.assertIn(req, props)

        # Arguments hallucinés par un LLM ignorés proprement
        res = self.tools.execute_tool(
            "search_ipes",
            {"ville": "Douala", "diplome": "BTS", "hallucinated_param": "boom", "region": None},
        )
        self.assertGreater(res["total_trouve"], 0)

        # Outil inconnu
        err = self.tools.execute_tool("non_existent_tool", {})
        self.assertIn("erreur", err)

    def test_offline_agent_chat_and_session_memory(self) -> None:
        resp = self.agent.chat(
            message="Je veux faire sciences infirmières à Yaoundé",
            filters={"ville": "Yaoundé", "diplome": "BTS"},
        )
        self.assertEqual(resp["provider"], "offline")
        self.assertIn("session_id", resp)
        self.assertTrue(len(resp["reply"]) > 50)
        self.assertGreater(len(resp["sources"]), 0)
        self.assertEqual(len(self.agent.sessions.get_history(resp["session_id"])), 2)

        # Test reset
        self.agent.sessions.reset(resp["session_id"])
        self.assertEqual(len(self.agent.sessions.get_history(resp["session_id"])), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)

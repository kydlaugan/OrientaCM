"""Outils déterministes structurés et RAG hybride exposés à l'agent LLM."""

from __future__ import annotations

import json
import re
from typing import Any

from config import Config
from services.retriever_service import (
    HybridRetriever,
    expand_query_tokens,
    language_matches,
    normalize_text,
    region_matches,
    tokenize,
)


def _safe_int(val: Any, default: int, min_val: int, max_val: int) -> int:
    try:
        parsed = int(val) if val not in (None, "") else default
    except (TypeError, ValueError):
        parsed = default
    return max(min_val, min(parsed, max_val))


class IPESKnowledgeTools:
    """Charge les bases JSON structurées + index inversés + HybridRetriever."""

    def __init__(self, retriever: HybridRetriever | None = None):
        self.retriever = retriever or HybridRetriever()

        with Config.IPES_PATH.open("r", encoding="utf-8") as f:
            self.ipes_list: list[dict[str, Any]] = json.load(f)
        self.ipes_by_id: dict[str, dict[str, Any]] = {ip["id"]: ip for ip in self.ipes_list}

        with (Config.INDEXES_DIR / "summary_stats.json").open("r", encoding="utf-8") as f:
            self.summary_stats: dict[str, Any] = json.load(f)

        with (Config.INDEXES_DIR / "by_specialty.json").open("r", encoding="utf-8") as f:
            self.by_specialty: dict[str, list[dict[str, Any]]] = json.load(f)

        with (Config.INDEXES_DIR / "by_region_and_city.json").open("r", encoding="utf-8") as f:
            self.by_region_city: dict[str, dict[str, list[dict[str, Any]]]] = json.load(f)

        # Pré-calcul d'un texte de recherche normalisé et des tokens par IPES pour des filtres ultra-rapides
        self._ipes_search_blobs: dict[str, str] = {}
        self._ipes_token_sets: dict[str, set[str]] = {}
        for ip in self.ipes_list:
            parts = [
                ip["denomination"], ip["sigle"], ip["region"], ip["ville"],
                ip["quartier_adresse"], ip["promoteur"],
                " ".join(ip["diplomes_offerts"]),
                " ".join(ip["domaines"]),
                " ".join(ip["tutelles_academiques"]),
            ]
            for form in ip["formations"]:
                parts.append(form["faculte_ou_ecole"])
                for fl in form["filieres"]:
                    parts.append(fl["filiere"])
                    for sp in fl["specialites"]:
                        parts.append(sp["nom"])
                        parts.extend(sp["options"])
            blob = normalize_text(" ".join(parts))
            self._ipes_search_blobs[ip["id"]] = blob
            self._ipes_token_sets[ip["id"]] = set(tokenize(blob, remove_stopwords=False))

    # ---------------------------------------------------------
    # OUTIL 1 : Recherche multicritères sur les 413 IPES
    # ---------------------------------------------------------
    def search_ipes(
        self,
        mot_cle: str = "",
        region: str = "",
        ville: str = "",
        diplome: str = "",
        domaine: str = "",
        langue: str = "",
        limit: int = 10,
    ) -> dict[str, Any]:
        limit = _safe_int(limit, default=10, min_val=1, max_val=25)
        reg_n = normalize_text(region)
        vil_n = normalize_text(ville)
        dip_n = normalize_text(diplome)
        dom_n = normalize_text(domaine)
        lan_n = normalize_text(langue)
        kw_tokens = tokenize(mot_cle) if mot_cle else []
        kw_expanded = expand_query_tokens(kw_tokens) if kw_tokens else []

        matches: list[tuple[float, dict[str, Any]]] = []
        for ip in self.ipes_list:
            if reg_n and not region_matches(region, ip["region"]):
                continue
            if (
                vil_n
                and vil_n not in normalize_text(ip["ville"])
                and vil_n not in normalize_text(ip["quartier_adresse"])
            ):
                continue
            if dip_n and not any(dip_n in normalize_text(d) for d in ip["diplomes_offerts"]):
                continue
            if dom_n and not any(dom_n in normalize_text(d) for d in ip["domaines"]):
                continue
            if lan_n and not language_matches(langue, ip["langues"]):
                continue

            score = 1.0
            if kw_tokens:
                blob = self._ipes_search_blobs[ip["id"]]
                tok_set = self._ipes_token_sets[ip["id"]]
                denom_n = normalize_text(ip["denomination"] + " " + ip["sigle"])

                def _tok_in_ipes(t: str, _tok_set: set[str] = tok_set, _blob: str = blob) -> bool:
                    # Évite les faux positifs sur les sigles courts (ex: 'ia', 'rh') à l'intérieur d'autres mots
                    return (t in _tok_set) if len(t) <= 3 else (t in _blob)

                exact_hits = sum(1 for t in kw_tokens if _tok_in_ipes(t))
                syn_hits = sum(1 for t in kw_expanded if t not in kw_tokens and _tok_in_ipes(t))
                if exact_hits == 0 and syn_hits == 0:
                    continue
                # Bonus si la phrase ou le sigle apparaît directement dans le nom
                name_bonus = 3.0 if normalize_text(mot_cle) in denom_n else 0.0
                score = exact_hits * 2.0 + syn_hits * 0.6 + name_bonus

            matches.append((score, ip))

        matches.sort(key=lambda kv: (-kv[0], kv[1]["region"], kv[1]["ville"], kv[1]["denomination"]))
        total_found = len(matches)

        items = []
        for _, ip in matches[:limit]:
            items.append({
                "id": ip["id"],
                "denomination": ip["denomination"],
                "sigle": ip["sigle"],
                "region": ip["region"],
                "ville": ip["ville"],
                "quartier_adresse": ip["quartier_adresse"],
                "diplomes_offerts": ip["diplomes_offerts"],
                "langues": ip["langues"],
                "domaines": ip["domaines"][:6],
                "telephones": ip["contacts"]["telephones"],
                "emails": ip["contacts"].get("emails", []),
                "sites_web": ip["contacts"].get("sites_web", []),
                "frais_scolarite_indicatifs": ip.get("frais_scolarite_indicatifs", ""),
                "classement_et_distinctions": ip.get("classement_et_distinctions", ""),
                "pages_source": ip["pages_source"],
            })

        return {
            "total_trouve": total_found,
            "affiches": len(items),
            "criteres": {
                "mot_cle": mot_cle, "region": region, "ville": ville,
                "diplome": diplome, "domaine": domaine, "langue": langue,
            },
            "resultats": items,
        }

    # ---------------------------------------------------------
    # OUTIL 2 : Fiche complète d'un IPES précis
    # ---------------------------------------------------------
    def get_ipes_details(self, ipes_id_ou_nom: str) -> dict[str, Any]:
        q = (ipes_id_ou_nom or "").strip()
        if not q:
            return {"erreur": "Veuillez indiquer un identifiant (ex: IPES-LIT-081) ou un nom d'IPES."}

        # 1. Recherche exacte par ID (et rejet direct si le format ressemble à un ID IPES inexistant)
        if q.upper() in self.ipes_by_id:
            return self.ipes_by_id[q.upper()]
        if re.fullmatch(r"IPES-[A-Z]{2,5}-\d+", q.upper()):
            return {"erreur": f"Aucun IPES trouvé avec l'identifiant '{q.upper()}'."}

        # 2. Recherche par sigle exact
        qn = normalize_text(q)
        exact_sigle = [ip for ip in self.ipes_list if ip["sigle"] and normalize_text(ip["sigle"]) == qn]
        if len(exact_sigle) == 1:
            return exact_sigle[0]

        generic_words = {
            "ecole", "institut", "superieur", "superieure", "universitaire", "universite",
            "higher", "institute", "school", "college", "university", "academy", "centre",
            "center", "cameroun", "cameroon", "prive", "privee", "private", "ipes",
        }
        q_toks = tokenize(q, remove_stopwords=True)
        distinctive_toks = [t for t in q_toks if t not in generic_words]

        scored = []
        for ip in self.ipes_list:
            dn = normalize_text(ip["denomination"] + " " + ip["sigle"])
            dn_toks = set(tokenize(dn, remove_stopwords=False))
            if len(qn) >= 3 and qn in dn:
                scored.append((10.0 + len(qn) / max(1, len(dn)), ip))
            elif q_toks:
                def _match_tok(t: str, _dn_toks: set[str] = dn_toks, _dn: str = dn) -> bool:
                    return (t in _dn_toks) if len(t) <= 3 else (t in _dn)

                hits = sum(1 for t in q_toks if _match_tok(t))
                ratio = hits / len(q_toks)
                has_distinctive = not distinctive_toks or any(_match_tok(t) for t in distinctive_toks)
                if hits > 0 and ratio >= 0.5 and has_distinctive:
                    scored.append((ratio, ip))

        if not scored:
            return {"erreur": f"Aucun IPES trouvé correspondant à '{q}'."}

        scored.sort(key=lambda kv: -kv[0])
        best_score, best_ip = scored[0]
        if len(scored) > 1 and best_score < 2.0:
            return {
                "correspondance_principale": best_ip,
                "autres_candidats": [
                    {"id": ip["id"], "denomination": ip["denomination"], "ville": ip["ville"], "region": ip["region"]}
                    for _, ip in scored[1:5]
                ],
            }
        return best_ip

    # ---------------------------------------------------------
    # OUTIL 3 : Recherche exacte par spécialité (2 016 spécialités)
    # ---------------------------------------------------------
    def find_schools_by_specialty(
        self,
        specialite: str,
        region: str = "",
        ville: str = "",
        diplome: str = "",
        limit: int = 15,
    ) -> dict[str, Any]:
        limit = _safe_int(limit, default=15, min_val=1, max_val=30)
        sp_n = normalize_text(specialite).strip()
        if not sp_n:
            return {
                "specialite_recherchee": specialite,
                "specialites_correspondantes": [],
                "total_etablissements": 0,
                "resultats": [],
                "erreur": "Veuillez indiquer une spécialité à rechercher.",
            }
        sp_toks = tokenize(specialite)
        reg_n = normalize_text(region)
        vil_n = normalize_text(ville)
        dip_n = normalize_text(diplome)

        matched_specs: list[str] = []
        schools_map: dict[tuple[str, str], dict[str, Any]] = {}

        for spec_name, entries in self.by_specialty.items():
            sn = normalize_text(spec_name)
            if sp_n in sn or (sp_toks and all(t in sn for t in sp_toks)):
                matched_specs.append(spec_name)
                for e in entries:
                    if reg_n and not region_matches(region, e["region"]):
                        continue
                    if vil_n and vil_n not in normalize_text(e["ville"]):
                        continue
                    if dip_n and not any(dip_n in normalize_text(d) for d in e["diplomes"]):
                        continue
                    key = (e["ipes_id"], ",".join(e["diplomes"]))
                    if key not in schools_map:
                        ip = self.ipes_by_id.get(e["ipes_id"], {})
                        schools_map[key] = {
                            "id": e["ipes_id"],
                            "denomination": e["denomination"],
                            "sigle": e["sigle"],
                            "ville": e["ville"],
                            "region": e["region"],
                            "diplomes": e["diplomes"],
                            "specialite_trouvee": spec_name,
                            "filiere": e["filiere"],
                            "options": e["options"],
                            "telephones": ip.get("contacts", {}).get("telephones", []),
                        }

        all_schools = sorted(schools_map.values(), key=lambda x: (x["region"], x["ville"], x["denomination"]))
        return {
            "specialite_recherchee": specialite,
            "specialites_correspondantes": matched_specs[:15],
            "total_etablissements": len(all_schools),
            "resultats": all_schools[:limit],
        }

    # ---------------------------------------------------------
    # OUTIL 4 : Recherche sémantique / RAG Hybride (chunks IPES + textes de loi)
    # ---------------------------------------------------------
    def search_knowledge_base(
        self,
        query: str,
        doc_type: str = "",
        region: str = "",
        ville: str = "",
        diplome: str = "",
        top_k: int = 6,
    ) -> dict[str, Any]:
        top_k = _safe_int(top_k, default=6, min_val=1, max_val=12)
        hits = self.retriever.search(
            query=query,
            top_k=top_k,
            doc_type=doc_type or None,
            region=region or None,
            ville=ville or None,
            diplome=diplome or None,
        )
        return {
            "query": query,
            "nb_resultats": len(hits),
            "passages": [
                {
                    "chunk_id": h["chunk_id"],
                    "doc_type": h["doc_type"],
                    "title": h["title"],
                    "score": h["score"],
                    "text": h["text"],
                    "pages": h["metadata"].get("pages") or ([h["metadata"]["page"]] if "page" in h["metadata"] else []),
                }
                for h in hits
            ],
        }

    # ---------------------------------------------------------
    # OUTIL 5 : Statistiques officielles
    # ---------------------------------------------------------
    def get_ipes_statistics(self, region: str = "") -> dict[str, Any]:
        if region and str(region).strip():
            for reg_name, cities in self.by_region_city.items():
                if region_matches(region, reg_name):
                    city_counts = {c: len(lst) for c, lst in sorted(cities.items(), key=lambda kv: -len(kv[1]))}
                    return {
                        "region": reg_name,
                        "total_ipes": sum(city_counts.values()),
                        "repartition_par_ville": city_counts,
                    }
            return {
                "erreur": f"Région inconnue : '{region}'.",
                "regions_disponibles": sorted(self.by_region_city.keys()),
            }
        return self.summary_stats

    # ---------------------------------------------------------
    # Dispatcher générique pour Tool-Calling LLM
    # ---------------------------------------------------------
    def execute_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        dispatch = {
            "search_ipes": self.search_ipes,
            "get_ipes_details": self.get_ipes_details,
            "find_schools_by_specialty": self.find_schools_by_specialty,
            "search_knowledge_base": self.search_knowledge_base,
            "get_ipes_statistics": self.get_ipes_statistics,
        }
        fn = dispatch.get(name)
        if not fn:
            return {"erreur": f"Outil inconnu : {name}"}
        try:
            # Filtre les clés inattendues que le LLM pourrait halluciner
            import inspect
            sig = inspect.signature(fn)
            clean_args = {k: v for k, v in (arguments or {}).items() if k in sig.parameters and v is not None}
            return fn(**clean_args)
        except Exception as exc:
            return {"erreur": f"Erreur lors de l'exécution de {name} : {exc}"}

    # Définitions JSON Schema (format OpenAI & adaptable Gemini)
    @staticmethod
    def get_tool_schemas() -> list[dict[str, Any]]:
        return [
            {
                "name": "search_ipes",
                "description": (
                    "Recherche multicritères parmi les 413 IPES autorisés au Cameroun (MINESUP 2022). "
                    "Idéal pour trouver des écoles par ville, région, diplôme (BTS, HND, Licence Professionnelle, "
                    "Master Professionnel, Bachelor, Cycle Ingénieur, CPGE...), domaine, langue ou mot-clé."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "mot_cle": {"type": "string", "description": "Mot-clé libre (filière, spécialité, métier ou nom d'école)."},
                        "region": {"type": "string", "description": "Région du Cameroun (ex: Centre, Littoral, Ouest, Nord-Ouest, Sud-Ouest, Est, Sud, Nord, Extrême-Nord, Adamaoua)."},
                        "ville": {"type": "string", "description": "Ville (ex: Yaoundé, Douala, Bafoussam, Bamenda, Buea, Limbé, Dschang, Bertoua, Garoua, Maroua, Ngaoundéré, Kribi, Ebolowa)."},
                        "diplome": {"type": "string", "description": "Type de diplôme (ex: BTS, HND, Licence Professionnelle, Master Professionnel, Bachelor, Cycle Ingénieur, Classes Préparatoires)."},
                        "domaine": {"type": "string", "description": "Grand domaine (ex: Informatique, Santé, Gestion, Génie Civil, Agriculture, Droit, Tourisme, Communication, Éducation)."},
                        "langue": {"type": "string", "description": "Langue d'enseignement : francais, anglais ou bilingue."},
                        "limit": {"type": "integer", "description": "Nombre max d'établissements à retourner (défaut 10, max 25)."},
                    },
                },
            },
            {
                "name": "find_schools_by_specialty",
                "description": (
                    "Recherche exacte dans l'index des 2 016 spécialités officielles (ex: 'Génie Logiciel', 'Sage-femme', "
                    "'Sciences Infirmières', 'Nursing', 'Comptabilité', 'Douane et Transit', 'Bâtiment', 'Production Animale') "
                    "pour obtenir la liste précise des IPES qui proposent cette spécialité."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "specialite": {"type": "string", "description": "Nom ou extrait de la spécialité recherchée."},
                        "region": {"type": "string", "description": "Filtre optionnel par région."},
                        "ville": {"type": "string", "description": "Filtre optionnel par ville."},
                        "diplome": {"type": "string", "description": "Filtre optionnel par diplôme (BTS, HND, Licence, Master...)."},
                        "limit": {"type": "integer", "description": "Nombre max de résultats (défaut 15)."},
                    },
                    "required": ["specialite"],
                },
            },
            {
                "name": "get_ipes_details",
                "description": (
                    "Récupère la fiche complète et exhaustive d'un IPES précis (contacts, promoteur, quartier, "
                    "arrêtés MINESUP de création/ouverture, toutes les facultés, diplômes, tutelles, filières et spécialités)."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "ipes_id_ou_nom": {"type": "string", "description": "Identifiant (ex: IPES-LIT-081), sigle (ex: IUC, IUSTY, SIANTOU, SUP DE CO) ou nom de l'établissement."},
                    },
                    "required": ["ipes_id_ou_nom"],
                },
            },
            {
                "name": "search_knowledge_base",
                "description": (
                    "Recherche sémantique vectorielle (ChromaDB + embeddings multilingues) fusionnée avec BM25+ dans toute la base "
                    "documentaire (fiches IPES, programmes, textes réglementaires MINESUP, frais de scolarité indicatifs en FCFA, "
                    "classements MINESUP Groupes BTS/HND, réformes CNESP 2023-2026, marché de l'emploi et salaires par métier au "
                    "Cameroun, comparatif des parcours post-Bac). À privilégier pour les questions sur les prix, salaires, métiers, "
                    "classements, parcours ou réglementations."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Question ou requête en langage naturel."},
                        "doc_type": {
                            "type": "string",
                            "description": (
                                "Filtre optionnel : ipes_profile, ipes_program, legal_text, statistics, ministry_info, "
                                "market_career (marché/salaires/parcours), tuition_and_rankings (prix/pensions/classements), "
                                "minesup_update (réformes 2023-2026)."
                            ),
                        },
                        "region": {"type": "string", "description": "Filtre optionnel par région."},
                        "ville": {"type": "string", "description": "Filtre optionnel par ville."},
                        "diplome": {"type": "string", "description": "Filtre optionnel par diplôme."},
                        "top_k": {"type": "integer", "description": "Nombre de passages à retourner (défaut 6)."},
                    },
                    "required": ["query"],
                },
            },
            {
                "name": "get_ipes_statistics",
                "description": (
                    "Retourne les statistiques officielles exactes du répertoire MINESUP 2022 : nombre d'IPES au total, "
                    "par région, par ville, par diplôme, par domaine et par langue."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "region": {"type": "string", "description": "Optionnel : nom d'une région pour obtenir sa répartition par ville."},
                    },
                },
            },
        ]

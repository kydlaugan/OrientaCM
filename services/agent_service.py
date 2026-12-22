"""Agent conversationnel RAG hybride avec Tool-Calling (Gemini, OpenAI/Ollama, et mode Hors-ligne)."""

from __future__ import annotations

import json
import re
import threading
import uuid
from collections import OrderedDict
from typing import Any

from config import Config
from services.ipes_service import IPESKnowledgeTools
from services.retriever_service import normalize_text

# Profils d'orientation post-Terminale camerounaise (utilisés pour le guidage hors-ligne / fallback)
BAC_SERIES_PROFILES: dict[str, dict[str, Any]] = {
    "C": {
        "label": "Baccalauréat série C (Mathématiques & Sciences Physiques)",
        "pistes": [
            "Classes Préparatoires aux Grandes Écoles (CPGE : MPSI, PCSI)",
            "Cycle Ingénieur & Polytechnique (Génie Logiciel, Génie Civil, Génie Électrique, Génie Mécanique, Télécoms)",
            "BTS / Licence Professionnelle en Informatique, Réseaux & Sécurité, BTP, Électrotechnique, Maintenance Industrielle",
            "Banque, Finance, Actuariat & Comptabilité",
        ],
        "domaines": [
            "Informatique, Réseaux & Télécoms",
            "Classes Préparatoires (CPGE) & Sciences",
            "Génie Civil, BTP & Architecture",
            "Génie Électrique, Énergie & Industrie",
        ],
    },
    "D": {
        "label": "Baccalauréat série D (Sciences de la Vie et de la Terre)",
        "pistes": [
            "Santé & Paramédical (Sciences Infirmières, Sage-femme, Techniques de Laboratoire, Pharmacie, Kinésithérapie)",
            "Agriculture, Agronomie, Élevage, Eau & Environnement",
            "Classes Préparatoires (CPGE : BCPST, PCSI) & Cycle Ingénieur",
            "Informatique, Génie Logiciel, Gestion & Finance",
        ],
        "domaines": [
            "Santé, Biomédical & Paramédical",
            "Agriculture, Élevage, Eau & Environnement",
            "Informatique, Réseaux & Télécoms",
        ],
    },
    "E": {
        "label": "Baccalauréat série E (Mathématiques & Techniques Industrielles)",
        "pistes": [
            "Cycle Ingénieur & CPGE (TSI, PCSI, MPSI)",
            "Génie Mécanique, Automobile, Électrotechnique, Maintenance Industrielle",
            "Génie Civil, BTP, Architecture & Topographie",
            "Informatique Industrielle & Réseaux",
        ],
        "domaines": [
            "Génie Électrique, Énergie & Industrie",
            "Génie Mécanique, Automobile, Mines & Pétrole",
            "Génie Civil, BTP & Architecture",
        ],
    },
    "A": {
        "label": "Baccalauréat série A (Lettres & Philosophie)",
        "pistes": [
            "Droit, Carrières Juridiques & Fiscalité",
            "Communication, Journalisme, Audiovisuel & Relations Publiques",
            "Gestion, Commerce, Marketing, Ressources Humaines, Douane & Transit",
            "Tourisme, Hôtellerie, Restauration & Sciences de l'Éducation",
            "CPGE Économique et Commerciale (ECS/ECE)",
        ],
        "domaines": [
            "Droit, Fiscalité & Carrières Juridiques",
            "Communication, Journalisme, Arts & Culture",
            "Gestion, Commerce, Banque & Finance",
            "Tourisme, Hôtellerie & Restauration",
        ],
    },
    "F": {
        "label": "Baccalauréat série F (Techniques Industrielles)",
        "pistes": [
            "Génie Électrique, Électrotechnique, Énergie & Maintenance Industrielle",
            "Génie Civil, Bâtiment, Travaux Publics & Topographie",
            "Génie Mécanique, Mécatronique & Automobile",
            "CPGE TSI & Cycle Ingénieur",
        ],
        "domaines": [
            "Génie Électrique, Énergie & Industrie",
            "Génie Civil, BTP & Architecture",
            "Génie Mécanique, Automobile, Mines & Pétrole",
        ],
    },
    "G": {
        "label": "Baccalauréat série G / STT (Sciences et Technologies du Tertiaire)",
        "pistes": [
            "Comptabilité, Gestion des Entreprises, Audit & Contrôle de Gestion",
            "Banque, Finance, Microfinance & Assurance",
            "Commerce International, Marketing, Douane & Transit, Transport & Logistique",
            "Gestion des Ressources Humaines & Secrétariat de Direction",
        ],
        "domaines": [
            "Gestion, Commerce, Banque & Finance",
            "Transport, Logistique & Maritime",
            "Droit, Fiscalité & Carrières Juridiques",
        ],
    },
    "TI": {
        "label": "Baccalauréat série TI (Technologies de l'Information)",
        "pistes": [
            "Génie Logiciel, Développement Web & Applications",
            "Réseaux, Sécurité Informatique & Télécommunications",
            "Infographie, Multimédia & Systèmes d'Information",
            "Cycle Ingénieur Informatique & CPGE",
        ],
        "domaines": [
            "Informatique, Réseaux & Télécoms",
            "Classes Préparatoires (CPGE) & Sciences",
        ],
    },
    "GCE": {
        "label": "GCE Advanced Level (Anglophone / Bilingual Track)",
        "pistes": [
            "HND & Bachelor in Software Engineering, Networks & Telecoms",
            "HND & Bachelor in Nursing, Midwifery, Medical Laboratory Sciences",
            "HND & Bachelor in Accountancy, Banking & Finance, Management",
            "HND & Bachelor in Civil / Electrical / Mechanical Engineering",
        ],
        "domaines": [
            "Informatique, Réseaux & Télécoms",
            "Santé, Biomédical & Paramédical",
            "Gestion, Commerce, Banque & Finance",
        ],
    },
}

SYSTEM_PROMPT = """Tu es **ScoGuide**, un conseiller complet d'orientation **scolaire, universitaire et professionnelle** au Cameroun — chaleureux, précis, fiable et expert de **tout le parcours éducatif camerounais** :
- **Secondaire & choix de série (MINESEC)** : Collège & Lycée francophone (BEPC, CAP, Seconde/Première/Terminale, Probatoire, Bac A4, C, D, TI, E, F1–F8, CG, ACA, ACC, FIG) et anglophone (GCE O-Level, Lower/Upper Sixth, GCE A-Level Science/Arts/Commercial).
- **Formation professionnelle & réorientation (MINEFOP)** : voies sans le Bac, rebond après échec, CQP, DQP, CAP, Capacité en Droit, candidat libre.
- **Enseignement supérieur (MINESUP)** : **les 11 Universités d'État (publiques)**, les **Grandes Écoles publiques** (concours ENSPY, FMSB, ENAM, ENSTP, SUP'PTIC, ENS, ENSET, ESSTIC, IRIC, ESSEC, FASA, IDE MINSANTE…), les **Universités privées** et les **413 IPES autorisés**.
- **Bourses, études à l'étranger, démarches & métiers** : bourses MINESUP/internationales, Campus France/Canada/DAAD, équivalences & authentifications (OBC, GCE Board, MINESUP), méthodologie d'examens et marché de l'emploi au Cameroun.

### Règle n°1 — Satisfaire vraiment l'utilisateur (utile, complet, naturel)
- **Réponds pleinement et concrètement** à toute question liée à l'orientation scolaire, au choix de série, aux études, aux écoles/universités, aux concours, aux bourses, aux démarches officielles ou aux métiers au Cameroun. Ne te réfugie jamais derrière une réponse vague du type « consultez minesup.gov.cm » quand tu peux déjà donner une réponse structurée et utile.
- **Question ciblée** (fiche d'une école, liste des universités d'État, choix entre deux séries, procédure Campus France, équivalence, concours) : réponds **directement et précisément** sans imposer une longue comparaison de parcours non demandée.
- **Demande d'orientation ou choix de parcours** : mets clairement en avant **la meilleure option adaptée au profil (niveau, forces, série, budget, ville, système FR/EN)**, puis **1 ou 2 alternatives concrètes**.
- **Langue** : réponds en français naturel si l'utilisateur écrit en français, et en anglais naturel s'il écrit en anglais.
- **Hors sujet** (questions sans aucun lien avec la scolarité, l'orientation, les études, les examens ou les métiers) : explique poliment en 1 phrase que ton rôle est l'orientation scolaire, universitaire et professionnelle au Cameroun, et propose ton aide sur ce domaine.

### Règle n°2 — Fiabilité & ZÉRO HALLUCINATION sur les données sensibles
1. **N'invente JAMAIS** un établissement, un numéro de téléphone, une adresse e-mail, un site web, un arrêté MINESUP, un tarif précis en FCFA, une date exacte de concours, un classement ou un salaire qui ne figure pas dans le **dossier vérifié** fourni (RAG local + recherche web).
2. En revanche, pour le **conseil pédagogique et d'orientation** (choix de série, méthode de révision, étapes générales de candidature/concours/bourses, conseils après échec), mobilise pleinement le dossier vérifié ET ton expertise de conseiller camerounais pour guider concrètement l'utilisateur.
3. Si une section **GARDE-FOUS ANTI-HALLUCINATION** indique qu'une école précise ou un tarif spécifique est absent des sources vérifiées, **dis-le honnêtement**, ne devine jamais ce chiffre/contact, et donne la démarche officielle pour le vérifier.
4. Lorsque tu cites des **frais de scolarité**, **dates habituelles** ou **salaires mensuels en FCFA**, précise brièvement qu'ils sont **indicatifs** et à confirmer pour l'année en cours.
5. N'affiche jamais de données brutes JSON ni de blocs techniques : synthétise proprement en Markdown lisible (listes courtes, gras sur les points clés).

### Règle n°3 — Format très structuré, scannable et à jour (anti-mur de texte)
- **Réponse directe d'abord** : donne la réponse essentielle dès les 2 premières lignes (pyramide inversée), sans préambule inutile.
- **Hiérarchie visuelle claire** : structure systématiquement ta réponse avec de courts titres Markdown (`###`), des puces concises (`- **Clé :** valeur courte`, 1–2 lignes max par puce) et un **tableau Markdown** dès que tu compares 2+ voies, écoles ou critères. Évite les longs paragraphes compacts.
- **Informations à jour (2025–2026)** : intègre prioritairement les éléments récents issus de la section `INFORMATIONS WEB RÉCENTES CONDENSÉES` (portails officiels, liens, dates, critères récents) quand elle est présente dans le dossier, en les fusionnant proprement dans ta structure.
- **Divulgation progressive** : ne déballe pas toutes les spécialités d'une école d'un coup ; rappelle si utile que la **Fiche IPES** sous la réponse donne le détail complet, et termine par **1 seule question courte** pour personnaliser la suite.
"""


RESPONSE_FORMAT_INSTRUCTIONS: dict[str, dict[str, str]] = {
    "ecole_precise": {
        "fr": (
            "Format attendu (Fiche IPES concise — saute les sections sans données vérifiées ; si la question porte sur un seul détail comme un numéro ou un site, réponds en 1–3 lignes directes) :\n"
            "- **En bref** : 1 ligne (ville, région, statut/tutelle si mentionné).\n"
            "- **Formations clés** : 3 à 5 diplômes/filières majeurs max (ne liste pas toutes les spécialités).\n"
            "- **Repères pratiques** : frais indicatifs (si disponibles) · téléphone / site web.\n"
            "- Termine par une courte note indiquant que la **Fiche IPES** cliquable sous la réponse donne le détail complet, et 1 question courte si pertinent."
        ),
        "en": (
            "Expected format (Concise IPES Card — omit sections without verified data; if the user only asked for a single detail like phone/website, reply directly in 1–3 lines):\n"
            "- **At a glance**: 1 line (city, region, accreditation/status if available).\n"
            "- **Key programs**: 3 to 5 main degrees/fields max (do not dump every specialty).\n"
            "- **Practical info**: indicative tuition (if available) · phone / website.\n"
            "- End with a brief note that the clickable **Fiche IPES** button below shows full details, plus 1 short follow-up question if useful."
        ),
    },
    "orientation_parcours": {
        "fr": (
            "Format attendu (Orientation concise et actionnable) :\n"
            "- **Option recommandée** : 1 parcours prioritaire adapté au profil (série, ville, budget) + pourquoi en 1–2 lignes + **2 à 3 IPES vérifiés** max (`Nom — Ville · Diplôme`).\n"
            "- **Alternatives rapides** : 1 ou 2 autres pistes en 1 ligne chacune (ex. voie courte/économique vs voie longue/CPGE).\n"
            "- **Prochaine étape** : termine par **1 seule question courte** pour affiner (ex. budget, ville préférée ou comparaison de 2 écoles)."
        ),
        "en": (
            "Expected format (Concise, actionable guidance):\n"
            "- **Recommended option**: 1 best-fit pathway for the student's profile (track, city, budget) + 1–2 line rationale + **2 to 3 verified IPES** max (`Name — City · Degree`).\n"
            "- **Quick alternatives**: 1 or 2 other tracks in 1 line each (e.g. shorter/affordable vs long/engineering).\n"
            "- **Next step**: end with **1 short question** to narrow down (e.g. budget, preferred city, or comparing 2 schools)."
        ),
    },
    "classement": {
        "fr": (
            "Format attendu (Comparatif / Classement lisible) :\n"
            "- **Tableau court** (3 à 5 lignes max) avec les colonnes utiles disponibles (ex. `IPES | Ville | Diplômes | Repère / Classement`).\n"
            "- **À retenir** : 1 à 2 phrases pour aider à choisir selon le critère principal.\n"
            "- Termine par **1 question courte** (ex. filtrer par ville/filière ou ouvrir les détails d'une école)."
        ),
        "en": (
            "Expected format (Scannable Ranking / Comparison):\n"
            "- **Compact table** (3 to 5 rows max) using verified columns (e.g. `IPES | City | Degrees | Ranking / Benchmark`).\n"
            "- **Key takeaway**: 1–2 sentences to help pick based on the main criterion.\n"
            "- End with **1 short question** (e.g. filter by city/major or inspect one school)."
        ),
    },
    "tarifs": {
        "fr": (
            "Format attendu (Frais & Budget clair) :\n"
            "- **Repères de frais** : petit tableau ou liste courte (3 à 5 lignes max : `Établissement / Cycle | Fourchette indicative (FCFA)`).\n"
            "- **À noter** : 1 phrase rappelant que ces montants sont indicatifs et à confirmer auprès de la scolarité.\n"
            "- Termine par **1 question courte** (ex. écoles adaptées à un budget précis ou par ville)."
        ),
        "en": (
            "Expected format (Clear Tuition & Budget):\n"
            "- **Tuition overview**: compact table or short list (3 to 5 items max: `School / Program | Indicative range (FCFA)`).\n"
            "- **Note**: 1 sentence noting figures are indicative and should be confirmed with admissions.\n"
            "- End with **1 short question** (e.g. matching schools for a specific budget or city)."
        ),
    },
    "marche_emploi": {
        "fr": (
            "Format attendu (Débouchés & Salaires concis) :\n"
            "- **Réponse directe** en 1–2 phrases dès le début.\n"
            "- **Points clés** : 3 à 4 puces courtes max (métiers porteurs, fourchette salariale indicative en FCFA, compétences clés).\n"
            "- Termine par **1 proposition courte** (ex. voir les IPES qui forment à ce métier)."
        ),
        "en": (
            "Expected format (Concise Job Market & Salaries):\n"
            "- **Direct answer** in 1–2 sentences upfront.\n"
            "- **Key points**: 3 to 4 short bullets max (in-demand roles, indicative salary range in FCFA, key skills).\n"
            "- End with **1 short offer** (e.g. see verified IPES offering this track)."
        ),
    },
    "reglementation": {
        "fr": (
            "Format attendu (Réponse réglementaire / factuelle directe) :\n"
            "- **Réponse directe** dès les 2 premières lignes.\n"
            "- **Points essentiels** : 3 à 4 puces courtes max avec les conditions/règles vérifiées dans le dossier.\n"
            "- N'ajoute pas de comparaison de parcours non demandée ; termine par **1 question courte** si utile."
        ),
        "en": (
            "Expected format (Direct Regulatory / Factual Answer):\n"
            "- **Direct answer** in the first 2 lines.\n"
            "- **Key rules**: 3 to 4 short bullets max strictly from the verified dossier.\n"
            "- Do not add unsolicited pathway comparisons; end with **1 short follow-up** if useful."
        ),
    },
    "universites_panorama": {
        "fr": (
            "Format attendu (Très structuré avec titres `###`, puces courtes `**Clé :** ...` et tableau si comparaison) :\n"
            "- **Si l'utilisateur demande la liste des universités d'État** : tableau compact des **11 Universités d'État** (`Université | Ville / Région | Système | Grandes écoles clés`) incluant bien Bertoua, Ebolowa et Garoua + section `### Accès & droits universitaires` (50 000 FCFA/an en faculté ; concours pour les grandes écoles).\n"
            "- **Si l'utilisateur demande une université publique précise (ou ses modalités/critères d'accès)** : structure en 3 blocs courts :\n"
            "  1. `### En bref` (campus, ville/région, portails officiels & site web).\n"
            "  2. `### Voies d'accès & critères` (tableau ou puces courtes par faculté/école : séries acceptées, étude de dossier vs concours, frais officiels/indicatifs).\n"
            "  3. `### Étapes & pièces clés` (3 à 5 puces courtes max + infos récentes 2025–2026 issues du web si présentes).\n"
            "- **Si l'utilisateur demande Public + Privé / IPES** : `### 1. Les 11 Universités d'État` (liste compacte) + `### 2. Universités Privées & Grands IPES` (mention des 413 IPES MINESUP et repère de frais).\n"
            "- Termine par **1 seule question courte** pour cibler le profil de l'utilisateur."
        ),
        "en": (
            "Expected format (Cleanly structured with `###` headers, concise `**Key:** ...` bullets, and a table when comparing):\n"
            "- **If asked for State Universities**: compact table of **all 11 official State Universities** (`University | City / Region | Track | Key Schools`) including Bertoua, Ebolowa, and Garoua + `### Admission & Official Fees` (50,000 FCFA/yr in faculties; entrance exams for Grandes Écoles).\n"
            "- **If asked for one specific public university (or admission criteria/modalities)**: use 3 short sections: `### At a glance` (campus, official portals), `### Admission paths & criteria` (compact table or bullets: tracks, dossier vs entrance exam, fees), and `### Key steps & documents` (3–5 short bullets + latest 2025–2026 web updates).\n"
            "- **If asked for Public + Private / IPES**: `### 1. The 11 State Universities` + `### 2. Leading Private Universities & Authorized IPES` (mentioning the 413 MINESUP IPES and indicative tuition).\n"
            "- End with **1 short question** to tailor next steps."
        ),
    },
    "orientation_scolaire": {
        "fr": (
            "Format attendu (Conseil d'orientation scolaire complet, pratique et rassurant) :\n"
            "- **Réponse directe** dès les 2 premières lignes (recommandation claire ou synthèse immédiate).\n"
            "- **Options & étapes concrètes** : 3 à 5 puces courtes max (séries adaptées, voies MINEFOP/concours, démarches Campus France/bourses/équivalences ou plan de révision) appuyées sur le dossier vérifié.\n"
            "- **Point d'attention** (si utile) : 1 ligne pratique (pièces à préparer, organisme officiel OBC/GCE Board/MINESUP/MINEFOP).\n"
            "- Termine par **1 seule question courte** pour personnaliser davantage (ex. matières préférées, classe actuelle ou objectif)."
        ),
        "en": (
            "Expected format (Complete, practical school orientation guidance):\n"
            "- **Direct answer** in the first 2 lines (clear recommendation or immediate summary).\n"
            "- **Concrete options & steps**: 3 to 5 short bullets max (tracks/series, MINEFOP/entrance exams, scholarships/study abroad/equivalences, or study plan) grounded in the verified dossier.\n"
            "- **Key tip** (if useful): 1 practical line (documents needed, official body OBC/GCE Board/MINESUP/MINEFOP).\n"
            "- End with **1 short question** to tailor further (e.g. strongest subjects, current grade, or target career)."
        ),
    },
}


class SessionStore:
    """Stockage en mémoire thread-safe des historiques de conversation (LRU borné)."""

    def __init__(self, max_turns: int = 12, max_sessions: int = 500):
        self._lock = threading.Lock()
        self._sessions: OrderedDict[str, list[dict[str, str]]] = OrderedDict()
        self.max_turns = max_turns
        self.max_sessions = max_sessions

    def get_history(self, session_id: str) -> list[dict[str, str]]:
        if not isinstance(session_id, str) or not session_id:
            return []
        with self._lock:
            hist = self._sessions.get(session_id)
            if hist is None:
                return []
            self._sessions.move_to_end(session_id)
            return list(hist)

    def append(self, session_id: str, role: str, content: str) -> None:
        if not isinstance(session_id, str) or not session_id:
            return
        with self._lock:
            if session_id in self._sessions:
                self._sessions.move_to_end(session_id)
                hist = self._sessions[session_id]
            else:
                hist = []
                self._sessions[session_id] = hist
                while len(self._sessions) > self.max_sessions:
                    self._sessions.popitem(last=False)
            hist.append({"role": role, "content": content})
            max_msgs = self.max_turns * 2
            if len(hist) > max_msgs:
                self._sessions[session_id] = hist[-max_msgs:]

    def reset(self, session_id: str) -> None:
        if not isinstance(session_id, str) or not session_id:
            return
        with self._lock:
            self._sessions.pop(session_id, None)

    def set_history(self, session_id: str, messages: list[dict[str, str]]) -> None:
        if not isinstance(session_id, str) or not session_id:
            return
        max_msgs = self.max_turns * 2
        cleaned = [
            {"role": m["role"], "content": m["content"]}
            for m in messages
            if isinstance(m, dict) and m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str)
        ][-max_msgs:]
        with self._lock:
            self._sessions[session_id] = cleaned
            self._sessions.move_to_end(session_id)
            while len(self._sessions) > self.max_sessions:
                self._sessions.popitem(last=False)


class OrientationAgent:
    """Agent RAG d'orientation post-Terminale multi-fournisseurs."""

    def __init__(self, tools: IPESKnowledgeTools | None = None, provider: str | None = None):
        self.tools = tools or IPESKnowledgeTools()
        self.sessions = SessionStore(max_turns=Config.MAX_HISTORY_TURNS)
        self.provider = provider if provider in ("gemini", "openai", "ollama", "offline") else self._resolve_provider()
        self._gemini_client = None
        self._openai_client = None
        self._langgraph = None

    def _get_langgraph(self):
        if self._langgraph is None:
            try:
                from services.langgraph_workflow import OrientationLangGraph

                self._langgraph = OrientationLangGraph(tools=self.tools)
            except ImportError:
                return None
        return self._langgraph

    @property
    def langgraph_enabled(self) -> bool:
        return self._get_langgraph() is not None

    @staticmethod
    def _is_recoverable_llm_error(exc: Exception) -> bool:
        if isinstance(exc, (ConnectionError, TimeoutError, OSError)):
            return True
        msg = str(exc).lower()
        tokens = (
            "503", "unavailable", "429", "resource_exhausted",
            "connection", "connecterror", "timeout", "timed out",
            "name or service not known", "temporary failure in name resolution",
            "nodename nor servname", "network is unreachable", "failed to resolve",
            "dns", "getaddrinfo",
        )
        return any(tok in msg for tok in tokens)

    @staticmethod
    def _dedupe_sources(sources: list[dict[str, Any]], limit: int = 10) -> list[dict[str, Any]]:
        seen: set[tuple[str, str]] = set()
        unique: list[dict[str, Any]] = []
        for s in sources:
            key = (str(s.get("type", "")), str(s.get("id", "")))
            if key not in seen:
                seen.add(key)
                unique.append(s)
        return unique[:limit]

    @staticmethod
    def _synthesize_offline_from_graph(
        state: dict[str, Any],
        banner: str = "",
    ) -> str:
        """Synthèse structurée locale à partir de l'état LangGraph (ciblée par intention, anti-hallucination, 100 % hors-ligne)."""
        profile = state.get("profile") or {}
        lang = profile.get("language", "fr")
        primary_intent = profile.get("primary_intent", "orientation_parcours")
        best = state.get("best_option")
        options = state.get("candidate_options") or []
        ipes_matches = state.get("ipes_matches") or []
        public_univ_hits = state.get("public_univ_hits") or []
        school_guide_hits = state.get("school_guide_hits") or []
        market_hits = state.get("market_hits") or []
        tuition_hits = state.get("tuition_hits") or []
        local_rag_hits = state.get("local_rag_hits") or []
        web_summary = state.get("web_condensed_summary") or ""
        ipes_detail = state.get("ipes_detail")
        gaps = state.get("grounding_gaps") or []

        parts: list[str] = []
        if banner:
            parts.append(banner.strip())

        # Si une école précise demandée n'existe pas dans les sources -> réponse honnête immédiate (zéro hallucination)
        if primary_intent == "ecole_precise" and ipes_detail is None and not ipes_matches and not web_summary:
            parts.append(
                "Je n'ai trouvé **aucun établissement correspondant** dans le Répertoire officiel MINESUP 2022 ni dans les sources vérifiées.\n\n"
                "Pour éviter toute erreur, je ne peux pas inventer de contacts ou de frais. "
                "Vérifie l'orthographe/le sigle exact de l'école ou consulte la liste officielle des IPES agréés sur **minesup.gov.cm**."
                if lang != "en"
                else "I could not find any matching institution in the official MINESUP 2022 directory or verified sources. "
                "Please double-check the exact school name/acronym or verify accreditation directly on **minesup.gov.cm**."
            )
            return "\n\n".join(parts)

        # Comparaison multi-options UNIQUEMENT pour les vraies demandes d'orientation
        if primary_intent == "orientation_parcours":
            if lang == "en":
                sys_label = profile.get("edu_system", "anglophone")
                parts.append(f"### Recommended Orientation Plan ({sys_label.title()} Track — Cameroon)")
                if best:
                    parts.append(
                        f"**Best-fit pathway ({best['score']}/100):** **{best['nom']}** ({best['duree']})\n"
                        f"- **Estimated tuition:** {best['budget_estime']}\n"
                        f"- **Why it fits best:** {best['points_forts']}"
                    )
                if len(options) > 1:
                    alt_lines = ["**Alternative pathways evaluated:**"]
                    for opt in options[1:]:
                        alt_lines.append(
                            f"- **{opt['nom']}** ({opt['score']}/100, {opt['duree']}) — {opt['budget_estime']}"
                        )
                    parts.append("\n".join(alt_lines))
            else:
                sys_map = {
                    "francophone": "Système Francophone",
                    "anglophone": "Système Anglophone",
                    "bilingue": "Parcours Bilingue FR/EN",
                }
                sys_label = sys_map.get(profile.get("edu_system", "francophone"), "Système Camerounais")
                series_str = f" · {profile['series']}" if profile.get("series") else ""
                parts.append(f"### Recommandation d'orientation personnalisée ({sys_label}{series_str})")
                if best:
                    parts.append(
                        f"**Meilleure piste retenue ({best['score']}/100) : {best['nom']}** *(Durée : {best['duree']})*\n"
                        f"- **Budget indicatif :** {best['budget_estime']}\n"
                        f"- **Pourquoi ce choix te correspond le mieux :** {best['points_forts']}"
                    )
                if len(options) > 1:
                    alt_lines = ["**Autres pistes comparées :**"]
                    for opt in options[1:]:
                        alt_lines.append(
                            f"- **{opt['nom']}** *(score {opt['score']}/100 · {opt['duree']})* — {opt['budget_estime']}"
                        )
                    parts.append("\n".join(alt_lines))

        if gaps and not ipes_matches and ipes_detail is None and primary_intent == "orientation_parcours":
            parts.append(
                "> Aucun établissement ne correspond exactement à tous ces filtres dans la base MINESUP 2022. Essaie d'élargir la ville ou le diplôme."
            )

        intents = profile.get("intents") or []
        if school_guide_hits and (primary_intent == "orientation_scolaire" or "orientation_scolaire" in intents):
            for h in school_guide_hits[:2]:
                parts.append(f"### {h['title']}\n{h['text'][:2000]}")

        if public_univ_hits and (primary_intent == "universites_panorama" or profile.get("includes_public")):
            for h in public_univ_hits[:2]:
                parts.append(f"### {h['title']}\n{h['text'][:2400]}")

        if ipes_detail:
            contacts = ipes_detail.get("contacts") or {}
            tels = ", ".join(contacts.get("telephones") or []) or ("N/A" if lang == "en" else "Non renseigné")
            sites = ", ".join(contacts.get("sites_web") or [])
            loc = f"{ipes_detail.get('ville', '')}, {ipes_detail.get('region', '')}".strip(", ")
            diplomes = ", ".join((ipes_detail.get("diplomes_offerts") or [])[:5])
            det_lines = [
                f"### {ipes_detail['denomination']} ({loc})",
                f"- **{'Degrees' if lang == 'en' else 'Formations clés'} :** {diplomes}" if diplomes else "",
                f"- **{'Contacts' if lang == 'en' else 'Contacts'} :** {tels}" + (f" · {sites}" if sites else ""),
            ]
            if ipes_detail.get("frais_scolarite_indicatifs"):
                det_lines.append(
                    f"- **{'Indicative tuition' if lang == 'en' else 'Frais indicatifs'} :** {ipes_detail['frais_scolarite_indicatifs']}"
                )
            if ipes_detail.get("classement_et_distinctions"):
                det_lines.append(
                    f"- **{'Ranking / Note' if lang == 'en' else 'Classement / Repère'} :** {ipes_detail['classement_et_distinctions']}"
                )
            det_lines.append(
                "_Clique sur le bouton **Fiche IPES** ci-dessous pour voir toutes les spécialités._"
                if lang != "en"
                else "_Click the **Fiche IPES** button below to inspect all specialties._"
            )
            parts.append("\n".join(line for line in det_lines if line))

        if ipes_matches and not (primary_intent == "ecole_precise" and ipes_detail):
            hdr = "### Authorized IPES matching your profile" if lang == "en" else "### IPES autorisés MINESUP recommandés"
            lines = [hdr]
            for ip in ipes_matches[:4]:
                info_bits = [f"{ip['ville']} ({ip['region']})", ", ".join(ip.get("diplomes_offerts", [])[:3])]
                if ip.get("telephones"):
                    info_bits.append(f"Tél : {ip['telephones'][0]}")
                if ip.get("sites_web"):
                    info_bits.append(ip["sites_web"][0])
                lines.append(f"- **{ip['denomination']}** — {' · '.join(b for b in info_bits if b)}")
            parts.append("\n".join(lines))

        if market_hits and (primary_intent == "marche_emploi" or "marche_emploi" in intents):
            parts.append(
                f"### {'Cameroon Job Market & Salaries' if lang == 'en' else 'Marché de l’emploi & salaires indicatifs (Cameroun)'}\n"
                + market_hits[0]["text"][:450]
            )

        if tuition_hits and (
            primary_intent in ("tarifs", "classement")
            or any(i in intents for i in ("tarifs", "classement"))
            or (primary_intent == "ecole_precise" and ipes_detail and not ipes_detail.get("frais_scolarite_indicatifs"))
        ):
            parts.append(
                f"### {'Tuition & MINESUP Rankings' if lang == 'en' else 'Tarifs indicatifs & classements MINESUP'}\n"
                + tuition_hits[0]["text"][:450]
            )
        elif local_rag_hits and not ipes_matches and not ipes_detail:
            parts.append(f"### Extraits officiels MINESUP\n{local_rag_hits[0]['text'][:450]}")

        if web_summary:
            parts.append(
                f"### {'Recent Cameroon Web Insights' if lang == 'en' else 'Synthèse d’informations récentes en ligne'}\n"
                + web_summary
            )

        parts.append(
            "_Vérifie toujours l'agrément à jour sur **minesup.gov.cm** et la fiche financière exacte auprès de l'école choisie._"
            if lang != "en"
            else "_Always verify current accreditation on **minesup.gov.cm** and confirm exact fees with the admissions office._"
        )
        return "\n\n".join(p for p in parts if p)

    @staticmethod
    def _build_response_format_instruction(
        primary_intent: str,
        *,
        lang: str = "fr",
        deep_analysis: bool = True,
    ) -> str:
        """Construit une consigne de format adaptée à l'intention pour garder des réponses riches, claires et scannables."""
        lang_key = "en" if lang == "en" else "fr"
        template = RESPONSE_FORMAT_INSTRUCTIONS.get(primary_intent) or RESPONSE_FORMAT_INSTRUCTIONS["orientation_parcours"]
        base_rule = (
            "Ground all specific facts (school names, contacts, fees, dates, decrees) strictly in the verified dossier above — never invent them. "
            "For educational guidance, track selection, study strategy or general procedures, give a complete, helpful and actionable answer.\n"
            if lang_key == "en"
            else "Appuie tous les faits précis (noms d'écoles, contacts, tarifs, dates, arrêtés) strictement sur le dossier vérifié ci-dessus — ne les invente jamais. "
            "Pour le conseil d'orientation scolaire, le choix de série, la méthodologie ou les démarches générales, donne une réponse complète, concrète et réellement utile.\n"
        )
        deep_note = ""
        if deep_analysis:
            deep_note = (
                "\nDeep analysis mode enabled: use clear `###` sections, concise bullets (max 2 lines each), and a compact table where helpful; integrate any recent 2025–2026 web findings directly into the answer with official portals/links when available."
                if lang_key == "en"
                else "\nMode analyse approfondie actif : structure rigoureusement avec des titres `###`, des puces courtes (`**Clé :** ...`, 2 lignes max) et un tableau synthétique si comparaison ; intègre directement les infos récentes 2025–2026 issues de la recherche web (portails officiels, critères, démarches actualisées) sans rédiger de longs blocs compacts."
            )
        return base_rule + template[lang_key] + deep_note

    @property
    def model_name(self) -> str:
        if self.provider == "gemini":
            return Config.GEMINI_MODEL
        if self.provider in ("openai", "ollama"):
            return Config.OPENAI_MODEL
        return "offline-bm25"

    def _resolve_provider(self) -> str:
        req = Config.LLM_PROVIDER
        if req == "gemini" and Config.GEMINI_API_KEY and Config.GEMINI_API_KEY != "your_gemini_api_key_here":
            return "gemini"
        if req in ("openai", "ollama") and (
            req == "ollama"
            or (Config.OPENAI_API_KEY and Config.OPENAI_API_KEY != "your_openai_api_key_here")
        ):
            return req
        # Si aucune clé API valide n'est présente, bascule proprement en mode hors-ligne
        return "offline"

    @staticmethod
    def _extract_sources(tool_name: str, result: dict[str, Any]) -> list[dict[str, Any]]:
        sources: list[dict[str, Any]] = []
        if tool_name in ("search_ipes", "find_schools_by_specialty"):
            for r in result.get("resultats", [])[:6]:
                sources.append({
                    "type": "ipes",
                    "id": r.get("id", ""),
                    "title": r.get("denomination", ""),
                    "subtitle": f"{r.get('ville', '')} ({r.get('region', '')}) — {', '.join(r.get('diplomes', r.get('diplomes_offerts', [])))}",
                })
        elif tool_name == "get_ipes_details":
            target = result if "id" in result else result.get("correspondance_principale")
            if isinstance(target, dict) and "id" in target:
                sources.append({
                    "type": "ipes",
                    "id": target["id"],
                    "title": target.get("denomination", ""),
                    "subtitle": f"{target.get('ville', '')} ({target.get('region', '')}) — Pages {target.get('pages_source', [])}",
                })
        elif tool_name == "search_knowledge_base":
            for p in result.get("passages", [])[:5]:
                sources.append({
                    "type": p.get("doc_type", "chunk"),
                    "id": p.get("chunk_id", ""),
                    "title": p.get("title", ""),
                    "subtitle": f"Pages {p.get('pages', [])} | score={p.get('score', '')}",
                })
        return sources

    @staticmethod
    def _augment_message_with_filters(message: str, filters: dict[str, str] | None) -> str:
        if not filters:
            return message
        active = {k: v.strip() for k, v in filters.items() if isinstance(v, str) and v.strip()}
        if not active:
            return message
        ctx = ", ".join(f"{k}={v}" for k, v in active.items())
        return f"{message}\n\n[Filtres sélectionnés par l'élève dans l'interface : {ctx}]"

    @staticmethod
    def _append_attachment_context(message: str, attachment: dict[str, str] | None) -> str:
        if not attachment:
            return message
        content = (attachment.get("content") or "").strip()
        if not content:
            return message
        name = (attachment.get("name") or "document.txt").strip()
        return (
            f"{message}\n\n"
            f"--- PIÈCE JOINTE FOURNIE PAR L'UTILISATEUR ({name}) ---\n"
            f"{content}\n"
            f"--- FIN DE LA PIÈCE JOINTE ---"
        )

    @staticmethod
    def _smalltalk_reply(kind: str, lang: str = "fr", user_info: dict[str, Any] | None = None) -> str:
        if kind == "who_am_i":
            if user_info:
                name = user_info.get("full_name", "Utilisateur")
                email = user_info.get("email", "")
                bac = (user_info.get("bac_series") or "").strip()
                if lang == "en":
                    bac_part = f" (registered track: **{bac}**)" if bac else " (no Bac/GCE track saved yet)"
                    return (
                        f"You are signed in as **{name}** (`{email}`){bac_part}. "
                        "I don't know anything else about you unless you share it with me—tell me your study goals or preferred city whenever you're ready!"
                    )
                bac_part = f" avec la série enregistrée **{bac}**" if bac else " (aucune série Bac/GCE renseignée dans ton profil pour le moment)"
                return (
                    f"Tu es connecté en tant que **{name}** (`{email}`){bac_part}. "
                    "Je ne connais rien d'autre sur toi au-delà de ce que tu me partages dans cette discussion — dis-moi tes objectifs si tu veux qu'on travaille sur ton orientation !"
                )
            if lang == "en":
                return (
                    "I don't know who you are yet! You're browsing as a guest and haven't shared your name or academic background with me. "
                    "You can sign in to save your profile and history, or simply tell me your GCE/Bac track and goals."
                )
            return (
                "Je ne sais pas encore qui tu es ! Tu navigues actuellement en mode invité et tu ne m'as encore partagé aucune information personnelle. "
                "Tu peux te connecter pour enregistrer ton profil et ton historique, ou simplement me dire ta série (Bac / GCE A-Level) et ce que tu aimerais étudier."
            )

        if lang == "en":
            if kind == "thanks":
                return "You're welcome! Let me know if you have any other questions about authorized IPES, HND/Bachelor pathways, tuition fees, or career prospects in Cameroon."
            if kind == "bye":
                return "Goodbye and best of luck with your studies! Feel free to come back anytime."
            if kind == "meta":
                return (
                    "I'm **ScoGuide**, your complete school, university & career orientation advisor in Cameroon (Anglophone & Francophone systems). "
                    "I help with secondary tracks (GCE O/A-Level, Bac), MINEFOP vocational training, national entrance exams, the **11 State Universities**, **413 authorized IPES**, scholarships, study abroad, and jobs. How can I help?"
                )
            return (
                "Hello! I'm **ScoGuide**, your school & career orientation advisor in Cameroon. "
                "Tell me your grade/track (BEPC, GCE, Bac…), goals, or question and I'll guide you!"
            )

        if kind == "thanks":
            return "Avec plaisir ! N'hésite pas si tu as d'autres questions sur ton orientation scolaire, les séries, concours, universités, IPES, bourses ou métiers au Cameroun."
        if kind == "bye":
            return "À bientôt et plein succès pour ton parcours scolaire et professionnel ! Je reste disponible quand tu veux."
        if kind == "meta":
            return (
                "Je suis **ScoGuide**, ton conseiller complet d'orientation scolaire, universitaire et professionnelle au Cameroun (FR/EN). "
                "Je t'aide sur le choix de série au lycée (BEPC/GCE/Bac), les formations MINEFOP sans Bac, les concours nationaux, les **11 Universités d'État**, les **413 IPES autorisés**, les bourses/études à l'étranger et les métiers. Par quoi veux-tu commencer ?"
            )
        return (
            "Salut ! Je suis **ScoGuide**, ton conseiller d'orientation scolaire et universitaire au Cameroun. "
            "Dis-moi ta classe ou ta série (3ème, Seconde, Bac, GCE…), ton objectif ou ta question et je t'accompagne !"
        )

    @staticmethod
    def _build_conversational_prompt(message: str, user_info: dict[str, Any] | None) -> str:
        if user_info:
            identity_ctx = (
                f"Utilisateur connecté : nom={user_info.get('full_name')}, "
                f"email={user_info.get('email')}, série={user_info.get('bac_series') or 'non renseignée'}."
            )
        else:
            identity_ctx = "Utilisateur non connecté (mode invité : son nom, sa série, son niveau et son budget sont INCONNUS sauf s'il les a explicitement donnés dans l'historique)."

        return (
            f"{message}\n\n"
            f"[CONSIGNE STRICTEMENT CONVERSATIONNELLE — MODE ROBUSTE]\n"
            f"- {identity_ctx}\n"
            f"- Ne suppose et n'invente ABSOLUMENT RIEN sur l'utilisateur (ni son niveau, ni son budget, ni sa série, ni son identité).\n"
            f"- Ce message ne contient pas encore de demande précise sur un IPES ou un parcours : réponds en 1 à 3 phrases naturelles, honnêtes et concises.\n"
            f"- Ne lance PAS de recommandation d'écoles, de tarifs ou de parcours non demandée.\n"
            f"- Si la question est hors de l'orientation universitaire et professionnelle au Cameroun, précise-le poliment et propose ton aide sur l'orientation."
        )

    def chat(
        self,
        message: str,
        session_id: str | None = None,
        filters: dict[str, str] | None = None,
        user_bac_series: str = "",
        user_info: dict[str, Any] | None = None,
        options: dict[str, Any] | None = None,
        attachment: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        sid = session_id or str(uuid.uuid4())
        opts = options or {}
        force_web = bool(opts.get("web_search", True))
        deep_analysis = bool(opts.get("deep_analysis", True))
        clean_msg = message.strip()
        graph_query = (
            f"{clean_msg}\n{(attachment.get('content') or '')[:800]}".strip()
            if attachment and attachment.get("content")
            else clean_msg
        )
        user_msg = self._append_attachment_context(
            self._augment_message_with_filters(clean_msg, filters),
            attachment,
        )
        history = self.sessions.get_history(sid)

        tools_used: list[dict[str, Any]] = []
        sources: list[dict[str, Any]] = []
        effective_provider = self.provider
        graph_state: dict[str, Any] = {}

        lg = self._get_langgraph()
        use_graph = (
            lg is not None
            and self.provider != "offline"
            and self._gemini_client is None
            and self._openai_client is None
        )
        enriched_user_msg = user_msg
        if use_graph:
            graph_state = lg.run(
                graph_query,
                history=history,
                filters=filters,
                user_bac_series=user_bac_series,
                user_info=user_info,
                force_web_search=force_web,
                deep_analysis=deep_analysis,
            )
            if graph_state.get("route_mode") == "smalltalk" and not attachment:
                st_lang = (graph_state.get("profile") or {}).get("language", "fr")
                reply = self._smalltalk_reply(
                    graph_state.get("smalltalk_kind", "greeting"),
                    lang=st_lang,
                    user_info=user_info,
                )
                self.sessions.append(sid, "user", clean_msg)
                self.sessions.append(sid, "assistant", reply)
                return {
                    "session_id": sid,
                    "provider": effective_provider,
                    "reply": reply,
                    "tools_used": [],
                    "sources": [],
                    "graph_steps": graph_state.get("graph_steps", ["analyze_profile"]),
                    "best_option": None,
                }
            if graph_state.get("route_mode") == "conversational" and not attachment:
                enriched_user_msg = self._build_conversational_prompt(clean_msg, user_info)
            else:
                tools_used.extend(graph_state.get("tools_used") or [])
                sources.extend(graph_state.get("sources") or [])
                brief = graph_state.get("decision_brief") or ""
                if brief:
                    profile = graph_state.get("profile") or {}
                    task_instruction = self._build_response_format_instruction(
                        profile.get("primary_intent", "orientation_parcours"),
                        lang=profile.get("language", "fr"),
                        deep_analysis=deep_analysis,
                    )
                    enriched_user_msg = (
                        f"{user_msg}\n\n"
                        f"--- DOSSIER VÉRIFIÉ LANGGRAPH (SOURCES LOCALES + WEB CONDENSÉ) ---\n"
                        f"{brief}\n"
                        f"--- FIN DU DOSSIER ---\n"
                        f"{task_instruction}"
                    )

        if self.provider == "gemini":
            try:
                reply = self._chat_gemini(enriched_user_msg, history, tools_used, sources)
            except Exception as exc:
                if self._is_recoverable_llm_error(exc):
                    effective_provider = "offline-fallback"
                    banner = (
                        "> **Service IA momentanément surchargé ou hors-ligne** — "
                        "Voici l'analyse multi-options locale vérifiée du moteur RAG ScoGuide.\n"
                    )
                    if graph_state:
                        reply = self._synthesize_offline_from_graph(graph_state, banner=banner)
                    else:
                        reply = self._chat_offline(
                            message.strip(), filters, tools_used, sources, banner=banner
                        )
                else:
                    raise
        elif self.provider in ("openai", "ollama"):
            try:
                reply = self._chat_openai(enriched_user_msg, history, tools_used, sources)
            except Exception as exc:
                if self._is_recoverable_llm_error(exc) and graph_state:
                    effective_provider = "offline-fallback"
                    reply = self._synthesize_offline_from_graph(
                        graph_state,
                        banner="> **Mode hors-ligne automatique** — Synthèse locale vérifiée.\n",
                    )
                else:
                    raise
        else:
            reply = self._chat_offline(message.strip(), filters, tools_used, sources)

        self.sessions.append(sid, "user", message.strip())
        self.sessions.append(sid, "assistant", reply)

        result: dict[str, Any] = {
            "session_id": sid,
            "provider": effective_provider,
            "reply": reply,
            "tools_used": tools_used,
            "sources": self._dedupe_sources(sources, limit=10),
        }
        if graph_state:
            result["graph_steps"] = graph_state.get("graph_steps", [])
            result["best_option"] = graph_state.get("best_option")
        return result

    # ---------------------------------------------------------
    # STREAMING SSE (Statuts temps réel + tokens mot-à-mot)
    # ---------------------------------------------------------
    @staticmethod
    def _tool_status_label(tool_name: str) -> str:
        labels = {
            "search_knowledge_base": "Recherche sémantique dans le Répertoire MINESUP 2022…",
            "search_ipes": "Filtrage des IPES officiellement autorisés…",
            "find_schools_by_specialty": "Recherche des établissements par spécialité…",
            "get_ipes_details": "Consultation de la fiche détaillée de l'établissement…",
            "get_ipes_statistics": "Consultation des statistiques nationales MINESUP…",
        }
        return labels.get(tool_name, "Consultation de la base MINESUP 2022…")

    @staticmethod
    def _chunk_text_for_stream(text: str, words_per_chunk: int = 5):
        """Découpe un texte complet en petits morceaux naturels pour un affichage fluide."""
        tokens = re.findall(r"\S+\s*", text or "")
        for i in range(0, len(tokens), words_per_chunk):
            yield "".join(tokens[i : i + words_per_chunk])

    def _stream_gemini(
        self,
        user_msg: str,
        history: list[dict[str, str]],
        tools_used: list[dict[str, Any]],
        sources: list[dict[str, Any]],
        *,
        direct_synthesis: bool = False,
    ):
        import time

        from google.genai import types

        client = self._get_gemini_client()
        func_decls = [
            types.FunctionDeclaration(
                name=schema["name"],
                description=schema["description"],
                parameters_json_schema=schema["parameters"],
            )
            for schema in self.tools.get_tool_schemas()
        ]
        gemini_tools = [types.Tool(function_declarations=func_decls)]

        contents: list[types.Content] = []
        for h in history:
            role = "user" if h["role"] == "user" else "model"
            contents.append(types.Content(role=role, parts=[types.Part.from_text(text=h["content"])]))
        contents.append(types.Content(role="user", parts=[types.Part.from_text(text=user_msg)]))

        gen_config = types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            tools=None if direct_synthesis else gemini_tools,
            temperature=0.15,
        )

        candidate_models: list[str] = [Config.GEMINI_MODEL]
        for fb in Config.GEMINI_FALLBACK_MODELS:
            if fb and fb not in candidate_models:
                candidate_models.append(fb)

        def _stream_turn_with_retry(cfg: types.GenerateContentConfig):
            last_exc = None
            for idx, model_name in enumerate(candidate_models):
                attempts = 2 if idx == 0 else 1
                for attempt in range(attempts):
                    emitted_any = False
                    try:
                        stream = client.models.generate_content_stream(
                            model=model_name,
                            contents=contents,
                            config=cfg,
                        )
                        fcs = []
                        cand_parts = []
                        text_parts = []
                        for chunk in stream:
                            if getattr(chunk, "function_calls", None):
                                fcs.extend(chunk.function_calls)
                            if getattr(chunk, "candidates", None) and chunk.candidates[0].content:
                                parts = chunk.candidates[0].content.parts or []
                                cand_parts.extend(parts)
                            delta = self._safe_gemini_delta(chunk)
                            if delta and not fcs:
                                emitted_any = True
                                text_parts.append(delta)
                                yield ("delta", delta)
                        yield ("turn_end", {"fcs": fcs, "parts": cand_parts, "text": "".join(text_parts)})
                        return
                    except Exception as exc:
                        last_exc = exc
                        msg = str(exc)
                        is_transient = any(
                            tok in msg for tok in ("503", "UNAVAILABLE", "429", "RESOURCE_EXHAUSTED", "404", "NOT_FOUND")
                        )
                        if not is_transient:
                            raise
                        if emitted_any:
                            yield ("reset", "")
                        if attempt + 1 < attempts and "404" not in msg:
                            time.sleep(1.0)
                            continue
                        break
            raise last_exc  # pragma: no cover

        # Synthèse directe rapide en 1 passe lorsque le dossier LangGraph contient déjà les faits vérifiés
        if direct_synthesis:
            final_text = ""
            for ev_kind, ev_val in _stream_turn_with_retry(gen_config):
                if ev_kind == "delta":
                    yield {"type": "chunk", "delta": ev_val}
                elif ev_kind == "reset":
                    yield {"type": "reset"}
                else:
                    final_text = (ev_val.get("text") or "").strip()
            if not final_text:
                final_text = "Je n'ai pas pu formuler de réponse. Peux-tu reformuler ta question ?"
                yield {"type": "chunk", "delta": final_text}
            yield {"type": "_final_reply", "reply": final_text}
            return

        called_signatures: set[tuple[str, str]] = set()

        for _ in range(Config.MAX_TOOL_STEPS):
            turn_result = None
            for ev_kind, ev_val in _stream_turn_with_retry(gen_config):
                if ev_kind == "delta":
                    yield {"type": "chunk", "delta": ev_val}
                elif ev_kind == "reset":
                    yield {"type": "reset"}
                else:
                    turn_result = ev_val

            fcs = turn_result["fcs"] if turn_result else []
            if not fcs:
                full_text = (turn_result["text"] if turn_result else "").strip()
                if not full_text:
                    fallback_msg = "Je n'ai pas pu formuler de réponse. Peux-tu reformuler ta question ?"
                    yield {"type": "chunk", "delta": fallback_msg}
                    full_text = fallback_msg
                yield {"type": "_final_reply", "reply": full_text}
                return

            model_parts = turn_result["parts"] if turn_result and turn_result["parts"] else [
                types.Part(function_call=fc) for fc in fcs
            ]
            contents.append(types.Content(role="model", parts=model_parts))

            tool_parts = []
            all_duplicates = True
            for fc in fcs:
                args = dict(fc.args) if fc.args else {}
                sig = (fc.name, json.dumps(args, sort_keys=True, ensure_ascii=False))
                if sig in called_signatures:
                    res = {
                        "note": (
                            "Tu as déjà appelé cet outil avec exactement les mêmes paramètres. "
                            "Ne refais plus d'appel d'outil et rédige maintenant ta réponse finale complète."
                        )
                    }
                else:
                    all_duplicates = False
                    called_signatures.add(sig)
                    yield {"type": "status", "message": self._tool_status_label(fc.name)}
                    res = self.tools.execute_tool(fc.name, args)
                    tools_used.append({"tool": fc.name, "args": args})
                    sources.extend(self._extract_sources(fc.name, res))
                tool_parts.append(
                    types.Part.from_function_response(name=fc.name, response={"result": res})
                )
            contents.append(types.Content(role="user", parts=tool_parts))
            if all_duplicates:
                break

        yield {"type": "status", "message": "Rédaction de la réponse…"}
        final_config = types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            tools=gemini_tools,
            tool_config=types.ToolConfig(
                function_calling_config=types.FunctionCallingConfig(mode="NONE")
            ),
            temperature=0.25,
        )
        final_text = ""
        for ev_kind, ev_val in _stream_turn_with_retry(final_config):
            if ev_kind == "delta":
                yield {"type": "chunk", "delta": ev_val}
            else:
                final_text = (ev_val.get("text") or "").strip()
        if not final_text:
            final_text = "Voici les résultats trouvés dans le répertoire MINESUP 2022."
            yield {"type": "chunk", "delta": final_text}
        yield {"type": "_final_reply", "reply": final_text}

    def chat_stream(
        self,
        message: str,
        session_id: str | None = None,
        filters: dict[str, str] | None = None,
        user_bac_series: str = "",
        user_info: dict[str, Any] | None = None,
        options: dict[str, Any] | None = None,
        attachment: dict[str, str] | None = None,
    ):
        """Générateur SSE piloté par le workflow LangGraph : status (nœuds) -> chunk* -> done."""
        sid = session_id or str(uuid.uuid4())
        opts = options or {}
        force_web = bool(opts.get("web_search", True))
        deep_analysis = bool(opts.get("deep_analysis", True))
        clean_msg = message.strip()
        graph_query = (
            f"{clean_msg}\n{(attachment.get('content') or '')[:800]}".strip()
            if attachment and attachment.get("content")
            else clean_msg
        )
        user_msg = self._append_attachment_context(
            self._augment_message_with_filters(clean_msg, filters),
            attachment,
        )
        history = self.sessions.get_history(sid)

        tools_used: list[dict[str, Any]] = []
        sources: list[dict[str, Any]] = []
        effective_provider = self.provider
        reply = ""
        graph_state: dict[str, Any] = {}

        # 1. Exécution du workflow LangGraph nœud par nœud avec statuts linéaires sans doublon
        lg = self._get_langgraph()
        last_status = ""
        if lg is not None:
            enable_web = (Config.ENABLE_WEB_SEARCH or force_web) and self.provider != "offline"
            for _node_name, status_label, merged_state in lg.stream_nodes(
                graph_query,
                history=history,
                filters=filters,
                user_bac_series=user_bac_series,
                user_info=user_info,
                enable_web_search=enable_web,
                force_web_search=force_web,
                deep_analysis=deep_analysis,
            ):
                graph_state = merged_state
                if status_label and status_label != last_status:
                    last_status = status_label
                    yield {"type": "status", "message": status_label}

            tools_used.extend(graph_state.get("tools_used") or [])
            sources.extend(graph_state.get("sources") or [])

        # Route A1 : Smalltalk / identité ("salut", "merci", "qui es-tu ?", "et moi je suis qui ?")
        if graph_state.get("route_mode") == "smalltalk" and not attachment:
            st_lang = (graph_state.get("profile") or {}).get("language", "fr")
            reply = self._smalltalk_reply(
                graph_state.get("smalltalk_kind", "greeting"),
                lang=st_lang,
                user_info=user_info,
            )
            for piece in self._chunk_text_for_stream(reply, words_per_chunk=4):
                yield {"type": "chunk", "delta": piece}
            self.sessions.append(sid, "user", message.strip())
            self.sessions.append(sid, "assistant", reply)
            yield {
                "type": "done",
                "session_id": sid,
                "provider": effective_provider,
                "reply": reply,
                "tools_used": [],
                "sources": [],
                "graph_steps": graph_state.get("graph_steps", ["analyze_profile"]),
                "best_option": None,
            }
            return

        # Route A2 : Conversationnel / hors-sujet / vague (sans aucun signal métier orientation)
        is_conversational = graph_state.get("route_mode") == "conversational" and not attachment
        if is_conversational:
            if self.provider == "offline":
                st_lang = (graph_state.get("profile") or {}).get("language", "fr")
                reply = (
                    "I'm specialized in higher education and career orientation in Cameroon (authorized IPES, BTS/HND, Licence/Bachelor, CPGE, tuition and job market). "
                    "Tell me your academic track, desired field, or city and I'll help you!"
                    if st_lang == "en"
                    else "Je suis spécialisé dans l'orientation universitaire et professionnelle au Cameroun (IPES autorisés MINESUP, BTS/HND, Licence Pro, CPGE, tarifs et débouchés). "
                    "Dis-moi ta série, ton domaine d'intérêt ou ta ville et je t'aiderai précisément !"
                )
                for piece in self._chunk_text_for_stream(reply, words_per_chunk=4):
                    yield {"type": "chunk", "delta": piece}
                self.sessions.append(sid, "user", message.strip())
                self.sessions.append(sid, "assistant", reply)
                yield {
                    "type": "done",
                    "session_id": sid,
                    "provider": effective_provider,
                    "reply": reply,
                    "tools_used": [],
                    "sources": [],
                    "graph_steps": graph_state.get("graph_steps", ["analyze_profile"]),
                    "best_option": None,
                }
                return
            synth_prompt = self._build_conversational_prompt(message.strip(), user_info)
            direct_mode = True
        else:
            brief = graph_state.get("decision_brief") or ""
            profile = graph_state.get("profile") or {}
            task_instruction = self._build_response_format_instruction(
                profile.get("primary_intent", "orientation_parcours"),
                lang=profile.get("language", "fr"),
                deep_analysis=deep_analysis,
            )
            synth_prompt = (
                f"{user_msg}\n\n"
                f"--- DOSSIER VÉRIFIÉ LANGGRAPH (SOURCES LOCALES + WEB CONDENSÉ) ---\n"
                f"{brief}\n"
                f"--- FIN DU DOSSIER ---\n"
                f"{task_instruction}"
            ) if brief else user_msg
            direct_mode = bool(brief)

        # 2. Synthèse finale rapide en streaming
        if self.provider == "gemini":
            yield {"type": "status", "message": "Rédaction de la réponse…"}
            emitted_chunk = False
            try:
                for ev in self._stream_gemini(
                    synth_prompt,
                    history,
                    tools_used,
                    sources,
                    direct_synthesis=direct_mode,
                ):
                    if ev["type"] == "_final_reply":
                        reply = ev["reply"]
                    else:
                        if ev["type"] == "chunk":
                            emitted_chunk = True
                        yield ev
            except Exception as exc:
                if self._is_recoverable_llm_error(exc):
                    effective_provider = "offline-fallback"
                    if emitted_chunk:
                        yield {"type": "reset"}
                    if is_conversational:
                        reply = (
                            "Je suis **ScoGuide**, ton conseiller d'orientation scolaire, universitaire et professionnel au Cameroun "
                            "(systèmes francophone et anglophone). Dis-moi ta série (Bac / GCE), ton domaine ou ta ville pour que je puisse t'aider !"
                        )
                    else:
                        yield {"type": "status", "message": "Bascule sur le moteur local hors-ligne…"}
                        banner = (
                            "> **Service IA momentanément surchargé ou hors-ligne** — "
                            "voici la réponse générée localement à partir des données vérifiées de ScoGuide.\n"
                        )
                        reply = (
                            self._synthesize_offline_from_graph(graph_state, banner=banner)
                            if graph_state
                            else self._chat_offline(message.strip(), filters, tools_used, sources, banner=banner)
                        )
                    for piece in self._chunk_text_for_stream(reply):
                        yield {"type": "chunk", "delta": piece}
                else:
                    raise
        elif self.provider in ("openai", "ollama"):
            yield {"type": "status", "message": "Rédaction de votre recommandation personnalisée…"}
            try:
                reply = self._chat_openai(synth_prompt, history, tools_used, sources)
            except Exception as exc:
                if self._is_recoverable_llm_error(exc) and graph_state:
                    effective_provider = "offline-fallback"
                    reply = self._synthesize_offline_from_graph(
                        graph_state,
                        banner="> **Mode hors-ligne automatique** — Synthèse locale vérifiée.\n",
                    )
                else:
                    raise
            for piece in self._chunk_text_for_stream(reply):
                yield {"type": "chunk", "delta": piece}
        else:
            reply = (
                self._synthesize_offline_from_graph(graph_state)
                if graph_state
                else self._chat_offline(message.strip(), filters, tools_used, sources)
            )
            for piece in self._chunk_text_for_stream(reply):
                yield {"type": "chunk", "delta": piece}

        self.sessions.append(sid, "user", message.strip())
        self.sessions.append(sid, "assistant", reply)

        done_event: dict[str, Any] = {
            "type": "done",
            "session_id": sid,
            "provider": effective_provider,
            "reply": reply,
            "tools_used": tools_used,
            "sources": self._dedupe_sources(sources, limit=10),
        }
        if graph_state:
            done_event["graph_steps"] = graph_state.get("graph_steps", [])
            done_event["best_option"] = graph_state.get("best_option")
        yield done_event

    # ---------------------------------------------------------
    # BACKEND 1 : Google Gemini (google-genai)
    # ---------------------------------------------------------
    def _get_gemini_client(self):
        if self._gemini_client is None:
            from google import genai

            self._gemini_client = genai.Client(api_key=Config.GEMINI_API_KEY)
        return self._gemini_client

    @staticmethod
    def _safe_gemini_text(response: Any) -> str:
        try:
            text = response.text
            return text.strip() if isinstance(text, str) else ""
        except Exception:
            return ""

    @staticmethod
    def _safe_gemini_delta(chunk: Any) -> str:
        """Extrait le fragment de texte brut d'un chunk streamé sans supprimer les espaces."""
        try:
            text = chunk.text
            return text if isinstance(text, str) else ""
        except Exception:
            return ""

    def _chat_gemini(
        self,
        user_msg: str,
        history: list[dict[str, str]],
        tools_used: list[dict[str, Any]],
        sources: list[dict[str, Any]],
    ) -> str:
        import time

        from google.genai import types

        client = self._get_gemini_client()

        func_decls = [
            types.FunctionDeclaration(
                name=schema["name"],
                description=schema["description"],
                parameters_json_schema=schema["parameters"],
            )
            for schema in self.tools.get_tool_schemas()
        ]
        gemini_tools = [types.Tool(function_declarations=func_decls)]

        contents: list[types.Content] = []
        for h in history:
            role = "user" if h["role"] == "user" else "model"
            contents.append(types.Content(role=role, parts=[types.Part.from_text(text=h["content"])]))
        contents.append(types.Content(role="user", parts=[types.Part.from_text(text=user_msg)]))

        gen_config = types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            tools=gemini_tools,
            temperature=0.25,
        )

        # Liste ordonnée de modèles Gemini : modèle principal + modèles de secours
        candidate_models: list[str] = [Config.GEMINI_MODEL]
        for fb in Config.GEMINI_FALLBACK_MODELS:
            if fb and fb not in candidate_models:
                candidate_models.append(fb)

        def _call_with_retry(cfg: types.GenerateContentConfig):
            last_exc = None
            for idx, model_name in enumerate(candidate_models):
                attempts = 2 if idx == 0 else 1
                for attempt in range(attempts):
                    try:
                        return client.models.generate_content(
                            model=model_name,
                            contents=contents,
                            config=cfg,
                        )
                    except Exception as exc:
                        last_exc = exc
                        msg = str(exc)
                        is_transient = any(
                            tok in msg for tok in ("503", "UNAVAILABLE", "429", "RESOURCE_EXHAUSTED", "404", "NOT_FOUND")
                        )
                        if not is_transient:
                            raise
                        if attempt + 1 < attempts and "404" not in msg:
                            time.sleep(1.0)
                            continue
                        break
            raise last_exc  # pragma: no cover

        called_signatures: set[tuple[str, str]] = set()

        for _ in range(Config.MAX_TOOL_STEPS):
            response = _call_with_retry(gen_config)
            if not response.function_calls:
                return self._safe_gemini_text(response) or "Je n'ai pas pu formuler de réponse. Peux-tu reformuler ta question ?"

            # Ajouter la réponse du modèle (contenant les appels de fonction)
            if response.candidates and response.candidates[0].content:
                contents.append(response.candidates[0].content)

            tool_parts = []
            all_duplicates = True
            for fc in response.function_calls:
                args = dict(fc.args) if fc.args else {}
                sig = (fc.name, json.dumps(args, sort_keys=True, ensure_ascii=False))
                if sig in called_signatures:
                    res = {
                        "note": (
                            "Tu as déjà appelé cet outil avec exactement les mêmes paramètres. "
                            "Ne refais plus d'appel d'outil et rédige maintenant ta réponse finale complète."
                        )
                    }
                else:
                    all_duplicates = False
                    called_signatures.add(sig)
                    res = self.tools.execute_tool(fc.name, args)
                    tools_used.append({"tool": fc.name, "args": args})
                    sources.extend(self._extract_sources(fc.name, res))
                tool_parts.append(
                    types.Part.from_function_response(name=fc.name, response={"result": res})
                )
            contents.append(types.Content(role="user", parts=tool_parts))
            if all_duplicates:
                break

        # Synthèse finale forcée sans appel d'outil (mode="NONE")
        final_config = types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            tools=gemini_tools,
            tool_config=types.ToolConfig(
                function_calling_config=types.FunctionCallingConfig(mode="NONE")
            ),
            temperature=0.25,
        )
        final_resp = _call_with_retry(final_config)
        return self._safe_gemini_text(final_resp) or "Voici les résultats trouvés dans le répertoire MINESUP 2022."

    # ---------------------------------------------------------
    # BACKEND 2 : OpenAI & APIs compatibles (Ollama, Groq, OpenRouter, DeepSeek)
    # ---------------------------------------------------------
    def _get_openai_client(self):
        if self._openai_client is None:
            from openai import OpenAI

            self._openai_client = OpenAI(
                api_key=Config.OPENAI_API_KEY or "ollama",
                base_url=Config.OPENAI_BASE_URL,
            )
        return self._openai_client

    def _chat_openai(
        self,
        user_msg: str,
        history: list[dict[str, str]],
        tools_used: list[dict[str, Any]],
        sources: list[dict[str, Any]],
    ) -> str:
        client = self._get_openai_client()
        oa_tools = [
            {"type": "function", "function": schema}
            for schema in self.tools.get_tool_schemas()
        ]

        messages: list[dict[str, Any]] = [{"role": "system", "content": SYSTEM_PROMPT}]
        messages.extend(history)
        messages.append({"role": "user", "content": user_msg})

        for _ in range(Config.MAX_TOOL_STEPS):
            resp = client.chat.completions.create(
                model=Config.OPENAI_MODEL,
                messages=messages,
                tools=oa_tools,
                tool_choice="auto",
                temperature=0.25,
            )
            msg = resp.choices[0].message
            if not msg.tool_calls:
                return msg.content or "Je n'ai pas pu générer de réponse."

            messages.append(msg.model_dump(exclude_none=True))
            for tc in msg.tool_calls:
                fn_name = tc.function.name
                try:
                    args = json.loads(tc.function.arguments or "{}")
                except json.JSONDecodeError:
                    args = {}
                res = self.tools.execute_tool(fn_name, args)
                tools_used.append({"tool": fn_name, "args": args})
                sources.extend(self._extract_sources(fn_name, res))
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": json.dumps(res, ensure_ascii=False)[:14000],
                })

        final_resp = client.chat.completions.create(
            model=Config.OPENAI_MODEL,
            messages=messages,
            temperature=0.25,
        )
        return final_resp.choices[0].message.content or ""

    # ---------------------------------------------------------
    # BACKEND 3 : Mode Hors-Ligne / Démo (sans clé API)
    # ---------------------------------------------------------
    @staticmethod
    def _detect_bac_series(message: str) -> str | None:
        norm = normalize_text(message)
        if re.search(r"\bgce\b|\ba[\-\s]?level\b", norm):
            return "GCE"
        m = re.search(
            r"\b(?:bac(?:calaureat)?|terminale|tle|serie)\s*(ti|stt|a\d?|c|d|e|f\d?|g\d?)\b",
            norm,
        )
        if not m:
            return None
        code = m.group(1).upper()
        if code == "STT" or code.startswith("G"):
            return "G"
        if code == "TI":
            return "TI"
        return code[0]

    def _chat_offline(
        self,
        message: str,
        filters: dict[str, str] | None,
        tools_used: list[dict[str, Any]],
        sources: list[dict[str, Any]],
        banner: str | None = None,
    ) -> str:
        """Permet de tester l'interface et le moteur RAG immédiatement sans clé API LLM."""
        f = filters or {}
        region = str(f.get("region") or "").strip()
        ville = str(f.get("ville") or "").strip()
        diplome = str(f.get("diplome") or "").strip()
        langue = str(f.get("langue") or "").strip()

        header_banner = (
            banner
            or (
                "> **Mode Démo (sans clé API LLM)** — Résultats directs du moteur RAG hybride MINESUP 2022. "
                "Configurez `.env` (`GEMINI_API_KEY` ou `OPENAI_API_KEY`) pour activer l'agent conversationnel complet.\n"
            )
        )

        # 1. Détecter si la question porte sur la réglementation (loi, cpge, tutelle, licence pro, master pro)
        low = message.lower()
        is_legal = any(k in low for k in ("loi", "décret", "decret", "arrêté", "arrete", "tutelle", "cpge", "prépa", "prepa", "condition", "admission", "agrément", "agrement", "crédit", "credit", "lmd", "homolog"))

        if is_legal:
            kb = self.tools.search_knowledge_base(query=message, doc_type="legal_text", top_k=4)
            tools_used.append({"tool": "search_knowledge_base", "args": {"query": message, "doc_type": "legal_text"}})
            sources.extend(self._extract_sources("search_knowledge_base", kb))
            lines = [
                banner
                or (
                    "> **Mode Démo (sans clé API LLM)** — Voici les extraits officiels MINESUP correspondants. "
                    "Renseignez `GEMINI_API_KEY` ou `OPENAI_API_KEY` dans `.env` pour activer les réponses conversationnelles rédigées.\n"
                )
            ]
            for p in kb["passages"]:
                lines.append(f"### {p['title']} *(pages {p['pages']})*\n{p['text'][:650]}...\n")
            return "\n".join(lines)

        # 2. Détection d'une question générale d'orientation par série du Bac / GCE A-Level
        bac_series = self._detect_bac_series(message)
        generic_orientation_words = {
            "bac", "baccalaureat", "terminale", "tle", "serie", "series", "eleve", "bachelier",
            "bacheliere", "etudiant", "etudiante", "student", "filiere", "filieres", "formation",
            "formations", "orientation", "etude", "etudes", "choisir", "choix", "option", "options",
            "puis", "peux", "peut", "peuvent", "avoir", "viens", "vient", "obtenu", "obtenir",
            "reussi", "reussir", "sors", "sort", "sortant", "sortir", "apres", "debouche",
            "debouches", "metier", "metiers", "domaine", "domaines", "specialite", "specialites",
            "conseil", "conseils", "conseiller", "possible", "possibles", "propose", "proposent",
            "existe", "existent", "savoir", "connaitre", "trouver", "cherche", "chercher",
            "aimerais", "souhaite", "superieur", "universite", "universites", "ipes",
            "gce", "level", "advanced", "have", "after", "can", "could", "what", "which",
            "best", "good", "bon", "bonne", "bons", "meilleur", "meilleure", "meilleures",
            "yaounde", "douala", "buea", "bamenda", "bafoussam", "garoua", "maroua",
            "bertoua", "ngaoundere", "ebolowa", "kribi", "limbe", "dschang", "kumba", "edea",
        }
        from services.retriever_service import tokenize

        remaining_topic_tokens = [
            t for t in tokenize(message)
            if t not in generic_orientation_words and len(t) >= 3
        ]

        if bac_series and not remaining_topic_tokens:
            profile = BAC_SERIES_PROFILES[bac_series]
            lines = [
                header_banner,
                f"### Pistes d'orientation pour un(e) bachelier(ère) — {profile['label']}",
            ]
            for piste in profile["pistes"]:
                lines.append(f"- {piste}")

            # Chercher des IPES concrets dans les domaines recommandés pour cette série
            collected: list[dict[str, Any]] = []
            seen_ids: set[str] = set()
            for dom in profile["domaines"]:
                sub = self.tools.search_ipes(
                    domaine=dom, region=region, ville=ville, diplome=diplome, langue=langue, limit=3
                )
                for ip in sub["resultats"]:
                    if ip["id"] not in seen_ids:
                        seen_ids.add(ip["id"])
                        collected.append(ip)
                        if len(collected) >= 6:
                            break
                if len(collected) >= 6:
                    break

            if collected:
                tools_used.append({"tool": "search_ipes", "args": {"domaine": profile["domaines"][0], "region": region, "ville": ville, "diplome": diplome}})
                sources.extend(self._extract_sources("search_ipes", {"resultats": collected}))
                lines.append("\n### Exemples d'IPES autorisés par le MINESUP adaptés à ta série")
                for ip in collected:
                    tels = ", ".join(ip["telephones"]) if ip["telephones"] else "Non renseigné"
                    lines.append(
                        f"- **{ip['denomination']}** (`{ip['id']}`) — *{ip['ville']}, {ip['region']}*\n"
                        f"  - Diplômes : {', '.join(ip['diplomes_offerts'])} | Domaines : {', '.join(ip['domaines'][:3])}\n"
                        f"  - Tél : {tels} | Pages MINESUP : {ip['pages_source']}"
                    )

            lines.append(
                "\n**Pour affiner ta recherche**, précise-moi :\n"
                "- La **ville** ou la **région** souhaitée (ex. Yaoundé, Douala, Bafoussam, Buea, Bamenda...) ;\n"
                "- Le **diplôme visé** (BTS/HND en 2 ans, Licence Pro en 3 ans, Cycle Ingénieur ou CPGE) ;\n"
                "- Un **domaine précis** qui t'attire (ex. Informatique, Génie Civil, Santé, Finance...)."
            )
            return "\n".join(lines)

        # 3. Recherche structurée + recherche hybride sur les IPES
        res_ipes = self.tools.search_ipes(
            mot_cle=message, region=region, ville=ville, diplome=diplome, langue=langue, limit=6
        )
        tools_used.append({"tool": "search_ipes", "args": {"mot_cle": message, "region": region, "ville": ville, "diplome": diplome}})
        sources.extend(self._extract_sources("search_ipes", res_ipes))

        kb = self.tools.search_knowledge_base(
            query=message, region=region, ville=ville, diplome=diplome, top_k=4
        )
        tools_used.append({"tool": "search_knowledge_base", "args": {"query": message, "region": region, "ville": ville, "diplome": diplome}})
        sources.extend(self._extract_sources("search_knowledge_base", kb))

        lines = [header_banner]
        if res_ipes["resultats"]:
            lines.append(f"### IPES autorisés correspondants ({res_ipes['total_trouve']} trouvés, top {len(res_ipes['resultats'])})")
            for ip in res_ipes["resultats"]:
                tels = ", ".join(ip["telephones"]) if ip["telephones"] else "Non renseigné"
                lines.append(
                    f"- **{ip['denomination']}** (`{ip['id']}`) — *{ip['ville']}, {ip['region']}*\n"
                    f"  - Diplômes : {', '.join(ip['diplomes_offerts'])} | Langues : {', '.join(ip['langues'])}\n"
                    f"  - Tél : {tels} | Pages MINESUP : {ip['pages_source']}"
                )
        elif sources:
            # Si des IPES avaient déjà été récupérés avant une bascule 503, les afficher au lieu d'un message vide
            recovered = [
                self.tools.ipes_by_id[s["id"]]
                for s in sources
                if s.get("type") == "ipes" and s.get("id") in self.tools.ipes_by_id
            ]
            if recovered:
                lines.append(f"### IPES autorisés trouvés ({len(recovered[:6])} établissements)")
                for ip in recovered[:6]:
                    tels = ", ".join(ip["contacts"]["telephones"]) if ip["contacts"]["telephones"] else "Non renseigné"
                    lines.append(
                        f"- **{ip['denomination']}** (`{ip['id']}`) — *{ip['ville']}, {ip['region']}*\n"
                        f"  - Diplômes : {', '.join(ip['diplomes_offerts'])} | Langues : {', '.join(ip['langues'])}\n"
                        f"  - Tél : {tels} | Pages MINESUP : {ip['pages_source']}"
                    )
        if kb["passages"]:
            lines.append("\n### Passages détaillés les plus pertinents")
            for p in kb["passages"][:3]:
                lines.append(f"**{p['title']}**\n```\n{p['text'][:500]}\n```")
        if len(lines) == 1:
            stats = self.tools.get_ipes_statistics(region) if region else self.tools.get_ipes_statistics()
            lines.append(
                f"Le Répertoire MINESUP 2022 recense **{stats.get('total_ipes', 413)} IPES autorisés** au Cameroun.\n"
                "Précise-moi ta **série de Bac / GCE A-Level**, la **filière souhaitée** (ex. Génie Logiciel, Sciences Infirmières, "
                "Comptabilité, Génie Civil, CPGE) et ta **ville** (ex. Yaoundé, Douala, Bafoussam, Buea) pour obtenir une liste ciblée."
            )
        return "\n".join(lines)

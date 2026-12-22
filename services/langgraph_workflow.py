"""Workflow Agentique LangGraph d'Orientation Universitaire au Cameroun (Systèmes Francophone & Anglophone).

Graphe d'état :
  START -> analyze_profile
        ├── [smalltalk] -> END
        └── [explore]   -> explore_local_rag
                            ├── [web_search] -> web_search_and_condense -> evaluate_and_ground -> END
                            └── [evaluate]   ----------------------------> evaluate_and_ground -> END

Garanties clés :
- Compréhension du contexte multi-tours (les questions de suivi héritent du sujet précédent).
- Routage ciblé selon l'intention : répond exactement à ce qui est demandé sans blabla inutile.
- Garde-fou anti-hallucination : sépare explicitement les faits vérifiés et les données absentes.
"""

from __future__ import annotations

import re
from typing import Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph

from config import Config
from services.ipes_service import IPESKnowledgeTools
from services.retriever_service import normalize_text, tokenize
from services.web_search_service import CameroonWebSearchService


class OrientationState(TypedDict, total=False):
    # Entrées
    message: str
    history: list[dict[str, str]]
    filters: dict[str, str]
    user_bac_series: str
    user_info: dict[str, Any] | None
    enable_web_search: bool
    force_web_search: bool
    deep_analysis: bool

    # Étape 1 : Profil & contexte résolu
    profile: dict[str, Any]
    effective_query: str
    route_mode: str  # "smalltalk" | "conversational" | "domain"
    is_smalltalk: bool
    smalltalk_kind: str

    # Étape 2 : Résultats RAG local + IPES structurés
    local_rag_hits: list[dict[str, Any]]
    public_univ_hits: list[dict[str, Any]]
    school_guide_hits: list[dict[str, Any]]
    market_hits: list[dict[str, Any]]
    tuition_hits: list[dict[str, Any]]
    ipes_matches: list[dict[str, Any]]
    ipes_detail: dict[str, Any] | None
    sources: list[dict[str, Any]]
    tools_used: list[dict[str, Any]]

    # Étape 3 : Enrichissement web sémantique (conditionnel)
    needs_web_search: bool
    web_search_reason: str
    web_results: list[dict[str, Any]]
    web_condensed_summary: str

    # Étape 4 : Évaluation multi-options + dossier anti-hallucination
    candidate_options: list[dict[str, Any]]
    best_option: dict[str, Any] | None
    grounding_gaps: list[str]
    decision_brief: str

    # Traçabilité du graphe
    graph_steps: list[str]


ENGLISH_HINTS = {
    "want", "study", "school", "schools", "which", "best", "hnd", "gce", "level",
    "nursing", "accounting", "engineering", "bachelor", "fees", "tuition", "salary",
    "job", "career", "university", "authorized", "cameroon", "choose", "papers",
    "cost", "much", "phone", "website", "contact", "where", "how",
}

WEB_TRIGGER_KEYWORDS = (
    "prix", "tarif", "pension", "frais", "scolarite", "cout", "budget", "tuition", "fee", "fees",
    "classement", "meilleur", "meilleure", "meilleures", "top", "ranking", "best", "palmes",
    "concours", "rentree", "date", "dates", "inscription", "calendrier", "resultats", "admission",
    "2024", "2025", "2026", "2027",
    "actuel", "actuelle", "actuelles", "marche", "emploi", "salaire", "salaires", "debouche",
    "salary", "job", "market", "nouveau", "nouvelle", "fermeture", "suspension", "agree", "accredite",
    "bourse", "bourses", "scholarship", "campus france", "daad", "chevening", "mastercard",
    "etranger", "equivalence", "authentification", "obc", "gce board", "minesec", "minefop", "minsante",
    "enieg", "enam", "enstp", "sup ptic", "fmsb", "enspy", "ide", "cqp", "dqp",
    "en ligne", "site web", "actualite",
)

HIGH_PERF_PATTERNS = (
    r"\btres bien\b", r"\bmention\s+tb\b", r"\bmention\s+bien\b", r"\bexcellent\b",
    r"\bfort\s+en\s+math", r"\bbonne\s+moyenne\b", r"\b(?:1[4-9]|20)\s*/\s*20\b",
    r"\b(?:4|5)\s*papers?\b", r"\b(?:1[5-9]|2[0-5])\s*points?\b", r"\bstraight\s*a\b",
)

MODERATE_BUDGET_PATTERNS = (
    r"\bpas\s+cher\b", r"\bmoins\s+cher\b", r"\bpetit\s+budget\b", r"\babordable\b",
    r"\bmodeste\b", r"\baccessible\b", r"\baffordable\b", r"\bcheap\b", r"\blow\s+budget\b",
    r"\b(?:200|250|300|350|400)\s*000\b",
)

HIGH_BUDGET_PATTERNS = (
    r"\bbudget\s+eleve\b", r"\bgros\s+budget\b", r"\bsans\s+limite\s+de\s+budget\b",
    r"\bpeu\s+importe\s+le\s+prix\b", r"\bhigh\s+budget\b",
    r"\b(?:1[\s.,]?[5-9]|[2-9][\s.,]?[0-9]?)\s*millions?\b",
    r"\b(?:1[\s.,]?[5-9]00|2[\s.,]?000|2[\s.,]?500|3[\s.,]?000)[\s.,]?000\b",
)

CAMEROON_CITIES = (
    "Yaoundé", "Douala", "Bafoussam", "Buea", "Bamenda", "Dschang",
    "Garoua", "Maroua", "Ngaoundéré", "Limbe", "Kumba", "Ebolowa",
    "Kribi", "Bertoua", "Bafang", "Bangangté", "Mbouda", "Nkongsamba", "Edéa",
)

KNOWN_SCHOOL_ALIASES: list[tuple[str, str]] = [
    ("institut universitaire de la cote", "IUC"),
    ("iuc", "IUC"),
    ("golfe de guinee", "IUG"),
    ("iug", "IUG"),
    ("siantou", "GRO.SIA"),
    ("saint jean", "IUSJC"),
    ("prepavogt", "IUSJC"),
    ("prepa saint jean", "PREPA SAINT JEAN"),
    ("jfn", "JFN-HUI"),
    ("nafack", "JFN-HUI"),
    ("sup de co", "SUP DE CO"),
    ("iusty", "IUSTY"),
    ("issty", "IUSTY"),
    ("ict university", "ICT AND PROFESSION"),
    ("ictu", "ICT AND PROFESSION"),
    ("universite des montagnes", "UDM"),
    ("udm", "UDM"),
    ("biaka", "BUIB"),
    ("buib", "BUIB"),
    ("yibs", "YIBS"),
    ("isfpi", "ISFPI"),
    ("ifpi", "ISFPI"),
    ("pkfokam", "PK FOKAM"),
    ("pk fokam", "PK FOKAM"),
    ("catuc", "IPES-NOU-006"),
    ("ndi samba", "IPES-CEN-128"),
    ("institut samba", "IPES-CEN-128"),
    ("ime douala", "IPES-LIT-040"),
]


class OrientationLangGraph:
    """Orchestrateur LangGraph multi-étapes, contextuel et anti-hallucination."""

    NODE_STATUS_LABELS: dict[str, str] = {
        "analyze_profile": "Analyse de votre demande…",
        "explore_local_rag": "Consultation du Répertoire MINESUP et des données Cameroun…",
        "web_search_and_condense": "Vérification des informations actualisées en ligne…",
        "evaluate_options": "Vérification des sources et préparation de la réponse…",
    }

    def __init__(
        self,
        tools: IPESKnowledgeTools,
        web_search: CameroonWebSearchService | None = None,
    ):
        self.tools = tools
        self.web_search = web_search or CameroonWebSearchService(
            embed_fn=getattr(tools.retriever, "embed_fn", None)
        )
        self.graph = self._build_graph()

    def _build_graph(self):
        builder = StateGraph(OrientationState)
        builder.add_node("analyze_profile", self._node_analyze_profile)
        builder.add_node("explore_local_rag", self._node_explore_local_rag)
        builder.add_node("web_search_and_condense", self._node_web_search)
        builder.add_node("evaluate_options", self._node_evaluate_options)

        builder.add_edge(START, "analyze_profile")
        builder.add_conditional_edges(
            "analyze_profile",
            self._route_after_profile,
            {
                "direct": END,
                "explore": "explore_local_rag",
            },
        )
        builder.add_conditional_edges(
            "explore_local_rag",
            self._route_web_search,
            {
                "web_search": "web_search_and_condense",
                "evaluate": "evaluate_options",
            },
        )
        builder.add_edge("web_search_and_condense", "evaluate_options")
        builder.add_edge("evaluate_options", END)
        return builder.compile()

    @staticmethod
    def _has_domain_signal(norm_text: str, filters: dict[str, str]) -> bool:
        """Vérifie si la requête porte réellement sur l'orientation, les études, les écoles ou les métiers au Cameroun."""
        if any(str(v or "").strip() for v in (filters or {}).values()):
            return True
        if re.search(
            r"\b(?:cap|cep|bep|bepc|cqp|dqp|fslc|obc|ide|iut|bac|gce|bts|hnd|cpge|2nde|1ere|3eme)\b",
            norm_text,
        ):
            return True
        domain_markers = (
            "licence", "bachelor", "master", "prepa", "ingenieur",
            "lycee", "college", "seconde",
            "premiere", "troisieme", "form 5", "sixth", "serie", "series", "coefficient",
            "examen", "examens", "bulletin", "moyenne", "redoubl", "echec", "reorientation", "reconversion",
            "revision", "reviser", "sans bac", "sans le bac", "candidat libre", "capacite en droit",
            "minesec", "minedub", "minefop", "minsante", "minfopra", "gce board", "enieg", "eniet",
            "equivalence", "homologation", "authentification", "campus france", "etranger", "visa etudiant",
            "stage", "apprentissage", "alternance", "litteraire", "scientifique", "commercial", "secondaire", "eleve",
            "ipes", "minesup", "ecole", "universite", "universites", "institut", "filiere", "specialite", "diplome",
            "faculte", "polytechnique", "enspy", "enspd", "fmsb", "esstic", "iric", "enam", "enstp", "fasa", "essec", "enset",
            "prix", "tarif", "pension", "frais", "scolarite", "salaire", "emploi", "marche", "metier",
            "classement", "concours", "tutelle", "loi", "decret", "arrete", "informatique", "logiciel",
            "sante", "infirmier", "nursing", "medecine", "pharmacie", "droit", "finance", "comptab",
            "genie", "btp", "logistique", "douane", "agronom", "marketing", "hotellerie", "petrole",
            "yaounde", "douala", "buea", "bamenda", "bafoussam", "dschang", "garoua", "maroua", "kribi",
            "limbe", "kumba", "bertoua", "ebolowa", "ngaoundere", "bangangte", "cameroun", "cameroon",
            "iuc", "iug", "siantou", "jfn", "ucac", "pkfokam", "saint jean", "prepavogt", "biaka",
            "catuc", "udm", "iai", "sup de co", "issty", "iusty", "yibs", "ime", "orient", "etudier",
            "etude", "formation", "parcours", "debouche", "bourse", "campus", "terminale", "probatoire",
            "study", "school", "fee", "tuition", "salary", "career", "job", "degree", "program",
            "contact", "telephone", "site web", "adresse", "quartier", "statistique", "combien d ipes",
        )
        return any(m in norm_text for m in domain_markers)

    @staticmethod
    def _detect_smalltalk(norm_msg: str, filters: dict[str, str]) -> tuple[bool, str]:
        """Détecte les salutations, remerciements, questions d'identité ou questions méta."""
        if any(str(v or "").strip() for v in (filters or {}).values()):
            return False, ""

        stripped = re.sub(r"[^\w\s]", " ", norm_msg).strip()
        stripped = re.sub(r"\s+", " ", stripped)
        if not stripped:
            return True, "greeting"

        if OrientationLangGraph._has_domain_signal(stripped, filters):
            return False, ""

        words = stripped.split()
        greeting_re = re.compile(
            r"^(?:salut|bonjour|bonsoir|coucou|hello|hi|hey|yo|bjr|bsr|slt|cc|wesh|good morning|good afternoon|good evening)"
            r"(?:\s+(?:a tous|tout le monde|scoguide|orientacm|monsieur|madame|mon ami|l ami|ca va|comment ca va|comment tu vas|comment allez vous|how are you|there))?$"
        )
        how_are_you_re = re.compile(r"^(?:ca va|comment ca va|comment tu vas|comment allez vous|how are you|whats up|what s up)$")
        thanks_re = re.compile(
            r"^(?:merci|merci beaucoup|thanks|thank you|thx|ok|okay|d accord|daccord|parfait|super|cool|genial|top|compris|entendu|bien recu|note)$"
        )
        bye_re = re.compile(r"^(?:au revoir|bye|goodbye|a bientot|a plus|ciao|bonne journee|bonne soiree)$")
        who_am_i_re = re.compile(
            r"(?:et moi je suis qui|je suis qui|qui suis je|tu me connais|me connais tu|mon nom|mon profil|who am i|do you know me)"
        )
        meta_re = re.compile(
            r"(?:qui es tu|tu es qui|c est quoi scoguide|c est quoi orientacm|tu fais quoi|que peux tu faire|comment tu fonctionnes|comment tu peux m aider|who are you|what can you do|help|aide moi)$"
        )

        if who_am_i_re.search(stripped):
            return True, "who_am_i"
        if greeting_re.match(stripped) or how_are_you_re.match(stripped):
            return True, "greeting"
        if thanks_re.match(stripped):
            return True, "thanks"
        if bye_re.match(stripped):
            return True, "bye"
        if len(words) <= 10 and meta_re.search(stripped):
            return True, "meta"
        return False, ""

    @staticmethod
    def _route_after_profile(state: OrientationState) -> Literal["direct", "explore"]:
        if state.get("route_mode") in ("smalltalk", "conversational"):
            return "direct"
        return "explore"

    @staticmethod
    def _build_contextual_query(message: str, history: list[dict[str, str]]) -> str:
        """Enrichit une question de suivi courte ('Et à Yaoundé ?', 'Je veux la liste', 'Et les prix ?') avec le sujet du tour précédent."""
        words = tokenize(message)
        norm = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", normalize_text(message))).strip()
        is_short_followup = (
            len(words) <= 5
            and bool(history)
            and (
                norm.startswith(("et ", "quoi ", "combien", "ou ", "quelles ", "quels ", "what about", "and ", "donne ", "liste "))
                or any(
                    p in norm
                    for p in (
                        "ca coute", "leurs ", "cette ecole", "cet ipes", "cette universite", "ces universites",
                        "celui", "celle", "aussi", "la liste", "liste complete", "lesquelles", "lesquels",
                        "les noms", "detaille", "plus d infos", "plus de details", "give me the list",
                        "full list", "which ones", "en prive", "en public",
                    )
                )
            )
        )
        if not is_short_followup:
            return message
        prev_user_msgs = [h.get("content", "") for h in history if h.get("role") == "user"]
        if not prev_user_msgs:
            return message
        prev_topic = prev_user_msgs[-1].strip()
        # Retire l'ancienne ville du tour précédent si le nouveau message change explicitement de ville
        new_city = next((c for c in CAMEROON_CITIES if normalize_text(c) in norm), None)
        if new_city:
            for c in CAMEROON_CITIES:
                if normalize_text(c) != normalize_text(new_city):
                    prev_topic = re.sub(re.escape(c), "", prev_topic, flags=re.IGNORECASE)
                    prev_topic = re.sub(re.escape(normalize_text(c)), "", prev_topic, flags=re.IGNORECASE)
        return f"{prev_topic.strip()} {message}".strip()

    # ------------------------------------------------------------------
    # NŒUD 1 : Analyse du profil, des intentions et du contexte multi-tours
    # ------------------------------------------------------------------
    def _node_analyze_profile(self, state: OrientationState) -> dict[str, Any]:
        message = (state.get("message") or "").strip()
        history = state.get("history") or []
        filters = state.get("filters") or {}
        user_bac = (state.get("user_bac_series") or "").strip()

        norm_msg = normalize_text(message)
        is_smalltalk, smalltalk_kind = self._detect_smalltalk(norm_msg, filters)
        if is_smalltalk:
            lang_st = (
                "en"
                if any(
                    w in norm_msg
                    for w in ("hello", "hi", "hey", "good morning", "good afternoon", "good evening", "thanks", "thank you", "bye", "who are you", "who am i", "do you know me", "what can you do", "help", "how are you")
                )
                else "fr"
            )
            steps = list(state.get("graph_steps") or [])
            steps.append("analyze_profile")
            return {
                "route_mode": "smalltalk",
                "is_smalltalk": True,
                "smalltalk_kind": smalltalk_kind,
                "effective_query": message,
                "profile": {
                    "language": lang_st,
                    "edu_system": "anglophone" if lang_st == "en" else "francophone",
                    "series": None,
                    "performance_level": "standard",
                    "budget_profile": "equilibre",
                    "ville": "",
                    "region": "",
                    "diplome": "",
                    "langue_filter": "",
                    "intents": ["smalltalk"],
                    "primary_intent": "smalltalk",
                },
                "needs_web_search": False,
                "web_search_reason": "",
                "sources": [],
                "tools_used": [],
                "candidate_options": [],
                "best_option": None,
                "grounding_gaps": [],
                "decision_brief": "",
                "graph_steps": steps,
            }

        effective_query = self._build_contextual_query(message, history)
        norm_eff = normalize_text(effective_query)

        # Si ni le message courant ni la requête contextualisée ne contiennent de signal métier orientation/études/IPES,
        # basculer en mode conversationnel direct (pas de RAG ni recherche web sur du hors-sujet).
        if not self._has_domain_signal(norm_eff, filters):
            msg_tokens = set(re.findall(r"[a-z]+", norm_msg))
            lang_conv = "en" if len(msg_tokens & ENGLISH_HINTS) >= 2 else "fr"
            steps = list(state.get("graph_steps") or [])
            steps.append("analyze_profile")
            return {
                "route_mode": "conversational",
                "is_smalltalk": False,
                "smalltalk_kind": "",
                "effective_query": message,
                "profile": {
                    "language": lang_conv,
                    "edu_system": "anglophone" if lang_conv == "en" else "francophone",
                    "series": None,
                    "performance_level": "standard",
                    "budget_profile": "equilibre",
                    "ville": "",
                    "region": "",
                    "diplome": "",
                    "langue_filter": "",
                    "intents": ["conversational"],
                    "primary_intent": "conversational",
                },
                "needs_web_search": False,
                "web_search_reason": "",
                "sources": [],
                "tools_used": [],
                "candidate_options": [],
                "best_option": None,
                "grounding_gaps": [],
                "decision_brief": "",
                "graph_steps": steps,
            }

        recent_user_text = " ".join(
            h.get("content", "") for h in history[-4:] if h.get("role") == "user"
        )
        combined = f"{recent_user_text} {message} {user_bac}".strip()
        norm_all = normalize_text(combined)

        # Langue de réponse
        msg_tokens = set(re.findall(r"[a-z]+", norm_msg))
        en_hits = len(msg_tokens & ENGLISH_HINTS)
        fr_hits = len(
            msg_tokens
            & {"je", "veux", "quelles", "quels", "pour", "faire", "dans", "avec", "mon", "ma", "bac", "ecole", "filiere", "prix", "salaires", "parcours", "combien", "donne"}
        )
        language = "en" if en_hits > fr_hits and en_hits >= 2 else "fr"

        # Sous-système éducatif camerounais
        anglo_markers = ("gce", "a-level", "a level", "o-level", "hnd", "buea", "bamenda", "limbe", "kumba", "bachelor", "anglophone")
        franco_markers = ("bac", "terminale", "tle", "bts", "licence pro", "cpge", "prepa", "francophone")
        has_anglo = any(m in norm_all for m in anglo_markers) or normalize_text(filters.get("langue", "")) == "anglais"
        has_franco = any(m in norm_all for m in franco_markers) or normalize_text(filters.get("langue", "")) == "francais"
        if normalize_text(filters.get("langue", "")) == "bilingue" or "bilingu" in norm_all or (has_anglo and has_franco):
            edu_system = "bilingue"
        elif has_anglo or language == "en":
            edu_system = "anglophone"
        else:
            edu_system = "francophone"

        # Série Bac / GCE
        series = None
        if re.search(r"\bgce\b|\ba[\-\s]?level\b", norm_all):
            series = "GCE A-Level"
        else:
            m_ser = re.search(
                r"\b(?:bac(?:calaureat)?|terminale|tle|serie)\s*(ti|stt|a\d?|c|d|e|f\d?|g\d?)\b",
                norm_all,
            )
            if m_ser:
                series = f"Bac {m_ser.group(1).upper()}"

        # Performance académique
        if any(re.search(p, norm_all) for p in HIGH_PERF_PATTERNS):
            performance_level = "elevee"
        elif re.search(r"\b(?:10|11)\s*/\s*20\b|\bpassable\b|\b2\s*papers?\b|\bdifficulte\b", norm_all):
            performance_level = "moderee"
        else:
            performance_level = "standard"

        # Sensibilité budgétaire
        if any(re.search(p, norm_all) for p in MODERATE_BUDGET_PATTERNS):
            budget_profile = "economique"
        elif any(re.search(p, norm_all) for p in HIGH_BUDGET_PATTERNS):
            budget_profile = "eleve_excellence"
        else:
            budget_profile = "equilibre"

        # Détection fiable des campus / universités d'État (y compris fautes courantes : "ngo ekele", "yaounde 1")
        norm_clean_eff = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", norm_eff)).strip()
        norm_clean_msg = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", norm_msg)).strip()

        public_campus_map: tuple[tuple[str, str, str], ...] = (
            (r"\b(?:ngoa?\s*ekell?e|universites?\s+(?:de\s+)?yaounde\s*(?:1|i)\b|uy1\b|enspy\b|fmsb\b)", "Université de Yaoundé I", "Yaoundé"),
            (r"\b(?:universites?\s+(?:de\s+)?yaounde\s*(?:2|ii)\b|uy2\b|esstic\b|iric\b|campus\s+de\s+soa\b)", "Université de Yaoundé II", "Yaoundé"),
            (r"\b(?:universites?\s+(?:de\s+)?douala|enspd\b|essec\s+douala)", "Université de Douala", "Douala"),
            (r"\b(?:universites?\s+(?:de\s+)?dschang|fasa\b|iut\s*fv)", "Université de Dschang", "Dschang"),
            (r"\b(?:universites?\s+(?:de\s+)?ngaoundere|ensai\b|egcim\b)", "Université de Ngaoundéré", "Ngaoundéré"),
            (r"\b(?:universites?\s+(?:de\s+)?buea|university\s+of\s+buea|asti\s+buea)", "Université de Buea", "Buea"),
            (r"\b(?:universites?\s+(?:de\s+)?bamenda|university\s+of\s+bamenda|bambili\b|nahpi\b)", "Université de Bamenda", "Bamenda"),
            (r"\b(?:universites?\s+(?:de\s+)?maroua|enspm\b)", "Université de Maroua", "Maroua"),
            (r"\b(?:universites?\s+(?:de\s+)?bertoua)", "Université de Bertoua", "Bertoua"),
            (r"\b(?:universites?\s+d\s*ebolowa)", "Université d'Ebolowa", "Ebolowa"),
            (r"\b(?:universites?\s+(?:de\s+)?garoua)", "Université de Garoua", "Garoua"),
        )
        matched_public_univ = ""
        matched_public_city = ""
        for pat, univ_label, univ_city in public_campus_map:
            if re.search(pat, norm_clean_eff):
                matched_public_univ = univ_label
                matched_public_city = univ_city
                break

        # Ville / Région / Diplôme (priorité au message courant, puis au contexte effectif)
        ville = (filters.get("ville") or "").strip()
        if not ville:
            for candidate_city in CAMEROON_CITIES:
                if re.search(rf"\b{re.escape(normalize_text(candidate_city))}\b", norm_clean_msg):
                    ville = candidate_city
                    break
        if not ville and effective_query != message:
            for candidate_city in CAMEROON_CITIES:
                if re.search(rf"\b{re.escape(normalize_text(candidate_city))}\b", norm_clean_eff):
                    ville = candidate_city
                    break
        if not ville and matched_public_city:
            ville = matched_public_city

        region = (filters.get("region") or "").strip()
        if not region and not ville:
            ambiguous_regions = {"est", "centre", "nord", "sud", "ouest"}
            for reg_name in sorted(self.tools.by_region_city.keys(), key=len, reverse=True):
                rn = normalize_text(reg_name)
                if rn in ambiguous_regions:
                    # Évite les faux positifs comme "est-ce que" -> région "Est" ou "au centre de" -> "Centre"
                    if re.search(
                        rf"\b(?:region\s+(?:du\s+|de\s+l\s+|de\s+)?|dans\s+l\s+|dans\s+le\s+|a\s+l\s+|au\s+){re.escape(rn)}\b",
                        norm_clean_msg,
                    ):
                        region = reg_name
                        break
                elif re.search(rf"\b{re.escape(rn)}\b", norm_clean_msg):
                    region = reg_name
                    break

        diplome = (filters.get("diplome") or "").strip()
        if not diplome:
            for dip_kw, dip_val in (
                ("cpge", "CPGE"),
                ("classes preparatoires", "CPGE"),
                ("prepa", "CPGE"),
                ("hnd", "HND"),
                ("bts", "BTS"),
                ("licence", "Licence Professionnelle"),
                ("bachelor", "Licence"),
                ("master", "Master"),
                ("ingenieur", "Ingénieur"),
                ("engineering", "Ingénieur"),
            ):
                if dip_kw in norm_eff:
                    diplome = dip_val
                    break

        # Détection fine des intentions (pour ne faire ni trop, ni trop peu)
        intents: list[str] = []
        mentions_known_school = any(alias in norm_eff for alias, _ in KNOWN_SCHOOL_ALIASES)
        mentions_public_univ_name = bool(matched_public_univ) or bool(
            re.search(
                r"\b(?:enam|enstp|sup\s*ptic|issea|fmsb|fmsp|enset)\b",
                norm_clean_eff,
            )
        )
        asks_public_univ = mentions_public_univ_name or bool(
            re.search(
                r"\b(?:"
                r"universites?\s+d\s+etats?"
                r"|universites?\s+publi?ques?"
                r"|publi?ques?\s+et\s+privee?s?"
                r"|privee?s?\s+et\s+publi?ques?"
                r"|privee?s?\s+et\s+pubi?cs?"
                r"|pubi?cs?\s+et\s+privee?s?"
                r"|public\s+universit\w*"
                r"|state\s+universit\w*"
                r"|grandes?\s+ecoles?\s+publi?ques?"
                r"|etablissements?\s+publics?"
                r")\b",
                norm_clean_eff,
            )
        )
        asks_private_or_ipes = bool(re.search(r"\b(?:ipes|privee?s?|private)\b", norm_clean_eff))
        asks_univ_list = bool(
            re.search(r"\b(?:liste|listes|lister|combien|toutes|panorama|repertoire|list)\b", norm_clean_eff)
        ) and bool(re.search(r"\b(?:universites?|etablissements?|ecoles?|ipes|universit\w*)\b", norm_clean_eff))

        asks_specific_school = mentions_known_school or (
            not asks_public_univ
            and not asks_univ_list
            and bool(re.search(r"\b(?:fiche|contact|contacts|telephone|numero|adresse|site web)\b", norm_clean_msg))
        )
        asks_tarifs = any(k in norm_clean_msg for k in ("prix", "tarif", "pension", "frais", "scolarite", "cout", "budget", "tuition", "fee", "combien"))
        asks_classement = any(k in norm_clean_msg for k in ("classement", "meilleur", "meilleure", "meilleures", "top", "ranking", "best", "palmes"))
        asks_market = any(k in norm_clean_msg for k in ("marche", "emploi", "salaire", "salaires", "metier", "debouche", "salary", "job", "career"))
        asks_legal = any(k in norm_clean_msg for k in ("loi", "decret", "arrete", "tutelle", "credit", "lmd", "reglement", "cnesp", "agrement", "condition"))
        asks_orientation = any(
            k in norm_clean_msg
            for k in ("orient", "parcours", "choisir", "etudier", "meilleure option", "que faire", "quoi faire", "hesite", "recommand", "conseil", "study", "choose")
        ) or bool(series and not ((asks_specific_school or asks_public_univ or asks_univ_list) and not any(k in norm_clean_msg for k in ("orient", "parcours", "choisir", "que faire", "quoi faire", "recommand", "conseil"))))

        asks_school_guidance = bool(
            re.search(
                r"\b(?:"
                r"bepc|cep|cap|bep|cqp|dqp|fslc|lycee|college|seconde|2nde|premiere|1ere|troisieme|3eme|form\s*5|sixth"
                r"|choisir\s+(?:ma|sa|une)\s+serie|quelle\s+serie|changer\s+de\s+serie"
                r"|sans\s+(?:le\s+)?bac|echec\s+au\s+(?:bac|probatoire|bepc)|echoue|redoubl\w*|candidat\s+libre|capacite\s+en\s+droit"
                r"|minefop|minesec|minedub|obc|gce\s+board|enieg|eniet|reorientation|reconversion"
                r"|bourse|bourses|scholarship|campus\s+france|daad|chevening|etudier\s+a\s+l\s+etranger|etranger"
                r"|equivalence|homologation|authentification|reviser|revision|methode\s+de\s+travail|reussir\s+(?:le|mon|son)\s+(?:bac|bepc|probatoire|gce|concours)"
                r"|concours\s+(?:de\s+la\s+|du\s+|d\s+)?(?:fonction\s+publique|police|gendarmerie|armee|minsante|ide|infirmier|enieg|enam|enstp|sup\s*ptic|fmsb|enspy|ens|enset|iric|esstic|emia)"
                r")\b",
                norm_clean_eff,
            )
        )
        is_pure_prebac_or_procedure = asks_school_guidance and not (
            asks_private_or_ipes or mentions_known_school or bool(diplome)
        )

        is_univ_panorama = asks_public_univ or (asks_univ_list and not asks_specific_school and not diplome)
        public_only = bool(asks_public_univ and not asks_private_or_ipes and not mentions_known_school)
        includes_public = bool(asks_public_univ or asks_univ_list)
        includes_private = bool(asks_private_or_ipes or (asks_univ_list and not asks_public_univ))

        if asks_school_guidance:
            intents.append("orientation_scolaire")
        if is_univ_panorama:
            intents.append("universites_panorama")
        if asks_specific_school:
            intents.append("ecole_precise")
        if asks_tarifs:
            intents.append("tarifs")
        if asks_classement:
            intents.append("classement")
        if asks_market:
            intents.append("marche_emploi")
        if asks_legal:
            intents.append("reglementation")
        if asks_orientation or not intents:
            intents.append("orientation_parcours")

        # Intention primaire : détermine si on doit présenter une comparaison multi-parcours ou une réponse directe ciblée
        if is_pure_prebac_or_procedure and not (asks_public_univ and not asks_school_guidance):
            primary_intent = "orientation_scolaire"
        elif "universites_panorama" in intents and (bool(matched_public_univ) or not asks_orientation):
            primary_intent = "universites_panorama"
        elif "orientation_parcours" in intents and not (
            len(intents) == 2 and "ecole_precise" in intents and re.search(r"\b(?:fiche|contact|telephone|numero|site)\b", norm_clean_msg)
        ):
            primary_intent = "orientation_parcours"
        elif "ecole_precise" in intents:
            primary_intent = "ecole_precise"
        elif "reglementation" in intents:
            primary_intent = "reglementation"
        elif "tarifs" in intents:
            primary_intent = "tarifs"
        elif "marche_emploi" in intents:
            primary_intent = "marche_emploi"
        elif "classement" in intents:
            primary_intent = "classement"
        else:
            primary_intent = intents[0]

        enable_web = state.get("enable_web_search", Config.ENABLE_WEB_SEARCH)
        wants_fresh_web = any(k in norm_msg for k in WEB_TRIGGER_KEYWORDS)
        needs_web = bool(enable_web and (wants_fresh_web or state.get("force_web_search")))
        web_reason = (
            "Recherche web activée par l'utilisateur pour vérifier les informations actualisées en ligne."
            if state.get("force_web_search") and needs_web
            else (
                "Recherche d'informations actualisées (prix, classements, concours, marché de l'emploi ou actualités)."
                if needs_web
                else ""
            )
        )

        profile = {
            "language": language,
            "edu_system": edu_system,
            "series": series,
            "performance_level": performance_level,
            "budget_profile": budget_profile,
            "ville": ville,
            "region": region,
            "diplome": diplome,
            "langue_filter": (filters.get("langue") or "").strip(),
            "intents": intents,
            "primary_intent": primary_intent,
            "public_only": public_only,
            "includes_public": includes_public,
            "includes_private": includes_private,
            "mentions_public_univ_name": mentions_public_univ_name,
            "matched_public_univ": matched_public_univ,
            "is_pure_prebac_or_procedure": is_pure_prebac_or_procedure,
        }

        steps = list(state.get("graph_steps") or [])
        steps.append("analyze_profile")
        return {
            "route_mode": "domain",
            "is_smalltalk": False,
            "smalltalk_kind": "",
            "effective_query": effective_query,
            "profile": profile,
            "needs_web_search": needs_web,
            "web_search_reason": web_reason,
            "graph_steps": steps,
        }

    # ------------------------------------------------------------------
    # NŒUD 2 : Exploration locale ciblée par intention (RAG Hybride + IPES)
    # ------------------------------------------------------------------
    def _node_explore_local_rag(self, state: OrientationState) -> dict[str, Any]:
        query = (state.get("effective_query") or state.get("message") or "").strip()
        profile = state.get("profile") or {}
        ville = profile.get("ville", "")
        region = profile.get("region", "")
        diplome = profile.get("diplome", "")
        langue_flt = profile.get("langue_filter", "")
        intents = profile.get("intents") or []
        primary_intent = profile.get("primary_intent", "orientation_parcours")

        tools_used: list[dict[str, Any]] = []
        sources: list[dict[str, Any]] = []

        # 1. Recherche hybride principale (ChromaDB + BM25+)
        deep = bool(state.get("deep_analysis"))
        if primary_intent == "reglementation" and "orientation_parcours" not in intents:
            rag_doc_type = "legal_text"
        elif primary_intent == "universites_panorama":
            rag_doc_type = "public_and_private_universities"
        elif primary_intent == "orientation_scolaire":
            rag_doc_type = "school_orientation_guide"
        else:
            rag_doc_type = ""
        rag_res = self.tools.search_knowledge_base(
            query=query,
            doc_type=rag_doc_type,
            region=region,
            ville=ville,
            diplome=diplome,
            top_k=9 if deep else 6,
        )
        local_rag_hits = rag_res.get("passages", [])
        tools_used.append({"tool": "search_knowledge_base", "args": {"query": query, "doc_type": rag_doc_type, "ville": ville, "region": region, "diplome": diplome}})

        # 1b. Recherche ciblée Universités d'État, Grandes Écoles publiques & Panorama Public/Privé
        public_univ_hits: list[dict[str, Any]] = []
        if (
            "universites_panorama" in intents
            or profile.get("includes_public")
            or primary_intent == "orientation_parcours"
            or deep
        ):
            pub_top_k = 4 if ("universites_panorama" in intents or deep) else 2
            matched_pub_name = (profile.get("matched_public_univ") or "").strip()
            pub_query = f"{matched_pub_name} {query}".strip() if matched_pub_name else query
            pub_res = self.tools.search_knowledge_base(
                query=pub_query,
                doc_type="public_and_private_universities",
                region="",
                ville=ville if (matched_pub_name or profile.get("mentions_public_univ_name")) else "",
                top_k=pub_top_k,
            )
            public_univ_hits = list(pub_res.get("passages", []))
            seen_pub_ids = {h.get("chunk_id") for h in public_univ_hits}

            # Garantit la fiche dédiée si une université d'État précise a été identifiée (ex. "ngo ekele" -> UY1)
            if matched_pub_name:
                exact_pub = self.tools.search_knowledge_base(
                    query=f"Université d'État {matched_pub_name}",
                    doc_type="public_and_private_universities",
                    top_k=2,
                )
                for hit in exact_pub.get("passages", []):
                    cid = hit.get("chunk_id")
                    if cid and cid not in seen_pub_ids and normalize_text(matched_pub_name) in normalize_text(hit.get("title", "")):
                        public_univ_hits.insert(0, hit)
                        seen_pub_ids.add(cid)

            # Garantit la présence de la liste complète des 11 Universités d'État si l'utilisateur demande la liste
            if "universites_panorama" in intents and not profile.get("mentions_public_univ_name"):
                guaranteed_queries = []
                if profile.get("includes_public", True):
                    guaranteed_queries.append("Liste officielle complète des 11 Universités d'État publiques du Cameroun")
                if profile.get("includes_private"):
                    guaranteed_queries.append("Panorama complet des universités au Cameroun Universités Privées et 413 IPES")
                for gq in guaranteed_queries:
                    g_res = self.tools.search_knowledge_base(
                        query=gq,
                        doc_type="public_and_private_universities",
                        top_k=2,
                    )
                    for hit in g_res.get("passages", []):
                        cid = hit.get("chunk_id")
                        if cid and cid not in seen_pub_ids:
                            public_univ_hits.insert(0, hit)
                            seen_pub_ids.add(cid)
            tools_used.append({"tool": "search_knowledge_base", "args": {"query": query, "doc_type": "public_and_private_universities"}})

        # 1c. Guide complet d'orientation scolaire au Cameroun (Secondaire, Séries, MINEFOP, Concours, Bourses, Équivalences)
        school_guide_hits: list[dict[str, Any]] = []
        if (
            "orientation_scolaire" in intents
            or primary_intent in ("orientation_scolaire", "orientation_parcours")
            or deep
        ):
            sg_res = self.tools.search_knowledge_base(
                query=query,
                doc_type="school_orientation_guide",
                top_k=4 if (primary_intent == "orientation_scolaire" or deep) else 2,
            )
            school_guide_hits = list(sg_res.get("passages", []))
            if school_guide_hits:
                tools_used.append({"tool": "search_knowledge_base", "args": {"query": query, "doc_type": "school_orientation_guide"}})

        # 2. Recherche ciblée Marché de l'emploi (uniquement si pertinent)
        market_hits: list[dict[str, Any]] = []
        if "marche_emploi" in intents or primary_intent == "orientation_parcours" or deep:
            mkt = self.tools.search_knowledge_base(query=query, doc_type="market_career", top_k=3 if deep else 2)
            market_hits = mkt.get("passages", [])

        # 3. Recherche ciblée Tarifs & Classements (uniquement si pertinent)
        tuition_hits: list[dict[str, Any]] = []
        if any(i in intents for i in ("tarifs", "classement", "ecole_precise")) or primary_intent == "orientation_parcours" or deep:
            tui = self.tools.search_knowledge_base(query=query, doc_type="tuition_and_rankings", top_k=4 if deep else 3)
            tuition_hits = tui.get("passages", [])
            if "reglementation" in intents or "classement" in intents or deep:
                upd = self.tools.search_knowledge_base(query=query, doc_type="minesup_update", top_k=1)
                tuition_hits.extend(upd.get("passages", []))

        # 4. Fiche détaillée si une école précise est visée
        ipes_detail = None
        norm_q = normalize_text(query)
        if "ecole_precise" in intents:
            for alias, lookup_key in KNOWN_SCHOOL_ALIASES:
                if alias in norm_q:
                    det = self.tools.get_ipes_details(lookup_key)
                    if isinstance(det, dict) and "id" in det:
                        ipes_detail = det
                        tools_used.append({"tool": "get_ipes_details", "args": {"ipes_id_ou_nom": lookup_key}})
                        break
            if ipes_detail is None:
                # Tente de résoudre un nom d'établissement directement cité
                m_school = re.search(
                    r"(?:institut|ecole|universite|higher institute|college|school)\s+[a-z0-9\s'\-]{3,50}",
                    norm_q,
                )
                if m_school:
                    det = self.tools.get_ipes_details(m_school.group(0).strip())
                    if isinstance(det, dict) and "id" in det:
                        ipes_detail = det
                        tools_used.append({"tool": "get_ipes_details", "args": {"ipes_id_ou_nom": m_school.group(0).strip()}})

        # 5. Recherche structurée sur les 413 IPES (évitée pour la réglementation, les questions purement Universités d'État ou pré-Bac/démarches)
        ipes_matches: list[dict[str, Any]] = []
        skip_ipes = (
            primary_intent == "reglementation"
            or bool(profile.get("public_only"))
            or bool(profile.get("is_pure_prebac_or_procedure"))
        )
        if not skip_ipes:
            kw_clean = " ".join(
                t
                for t in tokenize(query)
                if t
                not in {
                    "prix", "tarif", "tarifs", "pension", "frais", "scolarite", "classement",
                    "meilleur", "meilleure", "meilleures", "marche", "emploi", "salaire", "salaires",
                    "parcours", "cameroun", "cameroon", "cameourn", "orienter", "orientation", "conseil", "option",
                    "yaounde", "douala", "buea", "bamenda", "bafoussam", "garoua", "maroua", "kribi",
                    "bertoua", "ebolowa", "dschang", "ngaoundere",
                    "bts", "hnd", "licence", "master", "bac", "terminale", "gce", "level",
                    "combien", "coute", "donne", "donner", "fiche", "contact", "contacts", "telephone", "numero",
                    "budget", "petit", "moyen", "abordable", "mention", "tres", "bien", "2025", "2026",
                    "liste", "listes", "lister", "list", "universite", "universites", "university", "universities",
                    "etat", "etats", "public", "pubic", "publique", "publiques", "prive", "privee", "privees", "private",
                    "ipes", "toutes", "tous", "etablissement", "etablissements", "superieur", "enseignement",
                    "moi", "veut", "veux", "detail", "details", "info", "infos", "panorama", "repertoire",
                }
            )
            allow_unfiltered_ipes = not (primary_intent == "universites_panorama" and not kw_clean and not diplome)
            if kw_clean or (allow_unfiltered_ipes and (ville or region or diplome or langue_flt)):
                ipes_res = self.tools.search_ipes(
                    mot_cle=kw_clean,
                    region=region,
                    ville=ville,
                    diplome=diplome,
                    langue=langue_flt,
                    limit=12 if deep else 8,
                )
                ipes_matches = ipes_res.get("resultats", [])
                # Si l'utilisateur demandait une école inexistante/précise et aucun résultat n'est trouvé,
                # ne pas faire un repli générique qui renverrait des écoles sans rapport !
                if not ipes_matches and "ecole_precise" not in intents and (ville or region or diplome):
                    ipes_res = self.tools.search_ipes(
                        mot_cle="",
                        region=region,
                        ville=ville,
                        diplome=diplome,
                        langue=langue_flt,
                        limit=6,
                    )
                    ipes_matches = ipes_res.get("resultats", [])
                tools_used.append({"tool": "search_ipes", "args": {"mot_cle": kw_clean, "ville": ville, "region": region, "diplome": diplome}})

        # Collecte des sources strictement pertinentes
        seen_src_ids: set[str] = set()
        if ipes_detail:
            seen_src_ids.add(ipes_detail["id"])
            sources.append({
                "type": "ipes",
                "id": ipes_detail["id"],
                "title": ipes_detail.get("denomination", ""),
                "subtitle": f"{ipes_detail.get('ville', '')} ({ipes_detail.get('region', '')})",
            })
        if not (primary_intent == "ecole_precise" and ipes_detail is not None) and not profile.get("public_only"):
            for r in ipes_matches[:6]:
                rid = r.get("id", "")
                if rid and rid not in seen_src_ids:
                    seen_src_ids.add(rid)
                    sources.append({
                        "type": "ipes",
                        "id": rid,
                        "title": r.get("denomination", ""),
                        "subtitle": f"{r.get('ville', '')} ({r.get('region', '')}) — {', '.join(r.get('diplomes_offerts', []))}",
                    })
        rag_source_pool = (
            (public_univ_hits[:3] + tuition_hits[:2])
            if primary_intent == "universites_panorama"
            else (
                (school_guide_hits[:3] + public_univ_hits[:1])
                if primary_intent == "orientation_scolaire"
                else (school_guide_hits[:1] + public_univ_hits[:2] + local_rag_hits[:3] + tuition_hits[:2] + market_hits[:2])
            )
        )
        for p in rag_source_pool:
            cid = p.get("chunk_id", "")
            if cid in seen_src_ids:
                continue
            if p.get("doc_type") in (
                "school_orientation_guide",
                "public_and_private_universities",
                "legal_text",
                "market_career",
                "tuition_and_rankings",
                "minesup_update",
                "statistics",
            ):
                seen_src_ids.add(cid)
                sources.append({
                    "type": p.get("doc_type", "chunk"),
                    "id": cid,
                    "title": p.get("title", ""),
                    "subtitle": f"score={p.get('score', '')}",
                })

        needs_web = bool(state.get("needs_web_search"))
        if (
            not needs_web
            and state.get("enable_web_search", Config.ENABLE_WEB_SEARCH)
            and len(local_rag_hits) < 2
            and len(public_univ_hits) == 0
            and len(school_guide_hits) == 0
            and len(ipes_matches) == 0
            and ipes_detail is None
        ):
            needs_web = True

        steps = list(state.get("graph_steps") or [])
        steps.append("explore_local_rag")
        return {
            "local_rag_hits": local_rag_hits,
            "public_univ_hits": public_univ_hits,
            "school_guide_hits": school_guide_hits,
            "market_hits": market_hits,
            "tuition_hits": tuition_hits,
            "ipes_matches": ipes_matches,
            "ipes_detail": ipes_detail,
            "sources": sources,
            "tools_used": tools_used,
            "needs_web_search": needs_web,
            "graph_steps": steps,
        }

    @staticmethod
    def _route_web_search(state: OrientationState) -> Literal["web_search", "evaluate"]:
        if state.get("needs_web_search") and state.get("enable_web_search", Config.ENABLE_WEB_SEARCH):
            return "web_search"
        return "evaluate"

    # ------------------------------------------------------------------
    # NŒUD 3 : Recherche Web Temps Réel & Condensation Sémantique
    # ------------------------------------------------------------------
    def _node_web_search(self, state: OrientationState) -> dict[str, Any]:
        query = (state.get("effective_query") or state.get("message") or "").strip()
        profile = state.get("profile") or {}
        lang = profile.get("language", "fr")
        matched_pub = (profile.get("matched_public_univ") or "").strip()
        web_query = (
            f"{matched_pub} {query}".strip()
            if matched_pub and normalize_text(matched_pub) not in normalize_text(query)
            else query
        )

        web_data = self.web_search.search_and_condense(web_query, system_lang=lang, top_k=4)
        web_results = web_data.get("results", [])
        condensed = web_data.get("condensed_summary", "")

        sources = list(state.get("sources") or [])
        tools_used = list(state.get("tools_used") or [])
        if web_results:
            tools_used.append({
                "tool": "web_semantic_search",
                "args": {"query": web_data.get("query", query), "hits": len(web_results)},
            })
            for idx, wr in enumerate(web_results[:3], 1):
                sources.append({
                    "type": "web",
                    "id": f"web-{idx}-{wr.get('domain', '')}",
                    "title": f"{wr.get('title', 'Web')[:44]}",
                    "subtitle": wr.get("url", ""),
                    "url": wr.get("url", ""),
                })

        steps = list(state.get("graph_steps") or [])
        steps.append("web_search_and_condense")
        return {
            "web_results": web_results,
            "web_condensed_summary": condensed,
            "sources": sources,
            "tools_used": tools_used,
            "graph_steps": steps,
        }

    # ------------------------------------------------------------------
    # NŒUD 4 : Évaluation multi-options + Garde-fou Anti-Hallucination
    # ------------------------------------------------------------------
    def _node_evaluate_options(self, state: OrientationState) -> dict[str, Any]:
        profile = state.get("profile") or {}
        edu_system = profile.get("edu_system", "francophone")
        perf = profile.get("performance_level", "standard")
        budget = profile.get("budget_profile", "equilibre")
        series = profile.get("series") or ""
        diplome = profile.get("diplome") or ""
        primary_intent = profile.get("primary_intent", "orientation_parcours")
        intents = profile.get("intents") or []
        ipes_matches = state.get("ipes_matches") or []
        ipes_detail = state.get("ipes_detail")
        public_univ_hits = state.get("public_univ_hits") or []
        school_guide_hits = state.get("school_guide_hits") or []
        market_hits = state.get("market_hits") or []
        tuition_hits = state.get("tuition_hits") or []
        local_rag_hits = state.get("local_rag_hits") or []
        web_summary = state.get("web_condensed_summary") or ""

        is_sci = any(k in series.upper() for k in ("C", "D", "E", "F", "TI")) or "GCE" in series.upper()
        is_anglo = edu_system == "anglophone"
        is_bilingual = edu_system == "bilingue"

        short_label = "HND (2 ans) → Top-up Bachelor / B-Tech (1 an)" if is_anglo else (
            "BTS / HND Bilingue (2 ans) → Licence Professionnelle (1 an)" if is_bilingual
            else "BTS (2 ans) → Licence Professionnelle (1 an)"
        )
        direct_lmd_label = "Bachelor / B.Sc / B.Eng direct (3 à 4 ans LMD)" if is_anglo else (
            "Licence Professionnelle / Bachelor direct (3 ans LMD)"
        )
        excellence_label = "CPGE (2 ans) ou Cycle Ingénieur / Grande École (5 ans)"

        options: list[dict[str, Any]] = [
            {
                "id": "voie_courte_pro",
                "nom": short_label,
                "duree": "2 à 3 ans",
                "budget_estime": "250 000 à 450 000 FCFA/an (BTS/HND) puis 400 000 à 650 000 FCFA (L3)",
                "systeme": edu_system,
                "points_forts": "Insertion rapide sur le marché camerounais, coût maîtrisé, diplôme national MINESUP sécurisé + passerelle vers Licence Pro / Master.",
                "score": 82,
            },
            {
                "id": "voie_lmd_direct",
                "nom": direct_lmd_label,
                "duree": "3 ans (180 crédits LMD)",
                "budget_estime": "400 000 à 800 000 FCFA/an (jusqu'à 1 200 000 FCFA en écoles internationales)",
                "systeme": edu_system,
                "points_forts": "Progression académique continue reconnue à l'international (LMD), accès direct au Master Professionnel ou MBA.",
                "score": 78,
            },
            {
                "id": "voie_excellence_cpge_ingenieur",
                "nom": excellence_label,
                "duree": "5 ans (2 ans CPGE + 3 ans Ingénieur / Grande École)",
                "budget_estime": "1 200 000 à 2 500 000 FCFA/an (PrépaVogt, ISJ, UCAC-ICAM, PKFokam, IUC 3IL)",
                "systeme": "bilingue / international",
                "points_forts": "Formation hautement sélective, doubles diplômes et mobilités internationales, salaires d'entrée parmi les plus élevés au Cameroun et à l'étranger.",
                "score": 74,
            },
        ]

        dip_norm = normalize_text(diplome)
        wants_short_diploma = dip_norm in ("bts", "hnd")
        wants_lmd_diploma = any(k in dip_norm for k in ("licence", "bachelor", "master"))
        wants_excellence_diploma = any(k in dip_norm for k in ("cpge", "ingenieur"))

        for opt in options:
            if opt["id"] == "voie_courte_pro":
                if budget == "economique":
                    opt["score"] += 14
                if perf == "moderee":
                    opt["score"] += 10
                if wants_short_diploma:
                    opt["score"] += 20
                if is_bilingual:
                    opt["score"] += 4
            elif opt["id"] == "voie_lmd_direct":
                if is_anglo:
                    opt["score"] += 6
                if wants_lmd_diploma:
                    opt["score"] += 18
                if budget == "equilibre":
                    opt["score"] += 5
            elif opt["id"] == "voie_excellence_cpge_ingenieur":
                if perf == "elevee" and not wants_short_diploma:
                    opt["score"] += 16
                if is_sci and not wants_short_diploma and not is_anglo:
                    opt["score"] += 6
                if budget == "eleve_excellence":
                    opt["score"] += 14
                if budget == "economique" or wants_short_diploma:
                    opt["score"] -= 14
                if wants_excellence_diploma:
                    opt["score"] += 20

            opt["score"] = max(40, min(99, opt["score"]))

        options.sort(key=lambda o: -o["score"])
        best_option = options[0]

        # Détection explicite des données absentes (Garde-fou Anti-Hallucination)
        grounding_gaps: list[str] = []
        if "ecole_precise" in intents and ipes_detail is None and not ipes_matches and not web_summary:
            grounding_gaps.append(
                "AUCUN établissement correspondant n'a été trouvé dans le Répertoire officiel MINESUP 2022 ni dans les résultats web : "
                "NE DEVINE RIEN (ni téléphone, ni adresse, ni frais, ni agrément). Indique honnêtement que cet établissement n'apparaît pas dans les données vérifiées et invite à vérifier son agrément sur minesup.gov.cm."
            )
        if ipes_detail and not ipes_detail.get("frais_scolarite_indicatifs") and "tarifs" in intents and not web_summary:
            grounding_gaps.append(
                f"Les frais de scolarité exacts de {ipes_detail['denomination']} ne sont pas publiés dans nos sources : "
                "n'invente aucun montant spécifique pour cette école, cite uniquement les fourchettes nationales indicatives et fournis ses contacts officiels."
            )
        if not ipes_matches and ipes_detail is None and not public_univ_hits and not school_guide_hits and primary_intent == "orientation_parcours":
            grounding_gaps.append(
                "Aucun IPES ne correspond exactement à la combinaison stricte de filtres demandée : "
                "dis-le clairement sans inventer d'école et propose d'élargir la ville ou le diplôme."
            )

        # Assemblage du dossier strictement adapté à l'intention demandée
        brief_parts: list[str] = [
            "=== INTENTION & PROFIL ===",
            f"- Intention principale : {primary_intent} (toutes : {', '.join(intents)})",
            f"- Requête contextualisée : {state.get('effective_query', state.get('message', ''))}",
            f"- Système : {edu_system} | Langue : {profile.get('language', 'fr')} | Série : {series or 'Non précisée'} | Perf : {perf} | Budget : {budget}",
            f"- Filtres détectés : ville={profile.get('ville') or 'Toutes'}, région={profile.get('region') or 'Toutes'}, diplôme={diplome or 'Tous'}",
        ]
        user_info_ctx = state.get("user_info") or {}
        if isinstance(user_info_ctx, dict) and user_info_ctx.get("student_orientation_summary"):
            brief_parts.append(f"- Dossier scolaire enregistré : {user_info_ctx['student_orientation_summary']}")
        elif not user_info_ctx:
            brief_parts.append(
                "- Mode session : INVITÉ (accès complet aux informations sur les écoles, universités, filières, concours et démarches ; "
                "pour un bilan personnalisé avec notes/budget/KPIs et recommandations ciblées, invite brièvement en 1 ligne à créer un compte gratuit ScoGuide)."
            )

        if grounding_gaps:
            brief_parts.append("\n=== GARDE-FOUS ANTI-HALLUCINATION (OBLIGATOIRE) ===")
            for gap in grounding_gaps:
                brief_parts.append(f"- {gap}")

        # N'injecter la comparaison multi-parcours QUE quand l'utilisateur demande réellement une orientation / choix de parcours
        if primary_intent == "orientation_parcours":
            brief_parts.append("\n=== COMPARAISON DES PARCOURS ÉVALUÉS (DU MEILLEUR AU MOINS ADAPTÉ) ===")
            for rank, opt in enumerate(options, 1):
                tag = " [MEILLEURE OPTION RECOMMANDÉE]" if rank == 1 else ""
                brief_parts.append(
                    f"{rank}. {opt['nom']} (score {opt['score']}/100){tag} — Durée : {opt['duree']} | Budget : {opt['budget_estime']} | Atouts : {opt['points_forts']}"
                )

        if ipes_detail:
            contacts = ipes_detail.get("contacts") or {}
            refs = ipes_detail.get("references_administratives") or {}
            brief_parts.append(
                f"\n=== FICHE OFFICIELLE VÉRIFIÉE : {ipes_detail['denomination']} ({ipes_detail['ville']}, {ipes_detail['region']}) ===\n"
                f"- ID : {ipes_detail['id']} | Promoteur : {ipes_detail.get('promoteur', '—')} | Quartier : {ipes_detail.get('quartier_adresse', '—')}\n"
                f"- Téléphones : {', '.join(contacts.get('telephones') or []) or 'Non renseigné'} | BP : {contacts.get('boite_postale') or '—'}\n"
                f"- E-mails : {', '.join(contacts.get('emails') or []) or '—'} | Sites web : {', '.join(contacts.get('sites_web') or []) or '—'}\n"
                f"- Arrêté création : {refs.get('accord_creation') or '—'} | Ouverture : {refs.get('autorisation_ouverture') or '—'}\n"
                f"- Tarifs indicatifs : {ipes_detail.get('frais_scolarite_indicatifs') or 'Non publié dans la fiche (contacter la scolarité)'}\n"
                f"- Classement / Distinctions : {ipes_detail.get('classement_et_distinctions') or '—'}\n"
                f"- Diplômes : {', '.join(ipes_detail.get('diplomes_offerts') or [])}\n"
                f"- Domaines : {', '.join((ipes_detail.get('domaines') or [])[:8])}"
            )

        if ipes_matches and (primary_intent != "ecole_precise" or ipes_detail is None):
            brief_parts.append("\n=== IPES AUTORISÉS MINESUP VÉRIFIÉS ===")
            for ip in ipes_matches[:6]:
                extra = []
                if ip.get("frais_scolarite_indicatifs"):
                    extra.append(f"Tarifs : {ip['frais_scolarite_indicatifs']}")
                if ip.get("classement_et_distinctions"):
                    extra.append(f"Classement : {ip['classement_et_distinctions']}")
                if ip.get("sites_web"):
                    extra.append(f"Site : {', '.join(ip['sites_web'][:2])}")
                if ip.get("telephones"):
                    extra.append(f"Tél : {', '.join(ip['telephones'][:2])}")
                brief_parts.append(
                    f"- {ip['denomination']} ({ip['ville']}, {ip['region']}) | Diplômes : {', '.join(ip.get('diplomes_offerts', []))} | Langues : {', '.join(ip.get('langues', []))}"
                    + (f" | {' ; '.join(extra)}" if extra else "")
                )

        if school_guide_hits and (primary_intent == "orientation_scolaire" or "orientation_scolaire" in intents):
            brief_parts.append("\n=== GUIDE COMPLET D'ORIENTATION SCOLAIRE AU CAMEROUN (MINEDUB / MINESEC / MINESUP / MINEFOP) ===")
            max_sg_hits = 3 if primary_intent == "orientation_scolaire" else 1
            for h in school_guide_hits[:max_sg_hits]:
                brief_parts.append(f"[{h['title']}]\n{h['text'][:2200]}")

        if public_univ_hits and ("universites_panorama" in intents or profile.get("includes_public") or primary_intent == "orientation_parcours"):
            brief_parts.append("\n=== UNIVERSITÉS D'ÉTAT (PUBLIQUES), GRANDES ÉCOLES & PANORAMA CAMEROUN ===")
            max_pub_hits = 4 if primary_intent == "universites_panorama" else 2
            for h in public_univ_hits[:max_pub_hits]:
                brief_parts.append(f"[{h['title']}]\n{h['text'][:2400]}")

        if market_hits and ("marche_emploi" in intents or primary_intent == "orientation_parcours"):
            brief_parts.append("\n=== MARCHÉ DE L'EMPLOI & SALAIRES AU CAMEROUN (2025-2026) ===")
            for h in market_hits[:2]:
                brief_parts.append(f"[{h['title']}]\n{h['text'][:650]}")

        if tuition_hits and (any(i in intents for i in ("tarifs", "classement")) or (primary_intent == "orientation_parcours" and not ipes_detail)):
            brief_parts.append("\n=== TARIFS, CLASSEMENTS & RÉFORMES MINESUP (2023-2026) ===")
            for h in tuition_hits[:3]:
                brief_parts.append(f"[{h['title']}]\n{h['text'][:650]}")

        if local_rag_hits and (primary_intent == "reglementation" or (not ipes_matches and ipes_detail is None)):
            brief_parts.append("\n=== EXTRAITS OFFICIELS RAG ===")
            for h in local_rag_hits[:3]:
                brief_parts.append(f"[{h['doc_type']} | {h['title']}]\n{h['text'][:600]}")

        if web_summary:
            brief_parts.append("\n=== INFORMATIONS WEB RÉCENTES CONDENSÉES (CAMEROUN) ===")
            brief_parts.append(web_summary)

        steps = list(state.get("graph_steps") or [])
        steps.append("evaluate_options")
        return {
            "candidate_options": options,
            "best_option": best_option,
            "grounding_gaps": grounding_gaps,
            "decision_brief": "\n".join(brief_parts),
            "graph_steps": steps,
        }

    # ------------------------------------------------------------------
    # Exécution synchrone & streamée du graphe LangGraph
    # ------------------------------------------------------------------
    def run(
        self,
        message: str,
        *,
        history: list[dict[str, str]] | None = None,
        filters: dict[str, str] | None = None,
        user_bac_series: str = "",
        user_info: dict[str, Any] | None = None,
        enable_web_search: bool | None = None,
        force_web_search: bool = True,
        deep_analysis: bool = True,
    ) -> OrientationState:
        initial: OrientationState = {
            "message": message,
            "history": history or [],
            "filters": filters or {},
            "user_bac_series": user_bac_series,
            "user_info": user_info,
            "enable_web_search": Config.ENABLE_WEB_SEARCH if enable_web_search is None else enable_web_search,
            "force_web_search": bool(force_web_search),
            "deep_analysis": bool(deep_analysis),
            "graph_steps": [],
        }
        return self.graph.invoke(initial)

    def stream_nodes(
        self,
        message: str,
        *,
        history: list[dict[str, str]] | None = None,
        filters: dict[str, str] | None = None,
        user_bac_series: str = "",
        user_info: dict[str, Any] | None = None,
        enable_web_search: bool | None = None,
        force_web_search: bool = True,
        deep_analysis: bool = True,
    ):
        """Exécute le graphe nœud par nœud en émettant (node_name, status_label, merged_state)."""
        merged: OrientationState = {
            "message": message,
            "history": history or [],
            "filters": filters or {},
            "user_bac_series": user_bac_series,
            "user_info": user_info,
            "enable_web_search": Config.ENABLE_WEB_SEARCH if enable_web_search is None else enable_web_search,
            "force_web_search": bool(force_web_search),
            "deep_analysis": bool(deep_analysis),
            "graph_steps": [],
        }
        for update in self.graph.stream(merged, stream_mode="updates"):
            for node_name, node_output in update.items():
                if isinstance(node_output, dict):
                    merged.update(node_output)
                yield node_name, self.NODE_STATUS_LABELS.get(node_name, "Traitement en cours…"), merged

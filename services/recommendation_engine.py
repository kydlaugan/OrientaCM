"""Moteur Neuro-Symbolique Hybride d'Orientation Académique Explicable (XAI) — ScoGuide Cameroun.

Articule les 6 dimensions du cadre décisionnel (Mémoire DIPES II) :
1. Trajectoire académique antérieure (Probatoire / trimestre précédent -> régularité & progression)
2. Performances disciplinaires & signaux cachés par matière et par groupe (1er groupe, pratique/pro, langues...)
3. Affinités & motivations (NLP sémantique FastEmbed / SBERT cosinus sur texte libre + centres d'intérêt)
4. Proximité géographique (ville, région, mobilité acceptée)
5. Viabilité financière familiale (budget annuel FCFA vs droits publics 50 000 FCFA & frais IPES)
6. Employabilité & débouchés sur le marché camerounais 2025–2026
"""

from __future__ import annotations

import json
import logging
import math
import re
from typing import Any

from config import Config
from services.ipes_service import IPESKnowledgeTools
from services.retriever_service import normalize_region, normalize_text, tokenize

logger = logging.getLogger(__name__)

UNIVERSITIES_PATH = Config.RAG_DATA_DIR / "universites_publiques_et_privees_cm.json"
MARKET_PATH = Config.RAG_DATA_DIR / "marche_emploi_et_parcours_cm.json"
TUITION_PATH = Config.RAG_DATA_DIR / "tarifs_et_classement_ipes_cm.json"
SCHOOL_GUIDE_PATH = Config.RAG_DATA_DIR / "orientation_scolaire_complete_cm.json"

# Correspondance ville -> région officielle (Cameroun)
CITY_TO_REGION: dict[str, str] = {
    "yaounde": "Centre",
    "soa": "Centre",
    "mbalmayo": "Centre",
    "obala": "Centre",
    "eseka": "Centre",
    "nanga-eboko": "Centre",
    "douala": "Littoral",
    "edea": "Littoral",
    "nkongsamba": "Littoral",
    "yabassi": "Littoral",
    "bafoussam": "Ouest",
    "dschang": "Ouest",
    "bandjoun": "Ouest",
    "bangangte": "Ouest",
    "foumban": "Ouest",
    "mbouda": "Ouest",
    "bafang": "Ouest",
    "buea": "Sud-Ouest",
    "limbe": "Sud-Ouest",
    "kumba": "Sud-Ouest",
    "bamenda": "Nord-Ouest",
    "bambili": "Nord-Ouest",
    "ngaoundere": "Adamaoua",
    "meiganga": "Adamaoua",
    "garoua": "Nord",
    "maroua": "Extrême-Nord",
    "kaele": "Extrême-Nord",
    "bertoua": "Est",
    "ebolowa": "Sud",
    "kribi": "Sud",
    "sangmelima": "Sud",
}

NEIGHBOR_REGIONS: dict[str, set[str]] = {
    "centre": {"littoral", "ouest", "sud", "est", "adamaoua"},
    "littoral": {"centre", "ouest", "sud-ouest", "sud"},
    "ouest": {"littoral", "centre", "nord-ouest", "sud-ouest", "adamaoua"},
    "sud-ouest": {"littoral", "ouest", "nord-ouest"},
    "nord-ouest": {"ouest", "sud-ouest", "adamaoua"},
    "sud": {"centre", "littoral", "est"},
    "est": {"centre", "sud", "adamaoua"},
    "adamaoua": {"centre", "est", "ouest", "nord-ouest", "nord"},
    "nord": {"adamaoua", "extreme-nord"},
    "extreme-nord": {"nord"},
}

# Pôles disciplinaires pour l'extraction des forces cachées
POLE_LABELS: dict[str, str] = {
    "math_phys": "Sciences Exactes (Maths & Physique)",
    "info_tech": "Informatique & Technologies",
    "bio_chimie": "Biologie, Chimie & Santé",
    "pratique_pro": "Technique, Pratique & Professionnel",
    "eco_gestion": "Économie, Gestion & Commerce",
    "langues_lettres": "Lettres, Langues & Sciences Humaines",
    "arts_divers": "Arts, Sport & Éveil",
}

SUBJECT_POLE_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("info_tech", ("informatique", "algorithmique", "computer", "ict", "tic", "reseau", "programmation", "logiciel", "bureautique", "technologie", "systemes")),
    ("math_phys", ("mathematique", "maths", "math", "physique", "pct", "sciences physiques", "further math", "statistique")),
    ("bio_chimie", ("svt", "biologie", "biology", "chimie", "chemistry", "sante", "securite", "hygiene", "agronom", "geologie", "geology", "nutrition", "puericulture", "food science", "microbiologie", "biochimie")),
    ("pratique_pro", (
        "travaux pratiques", "tp", "dessin technique", "mecanique", "electrotechnique", "electronique",
        "topographie", "sols et materiaux", "batiment", "genie civil", "metier et formation", "couture",
        "coupe", "dessin de mode", "textile", "atelier", "construction", "fabrication", "travail manuel",
        "electricite", "maintenance", "froid", "climatisation", "soudure", "automobile", "menuiserie",
        "bois", "metallique", "building", "woodwork", "metalwork", "economie sociale", "economie familiale",
        "home economics", "hotellerie", "cuisine", "restauration", "habillement",
    )),
    ("eco_gestion", (
        "comptabilite", "accounting", "gestion", "economie", "economics", "commerce", "fiscalite",
        "finance", "marketing", "droit", "law", "management", "secretariat", "communication administrative",
        "action commerciale", "organisation", "entrepreneuriat", "sciences sociales", "office practice",
    )),
    ("langues_lettres", (
        "francais", "french", "anglais", "english", "litterature", "literature", "philosophie", "philosophy",
        "histoire", "history", "geographie", "geography", "allemand", "espagnol", "chinois", "arabe", "italien",
        "ecm", "education a la citoyennete", "langue", "latin", "grec", "religious",
    )),
    ("arts_divers", ("eps", "sport", "education physique", "musique", "arts plastiques", "dessin", "theatre")),
)

# Présets flexibles par niveau et série (inspirés des bulletins camerounais réels)
LEVEL_PRESETS: list[dict[str, Any]] = [
    {
        "id": "terminale_c",
        "label": "Terminale / Bac C (Maths & Physique)",
        "level": "terminale_bac",
        "system": "francophone",
        "series": "Bac C",
        "subjects": [
            {"matiere": "Mathématiques", "note": 14.5, "coef": 6, "groupe": "1er Groupe (Sciences)"},
            {"matiere": "Physique", "note": 13.5, "coef": 5, "groupe": "1er Groupe (Sciences)"},
            {"matiere": "Chimie", "note": 13.0, "coef": 3, "groupe": "1er Groupe (Sciences)"},
            {"matiere": "Informatique", "note": 15.0, "coef": 2, "groupe": "1er Groupe (Sciences)"},
            {"matiere": "SVT", "note": 11.5, "coef": 2, "groupe": "1er Groupe (Sciences)"},
            {"matiere": "Français / Philosophie", "note": 11.0, "coef": 3, "groupe": "2e Groupe (Lettres & Langues)"},
            {"matiere": "Anglais", "note": 12.0, "coef": 3, "groupe": "2e Groupe (Lettres & Langues)"},
        ],
    },
    {
        "id": "terminale_d",
        "label": "Terminale / Bac D (SVT, Chimie & Maths)",
        "level": "terminale_bac",
        "system": "francophone",
        "series": "Bac D",
        "subjects": [
            {"matiere": "SVT", "note": 14.5, "coef": 4, "groupe": "1er Groupe (Sciences)"},
            {"matiere": "Chimie", "note": 14.0, "coef": 3, "groupe": "1er Groupe (Sciences)"},
            {"matiere": "Mathématiques", "note": 12.0, "coef": 4, "groupe": "1er Groupe (Sciences)"},
            {"matiere": "Physique", "note": 11.5, "coef": 3, "groupe": "1er Groupe (Sciences)"},
            {"matiere": "Informatique", "note": 13.0, "coef": 2, "groupe": "1er Groupe (Sciences)"},
            {"matiere": "Français / Philosophie", "note": 12.0, "coef": 3, "groupe": "2e Groupe (Lettres & Langues)"},
            {"matiere": "Anglais", "note": 11.5, "coef": 3, "groupe": "2e Groupe (Lettres & Langues)"},
        ],
    },
    {
        "id": "terminale_ti",
        "label": "Terminale / Bac TI (Technologies de l'Information)",
        "level": "terminale_bac",
        "system": "francophone",
        "series": "Bac TI",
        "subjects": [
            {"matiere": "Informatique / Algorithmique", "note": 16.0, "coef": 5, "groupe": "1er Groupe (Tech & Sciences)"},
            {"matiere": "Mathématiques", "note": 13.5, "coef": 4, "groupe": "1er Groupe (Tech & Sciences)"},
            {"matiere": "Physique", "note": 12.5, "coef": 3, "groupe": "1er Groupe (Tech & Sciences)"},
            {"matiere": "Systèmes & Réseaux", "note": 15.0, "coef": 4, "groupe": "1er Groupe (Tech & Sciences)"},
            {"matiere": "Anglais", "note": 13.0, "coef": 3, "groupe": "2e Groupe (Lettres & Langues)"},
            {"matiere": "Français / Philosophie", "note": 11.0, "coef": 3, "groupe": "2e Groupe (Lettres & Langues)"},
        ],
    },
    {
        "id": "terminale_a4",
        "label": "Terminale / Bac A4 (Lettres, Langues & Philo)",
        "level": "terminale_bac",
        "system": "francophone",
        "series": "Bac A4",
        "subjects": [
            {"matiere": "Français / Littérature", "note": 14.0, "coef": 5, "groupe": "1er Groupe (Lettres)"},
            {"matiere": "Philosophie", "note": 13.5, "coef": 4, "groupe": "1er Groupe (Lettres)"},
            {"matiere": "Anglais", "note": 14.5, "coef": 4, "groupe": "1er Groupe (Lettres)"},
            {"matiere": "LV2 (Allemand / Espagnol)", "note": 13.0, "coef": 3, "groupe": "1er Groupe (Lettres)"},
            {"matiere": "Histoire-Géographie", "note": 13.5, "coef": 3, "groupe": "2e Groupe (Sciences Humaines)"},
            {"matiere": "Mathématiques", "note": 9.5, "coef": 2, "groupe": "2e Groupe (Complémentaire)"},
        ],
    },
    {
        "id": "terminale_cg_stt",
        "label": "Terminale Technique CG / ACA / ACC / FIG (Gestion & Commerce)",
        "level": "terminale_bac",
        "system": "francophone",
        "series": "Bac CG/STT",
        "subjects": [
            {"matiere": "Comptabilité & Gestion", "note": 14.5, "coef": 5, "groupe": "Groupe B : Ens. Professionnel"},
            {"matiere": "Économie & Droit", "note": 13.5, "coef": 4, "groupe": "Groupe B : Ens. Professionnel"},
            {"matiere": "Fiscalité / Commerce", "note": 13.0, "coef": 4, "groupe": "Groupe B : Ens. Professionnel"},
            {"matiere": "Informatique de Gestion", "note": 14.0, "coef": 3, "groupe": "Groupe B : Ens. Professionnel"},
            {"matiere": "Mathématiques Appliquées", "note": 12.0, "coef": 3, "groupe": "Groupe A : Ens. Général"},
            {"matiere": "Français", "note": 11.5, "coef": 3, "groupe": "Groupe A : Ens. Général"},
            {"matiere": "Anglais", "note": 12.0, "coef": 3, "groupe": "Groupe A : Ens. Général"},
        ],
    },
    {
        "id": "seconde_c_deido",
        "label": "Démo Bulletin — Seconde C (Profil Sciences & Info caché)",
        "level": "lycee_seconde_premiere",
        "system": "francophone",
        "series": "Seconde C",
        "subjects": [
            {"matiere": "Mathématiques", "note": 11.13, "coef": 4, "groupe": "1er Groupe (Sciences)"},
            {"matiere": "Physique", "note": 12.34, "coef": 3, "groupe": "1er Groupe (Sciences)"},
            {"matiere": "Chimie", "note": 14.25, "coef": 2, "groupe": "1er Groupe (Sciences)"},
            {"matiere": "Informatique", "note": 14.79, "coef": 2, "groupe": "1er Groupe (Sciences)"},
            {"matiere": "SVT", "note": 11.09, "coef": 2, "groupe": "1er Groupe (Sciences)"},
            {"matiere": "Littérature / Français", "note": 10.9, "coef": 4, "groupe": "2e Groupe (Lettres & Langues)"},
            {"matiere": "Anglais", "note": 8.84, "coef": 3, "groupe": "2e Groupe (Lettres & Langues)"},
            {"matiere": "Histoire-Géographie / ECM", "note": 11.5, "coef": 3, "groupe": "2e Groupe (Lettres & Langues)"},
        ],
    },
    {
        "id": "seconde_f4_tech",
        "label": "Démo Bulletin — Seconde F4 Technique (Force Pratique cachée)",
        "level": "lycee_seconde_premiere",
        "system": "francophone",
        "series": "F4 Génie Civil",
        "subjects": [
            {"matiere": "Informatique", "note": 13.0, "coef": 2, "groupe": "Groupe A : Ens. Général"},
            {"matiere": "Sciences Physiques", "note": 6.5, "coef": 4, "groupe": "Groupe A : Ens. Général"},
            {"matiere": "Mathématiques", "note": 4.5, "coef": 4, "groupe": "Groupe A : Ens. Général"},
            {"matiere": "Français", "note": 7.5, "coef": 3, "groupe": "Groupe A : Ens. Général"},
            {"matiere": "Anglais", "note": 8.5, "coef": 2, "groupe": "Groupe A : Ens. Général"},
            {"matiere": "Métier et Formation", "note": 17.5, "coef": 2, "groupe": "Groupe B : Ens. Professionnel"},
            {"matiere": "Travaux Pratiques", "note": 14.5, "coef": 4, "groupe": "Groupe B : Ens. Professionnel"},
            {"matiere": "Dessin Technique", "note": 9.75, "coef": 4, "groupe": "Groupe B : Ens. Professionnel"},
            {"matiere": "Sols et Matériaux", "note": 10.5, "coef": 5, "groupe": "Groupe B : Ens. Professionnel"},
            {"matiere": "Topographie", "note": 10.0, "coef": 3, "groupe": "Groupe B : Ens. Professionnel"},
        ],
    },
    {
        "id": "college_3eme",
        "label": "Collège — 3ème / BEPC (Choix de série Lycée)",
        "level": "college_bepc",
        "system": "francophone",
        "series": "3ème / BEPC",
        "subjects": [
            {"matiere": "Mathématiques", "note": 13.5, "coef": 4, "groupe": "Sciences"},
            {"matiere": "Physique-Chimie / PCT", "note": 13.0, "coef": 2, "groupe": "Sciences"},
            {"matiere": "SVT", "note": 14.0, "coef": 2, "groupe": "Sciences"},
            {"matiere": "Informatique", "note": 15.0, "coef": 2, "groupe": "Technologies"},
            {"matiere": "Français", "note": 12.0, "coef": 4, "groupe": "Langues & Lettres"},
            {"matiere": "Anglais", "note": 12.5, "coef": 3, "groupe": "Langues & Lettres"},
            {"matiere": "Histoire-Géographie / ECM", "note": 12.5, "coef": 3, "groupe": "Sciences Humaines"},
        ],
    },
    {
        "id": "gce_a_level_science",
        "label": "Anglophone — GCE A-Level Science",
        "level": "terminale_bac",
        "system": "anglophone",
        "series": "GCE A-Level Science",
        "subjects": [
            {"matiere": "Mathematics", "note": 14.5, "coef": 5, "groupe": "Core Sciences"},
            {"matiere": "Physics", "note": 13.5, "coef": 4, "groupe": "Core Sciences"},
            {"matiere": "Chemistry", "note": 14.0, "coef": 4, "groupe": "Core Sciences"},
            {"matiere": "Biology", "note": 14.5, "coef": 4, "groupe": "Core Sciences"},
            {"matiere": "Computer Science", "note": 15.0, "coef": 4, "groupe": "Technology"},
            {"matiere": "English Language", "note": 13.5, "coef": 3, "groupe": "Languages"},
        ],
    },
    {
        "id": "gce_a_level_arts",
        "label": "Anglophone — GCE A-Level Arts / Commercial",
        "level": "terminale_bac",
        "system": "anglophone",
        "series": "GCE A-Level Arts/Commercial",
        "subjects": [
            {"matiere": "Economics", "note": 14.5, "coef": 4, "groupe": "Commercial & Social"},
            {"matiere": "Accounting", "note": 14.0, "coef": 4, "groupe": "Commercial & Social"},
            {"matiere": "Literature in English", "note": 13.5, "coef": 4, "groupe": "Arts & Languages"},
            {"matiere": "History / Geography", "note": 13.0, "coef": 3, "groupe": "Arts & Languages"},
            {"matiere": "French", "note": 12.0, "coef": 3, "groupe": "Arts & Languages"},
        ],
    },
]

# Catalogue des 10 grands cursus camerounais (moteur neuro-symbolique XAI)
CURSUS_CATALOG: list[dict[str, Any]] = [
    {
        "id": "informatique_ia",
        "nom": "Informatique, Génie Logiciel, Cybersécurité & Data",
        "domaine_court": "Tech & Numérique",
        "cycles": "BTS/HND (2 ans) · Licence Pro (3 ans) · Cycle Ingénieur / CPGE (5 ans)",
        "pole_weights": {"info_tech": 0.45, "math_phys": 0.35, "pratique_pro": 0.12, "langues_lettres": 0.08},
        "preferred_series": ("C", "TI", "D", "E", "S", "F2", "F3", "S1", "S3", "GCE", "TVEE"),
        "hard_min_avg": 9.5,
        "employability_score": 94,
        "demand_label": "Très forte demande",
        "salary_range_fcfa": "200 000 – 1 500 000+ FCFA/mois",
        "public_cost_fcfa": 50000,
        "ipes_min_cost_fcfa": 320000,
        "ipes_typical_cost_fcfa": 550000,
        "ipes_keywords": ["genie logiciel", "informatique", "reseaux", "securite"],
        "public_univ_matches": ["UNIV-PUB-01", "UNIV-PUB-03", "UNIV-PUB-04", "UNIV-PUB-06", "UNIV-PUB-07", "UNIV-PUB-08"],
        "public_schools_highlight": "FS UY1 (Ngoa-Ekellé), ENSPY, ENSPD, IUT Douala/Bandjoun, UB (FET), NAHPI Bamenda, IAI-Cameroun, SUP'PTIC",
        "riasec": ["Investigateur", "Réaliste"],
        "prebac_series": "Série TI ou Série C (ou GCE Science + Computer Science)",
        "semantic_profile": (
            "informatique programmation code developpement web mobile applications logiciel intelligence artificielle "
            "data science cybersecurite reseaux telecoms ordinateurs technologie jeux video software engineering tech"
        ),
    },
    {
        "id": "sante_paramedical",
        "nom": "Santé, Médecine, Pharmacie & Sciences Infirmières",
        "domaine_court": "Santé & Biomédical",
        "cycles": "IDE / BTS-HND Santé (3 ans) · Licence Biomédicale · Doctorat Médecine/Pharmacie (7 ans)",
        "pole_weights": {"bio_chimie": 0.55, "math_phys": 0.20, "pratique_pro": 0.15, "langues_lettres": 0.10},
        "preferred_series": ("D", "C", "S", "F7", "F8", "ESF", "S2", "S4", "S5", "GCE"),
        "hard_min_avg": 10.0,
        "employability_score": 91,
        "demand_label": "Très forte demande",
        "salary_range_fcfa": "150 000 – 1 200 000 FCFA/mois",
        "public_cost_fcfa": 50000,
        "ipes_min_cost_fcfa": 350000,
        "ipes_typical_cost_fcfa": 600000,
        "ipes_keywords": ["infirmieres", "nursing", "sante", "biomedicales", "pharmacie"],
        "public_univ_matches": ["UNIV-PUB-01", "UNIV-PUB-03", "UNIV-PUB-04", "UNIV-PUB-06", "UNIV-PUB-07", "UNIV-PUB-10", "UNIV-PUB-11"],
        "public_schools_highlight": "FMSB Yaoundé I & Garoua, FMSP Douala/Dschang/Sangmélima, FHS Buea/Bamenda, Écoles IDE MINSANTE",
        "riasec": ["Social", "Investigateur"],
        "prebac_series": "Série D (ou F8 Médico-Social / GCE Biology + Chemistry)",
        "semantic_profile": (
            "medecine sante soigner patients hopital infirmier infirmiere nursing sage femme pharmacie laboratoire "
            "biologie analyses medicales biomedical kinesitherapie clinique docteur aider les gens"
        ),
    },
    {
        "id": "genie_civil_btp",
        "nom": "Génie Civil, BTP, Architecture & Topographie",
        "domaine_court": "BTP & Construction",
        "cycles": "BTS/DUT BTP (2 ans) · Licence Pro · Ingénieur Travaux / Génie Civil (5 ans)",
        "pole_weights": {"pratique_pro": 0.42, "math_phys": 0.38, "info_tech": 0.12, "langues_lettres": 0.08},
        "preferred_series": ("F4", "C", "E", "D", "S", "CMA", "S1", "S3", "TVEE", "GCE"),
        "hard_min_avg": 9.0,
        "employability_score": 88,
        "demand_label": "Forte demande",
        "salary_range_fcfa": "180 000 – 1 400 000 FCFA/mois",
        "public_cost_fcfa": 50000,
        "ipes_min_cost_fcfa": 320000,
        "ipes_typical_cost_fcfa": 550000,
        "ipes_keywords": ["genie civil", "batiment", "travaux publics", "topographie", "architecture"],
        "public_univ_matches": ["UNIV-PUB-01", "UNIV-PUB-03", "UNIV-PUB-04", "UNIV-PUB-06", "UNIV-PUB-07", "UNIV-PUB-08"],
        "public_schools_highlight": "ENSTP Yaoundé/Buea, ENSPY, ENSPD, ENSPM, IUT Douala/Bandjoun, NAHPI Bamenda",
        "riasec": ["Réaliste", "Investigateur"],
        "prebac_series": "Série F4 Génie Civil, Série C ou Série E",
        "semantic_profile": (
            "construction batiment ponts routes chantier genie civil btp architecture plans dessin technique "
            "topographie urbanisme immobilier sols materiaux travaux publics terrain construire"
        ),
    },
    {
        "id": "genie_indus_elec",
        "nom": "Génie Électrique, Mécanique, Énergie & Maintenance Industrielle",
        "domaine_court": "Industrie & Énergie",
        "cycles": "CQP/DQP · BTS/HND/DUT (2 ans) · Licence Pro · Cycle Ingénieur (5 ans)",
        "pole_weights": {"pratique_pro": 0.45, "math_phys": 0.35, "info_tech": 0.15, "langues_lettres": 0.05},
        "preferred_series": ("F1", "F2", "F3", "F5", "F6", "E", "C", "D", "S", "MA", "MAVELEC", "MEM", "MISE", "CMA", "S1", "S3", "TVEE", "GCE"),
        "hard_min_avg": 8.5,
        "employability_score": 87,
        "demand_label": "Forte demande",
        "salary_range_fcfa": "160 000 – 1 300 000 FCFA/mois",
        "public_cost_fcfa": 50000,
        "ipes_min_cost_fcfa": 300000,
        "ipes_typical_cost_fcfa": 520000,
        "ipes_keywords": ["electrotechnique", "genie electrique", "maintenance", "mecanique", "energie"],
        "public_univ_matches": ["UNIV-PUB-01", "UNIV-PUB-03", "UNIV-PUB-04", "UNIV-PUB-05", "UNIV-PUB-08", "UNIV-PUB-09"],
        "public_schools_highlight": "ENSPY, ENSPD, ENSET Douala/Ebolowa/Bambili, IUT Douala/Bandjoun/Ngaoundéré, EGCIM, ESTM Bertoua",
        "riasec": ["Réaliste", "Investigateur"],
        "prebac_series": "Séries F1/F2/F3/E (Lycée Technique) ou Série C",
        "semantic_profile": (
            "electricite electronique mecanique automobile machines maintenance industrielle usine energie solaire "
            "petrole mines electromecanique froid climatisation automatisme robotique atelier reparation"
        ),
    },
    {
        "id": "finance_gestion",
        "nom": "Finance, Comptabilité, Audit, Banque & Management",
        "domaine_court": "Finance & Gestion",
        "cycles": "BTS/HND (2 ans) · Licence Pro (3 ans) · Master / ESSEC / MBA (5 ans)",
        "pole_weights": {"eco_gestion": 0.50, "math_phys": 0.25, "langues_lettres": 0.15, "info_tech": 0.10},
        "preferred_series": ("CG", "G2", "FIG", "ACC", "G3", "ACA", "G1", "B", "SES", "C", "D", "S", "A3", "A4", "C1", "C2", "C3", "GCE"),
        "hard_min_avg": 9.5,
        "employability_score": 85,
        "demand_label": "Demande soutenue",
        "salary_range_fcfa": "150 000 – 1 200 000 FCFA/mois",
        "public_cost_fcfa": 50000,
        "ipes_min_cost_fcfa": 280000,
        "ipes_typical_cost_fcfa": 480000,
        "ipes_keywords": ["comptabilite", "finance", "banque", "gestion", "audit"],
        "public_univ_matches": ["UNIV-PUB-02", "UNIV-PUB-03", "UNIV-PUB-04", "UNIV-PUB-06", "UNIV-PUB-07", "UNIV-PUB-11"],
        "public_schools_highlight": "ESSEC Douala & Garoua, FSEG Yaoundé II/Dschang/Ngaoundéré, FSEGA Douala, HICM Bamenda",
        "riasec": ["Conventionnel", "Entreprenant"],
        "prebac_series": "Séries CG / FIG / ACC (Commercial) ou Bac C/D/A4",
        "semantic_profile": (
            "comptabilite finance banque audit controle de gestion fiscalite entreprise business entrepreneuriat "
            "argent economie bourse microfinance management ressources humaines accounting"
        ),
    },
    {
        "id": "logistique_douane",
        "nom": "Transport, Logistique, Supply Chain & Douane-Transit",
        "domaine_court": "Logistique & Commerce Int.",
        "cycles": "BTS/HND (2 ans) · Licence Pro (3 ans) · Master Logistique (5 ans)",
        "pole_weights": {"eco_gestion": 0.45, "langues_lettres": 0.25, "math_phys": 0.15, "pratique_pro": 0.15},
        "preferred_series": ("ACC", "ACA", "CG", "G1", "G2", "G3", "B", "SES", "A1", "A2", "A3", "A4", "A5", "ABI", "D", "C", "S", "C1", "C2", "C3", "GCE"),
        "hard_min_avg": 9.0,
        "employability_score": 86,
        "demand_label": "Forte demande (Douala/Kribi)",
        "salary_range_fcfa": "150 000 – 950 000 FCFA/mois",
        "public_cost_fcfa": 50000,
        "ipes_min_cost_fcfa": 280000,
        "ipes_typical_cost_fcfa": 480000,
        "ipes_keywords": ["logistique", "transport", "douane", "transit", "commerce international"],
        "public_univ_matches": ["UNIV-PUB-03", "UNIV-PUB-07", "UNIV-PUB-10"],
        "public_schools_highlight": "HITL Bamenda, ENSTMO Kribi (Univ. Ebolowa), IUT & ESSEC Douala",
        "riasec": ["Entreprenant", "Conventionnel"],
        "prebac_series": "Séries ACC / CG / A4 / D (bilinguisme apprécié)",
        "semantic_profile": (
            "logistique transport portuaire douane transit import export supply chain maritime fret aeroport "
            "commerce international conteneurs gestion de stocks distribution"
        ),
    },
    {
        "id": "droit_diplomatie",
        "nom": "Droit, Administration Publique (ENAM) & Relations Internationales (IRIC)",
        "domaine_court": "Droit & Administration",
        "cycles": "Licence Droit/Sc.Po (3 ans) · Master (5 ans) · Concours ENAM / IRIC / Barreau",
        "pole_weights": {"langues_lettres": 0.60, "eco_gestion": 0.25, "math_phys": 0.05, "pratique_pro": 0.10},
        "preferred_series": ("A1", "A2", "A3", "A4", "A5", "ABI", "B", "SES", "ACA", "G1", "CG", "D", "C", "S", "C1", "C2", "GCE"),
        "hard_min_avg": 9.5,
        "employability_score": 76,
        "demand_label": "Sélective (concours/spécialisation)",
        "salary_range_fcfa": "150 000 – 1 100 000 FCFA/mois",
        "public_cost_fcfa": 50000,
        "ipes_min_cost_fcfa": 300000,
        "ipes_typical_cost_fcfa": 550000,
        "ipes_keywords": ["droit", "juridique", "fiscalite", "sciences politiques"],
        "public_univ_matches": ["UNIV-PUB-02", "UNIV-PUB-03", "UNIV-PUB-04", "UNIV-PUB-06", "UNIV-PUB-07"],
        "public_schools_highlight": "FSJP Yaoundé II (Soa)/Douala/Dschang, IRIC, ENAM, FLPS Buea/Bamenda",
        "riasec": ["Entreprenant", "Social"],
        "prebac_series": "Série A4 (Lettres & Langues) ou GCE Arts",
        "semantic_profile": (
            "droit avocat magistrat juge juriste fiscaliste administration publique fonction publique enam "
            "diplomatie relations internationales iric politique lois justice plaidoyer"
        ),
    },
    {
        "id": "agronomie_env",
        "nom": "Agronomie, Agro-Industrie, Forêt, Bois & Environnement",
        "domaine_court": "Agro-Industrie & Environnement",
        "cycles": "BTS Agro (2 ans) · Licence Pro · Ingénieur Agronome / Agro-industriel (5 ans)",
        "pole_weights": {"bio_chimie": 0.45, "pratique_pro": 0.30, "math_phys": 0.15, "eco_gestion": 0.10},
        "preferred_series": ("D", "C", "S", "F5", "F6", "F7", "S2", "S4", "S5", "GCE"),
        "hard_min_avg": 9.0,
        "employability_score": 84,
        "demand_label": "Forte croissance (agritech & agro-industrie)",
        "salary_range_fcfa": "150 000 – 1 000 000 FCFA/mois",
        "public_cost_fcfa": 50000,
        "ipes_min_cost_fcfa": 280000,
        "ipes_typical_cost_fcfa": 450000,
        "ipes_keywords": ["agriculture", "agronomie", "production animale", "vegetale", "agro"],
        "public_univ_matches": ["UNIV-PUB-04", "UNIV-PUB-05", "UNIV-PUB-06", "UNIV-PUB-09", "UNIV-PUB-10"],
        "public_schools_highlight": "FASA Dschang, ENSAI & ESMV Ngaoundéré, ISABEE Bertoua/Ebolowa, IUT-Bois Mbalmayo, FAVM Buea",
        "riasec": ["Réaliste", "Investigateur"],
        "prebac_series": "Série D (SVT/Chimie) ou GCE Science",
        "semantic_profile": (
            "agriculture agronomie elevage veterinaire agroalimentaire agro industrie cacao cafe ferme "
            "environnement foret bois eau ecologie agritech nature plantes animaux"
        ),
    },
    {
        "id": "marketing_com",
        "nom": "Marketing Digital, Communication, Journalisme (ESSTIC) & Commerce",
        "domaine_court": "Communication & Marketing",
        "cycles": "BTS/HND (2 ans) · Licence Pro (3 ans) · ESSTIC / Master Communication (5 ans)",
        "pole_weights": {"langues_lettres": 0.45, "eco_gestion": 0.30, "info_tech": 0.15, "arts_divers": 0.10},
        "preferred_series": ("A1", "A2", "A3", "A4", "A5", "ABI", "B", "SES", "ACC", "ACA", "CG", "G1", "G2", "G3", "TI", "D", "C1", "C2", "C3", "GCE"),
        "hard_min_avg": 9.0,
        "employability_score": 82,
        "demand_label": "Bonne demande (digital & commercial)",
        "salary_range_fcfa": "130 000 – 850 000 FCFA/mois",
        "public_cost_fcfa": 50000,
        "ipes_min_cost_fcfa": 280000,
        "ipes_typical_cost_fcfa": 480000,
        "ipes_keywords": ["marketing", "communication", "journalisme", "commerce", "infographie"],
        "public_univ_matches": ["UNIV-PUB-02", "UNIV-PUB-03", "UNIV-PUB-06", "UNIV-PUB-11"],
        "public_schools_highlight": "ESSTIC Yaoundé II, ASTI Buea (Traduction), IBA Nkongsamba/Foumban, ESSEC",
        "riasec": ["Artiste", "Entreprenant"],
        "prebac_series": "Série A4, ACC/ACA ou TI",
        "semantic_profile": (
            "marketing digital communication publicite journalisme medias reseaux sociaux community manager "
            "vente commerce negociation audiovisuel cinema design graphique infographie creer contenu"
        ),
    },
    {
        "id": "hotellerie_mode_art",
        "nom": "Hôtellerie, Restauration, Tourisme, Mode & Industries Créatives",
        "domaine_court": "Hôtellerie, Mode & Créativité",
        "cycles": "CAP/CQP/DQP · BTS/HND (2 ans) · Licence Pro Tourisme / Mode / Beaux-Arts (3 ans)",
        "pole_weights": {"pratique_pro": 0.45, "arts_divers": 0.25, "langues_lettres": 0.20, "eco_gestion": 0.10},
        "preferred_series": ("IH", "ESF", "HO", "HOT", "A1", "A2", "A4", "A5", "ABI", "ACC", "ACA", "TVEE", "GCE"),
        "hard_min_avg": 8.0,
        "employability_score": 80,
        "demand_label": "Forte employabilité pratique & auto-emploi",
        "salary_range_fcfa": "110 000 – 750 000 FCFA/mois",
        "public_cost_fcfa": 50000,
        "ipes_min_cost_fcfa": 250000,
        "ipes_typical_cost_fcfa": 450000,
        "ipes_keywords": ["hotellerie", "tourisme", "restauration", "mode", "stylisme", "couture"],
        "public_univ_matches": ["UNIV-PUB-03", "UNIV-PUB-04", "UNIV-PUB-11"],
        "public_schools_highlight": "IBA Nkongsamba (UDo), IBAF Foumban (UDs), IBAI Garoua, Centres MINEFOP",
        "riasec": ["Artiste", "Social"],
        "prebac_series": "Séries IH / ESF (Technique), A4 ou formation qualifiante MINEFOP",
        "semantic_profile": (
            "hotellerie restauration cuisine gastronomie patisserie tourisme voyage accueil mode couture "
            "stylisme dessin de mode textile beaute esthetique arts plastiques design evenementiel"
        ),
    },
]

# Base structurée des grands concours camerounais pour le module Dashboard "Concours & Démarches"
CONCOURS_CATALOG: list[dict[str, Any]] = [
    {
        "id": "enspy",
        "nom": "ENSPY — École Nationale Supérieure Polytechnique de Yaoundé",
        "niveau": "bac",
        "niveau_label": "Bac / GCE A-Level",
        "series": "Bac C, D, E, TI, F / GCE A-Level Science",
        "ville": "Yaoundé (Ngoa-Ekellé)",
        "domaine": "Ingénierie, Informatique, Télécoms, Génie Civil, Mécanique, Électrique",
        "periode_habituelle": "Mai – Juillet (concours écrit en Juillet)",
        "frais_dossier": "20 000 FCFA (indicatif)",
        "tutelle": "Université de Yaoundé I / MINESUP",
        "pieces_cles": "Fiche en ligne, acte de naissance certifié, relevés Probatoire & Bac, certificat médical, reçu bancaire",
    },
    {
        "id": "fmsb",
        "nom": "Examen National d'Aptitude Médecine, Pharmacie & Odontostomatologie",
        "niveau": "bac",
        "niveau_label": "Bac / GCE A-Level",
        "series": "Bac C, D / GCE A-Level (Bio, Chem, Phys/Math)",
        "ville": "Yaoundé, Douala, Dschang, Buea, Bamenda, Garoua, Bangangté",
        "domaine": "Médecine, Pharmacie, Médecine Bucco-Dentaire (FMSB, FMSP, FHS, UdM…)",
        "periode_habituelle": "Juillet – Septembre (épreuves en Septembre)",
        "frais_dossier": "20 000 FCFA (indicatif)",
        "tutelle": "MINESUP / Commission Nationale",
        "pieces_cles": "Inscription en ligne MINESUP, acte de naissance, relevés/diplômes certifiés, photos 4x4, certificat médical",
    },
    {
        "id": "enspd",
        "nom": "ENSPD — École Nationale Supérieure Polytechnique de Douala",
        "niveau": "bac",
        "niveau_label": "Bac / GCE A-Level",
        "series": "Bac C, D, E, F, TI / GCE A-Level Science",
        "ville": "Douala",
        "domaine": "Génie Industriel, Informatique, Maritime, BTP, Énergie, Automobile",
        "periode_habituelle": "Juin – Août",
        "frais_dossier": "20 000 FCFA (indicatif)",
        "tutelle": "Université de Douala / MINESUP",
        "pieces_cles": "Fiche d'inscription en ligne, acte de naissance, diplômes/relevés certifiés, quittance",
    },
    {
        "id": "essec",
        "nom": "ESSEC Douala & ESSEC Garoua (Commerce & Gestion)",
        "niveau": "bac",
        "niveau_label": "Bac / GCE A-Level",
        "series": "Toutes séries (C, D, A4, CG, ACC, FIG, GCE)",
        "ville": "Douala / Garoua",
        "domaine": "Finance, Comptabilité, Marketing, Commerce International, Entrepreneuriat",
        "periode_habituelle": "Juillet – Septembre",
        "frais_dossier": "20 000 FCFA (indicatif)",
        "tutelle": "Université de Douala / Université de Garoua",
        "pieces_cles": "Fiche en ligne, relevés Probatoire & Bac certifiés, acte de naissance, certificat médical",
    },
    {
        "id": "esstic",
        "nom": "ESSTIC — Journalisme, Communication & Publicité",
        "niveau": "bac",
        "niveau_label": "Bac / GCE A-Level",
        "series": "Toutes séries (A4, C, D, ACA, ACC, GCE)",
        "ville": "Yaoundé",
        "domaine": "Journalisme, Communication des Organisations, Publicité, Édition, Information Documentaire",
        "periode_habituelle": "Juillet – Septembre",
        "frais_dossier": "20 000 FCFA (indicatif)",
        "tutelle": "Université de Yaoundé II / MINESUP",
        "pieces_cles": "Fiche en ligne, acte de naissance, relevés & diplôme Bac certifiés, quittance",
    },
    {
        "id": "enstp",
        "nom": "ENSTP — École Nationale Supérieure des Travaux Publics",
        "niveau": "bac",
        "niveau_label": "Bac / GCE A-Level",
        "series": "Bac C, D, E, F4 / GCE A-Level Science",
        "ville": "Yaoundé (annexe Buea)",
        "domaine": "Génie Civil, Architecture, Urbanisme, Topographie, Génie de l'Environnement",
        "periode_habituelle": "Juin – Août",
        "frais_dossier": "20 000 – 25 000 FCFA (indicatif)",
        "tutelle": "MINTP / MINESUP",
        "pieces_cles": "Demande timbrée, acte de naissance, relevés/diplômes certifiés, certificat médical, quittance",
    },
    {
        "id": "supptic",
        "nom": "SUP'PTIC — Postes, Télécommunications & TIC",
        "niveau": "bac",
        "niveau_label": "Bac / GCE A-Level",
        "series": "Bac C, D, E, F2, F3, TI / GCE Science",
        "ville": "Yaoundé",
        "domaine": "Télécommunications, Réseaux, Cybersécurité, TIC, Management Postal",
        "periode_habituelle": "Juillet – Septembre",
        "frais_dossier": "20 000 FCFA (indicatif)",
        "tutelle": "MINPOSTEL / MINESUP",
        "pieces_cles": "Dossier de candidature, acte de naissance, Bac/GCE certifié, certificat médical",
    },
    {
        "id": "minsante_ide",
        "nom": "MINSANTE — Infirmiers Diplômés d'État (IDE) & Techniciens Santé",
        "niveau": "bac",
        "niveau_label": "Bac / GCE A-Level",
        "series": "Bac D, C, A4, F8 / GCE A-Level",
        "ville": "Toutes les 10 régions",
        "domaine": "Sciences Infirmières (IDE), Laboratoire, Pharmacie, Kinésithérapie, Imagerie",
        "periode_habituelle": "Juin – Août",
        "frais_dossier": "15 000 – 20 000 FCFA (indicatif)",
        "tutelle": "MINSANTE",
        "pieces_cles": "Inscription en ligne MINSANTE, acte de naissance, diplôme certifié, certificat médical",
    },
    {
        "id": "fasa_ensai",
        "nom": "FASA (Dschang) & ENSAI (Ngaoundéré) — Agronomie & Agro-Industrie",
        "niveau": "bac",
        "niveau_label": "Bac / GCE A-Level",
        "series": "Bac C, D / GCE A-Level Science",
        "ville": "Dschang / Ngaoundéré",
        "domaine": "Ingénierie Agronomique, Industries Alimentaires, Forêts, Maintenance Industrielle",
        "periode_habituelle": "Juillet – Septembre",
        "frais_dossier": "20 000 FCFA (indicatif)",
        "tutelle": "Université de Dschang / Université de Ngaoundéré",
        "pieces_cles": "Fiche en ligne, acte de naissance, relevés Probatoire & Bac, quittance",
    },
    {
        "id": "enieg_bepc",
        "nom": "ENIEG / ENIET & Aides-Soignants (MINSANTE)",
        "niveau": "bepc",
        "niveau_label": "BEPC / CAP / GCE O-Level",
        "series": "BEPC, CAP, GCE O-Level (4+ matières)",
        "ville": "Toutes les 10 régions",
        "domaine": "Enseignement primaire/maternel (ENIEG), Technique (ENIET), Aide-Soignant (MINSANTE)",
        "periode_habituelle": "Mai – Août",
        "frais_dossier": "10 000 – 15 000 FCFA (indicatif)",
        "tutelle": "MINESEC / MINSANTE",
        "pieces_cles": "Demande timbrée, acte de naissance certifié, BEPC/CAP/O-Level certifié, certificat médical",
    },
    {
        "id": "enam_iric",
        "nom": "ENAM (Administration & Magistrature) & IRIC (Diplomatie)",
        "niveau": "licence",
        "niveau_label": "Licence / Master (ou Bac pour ENAM Cycle B)",
        "series": "Licence Droit, Économie, Gestion, Sc.Po, Lettres / Bac pour Cycle B",
        "ville": "Yaoundé",
        "domaine": "Administration Générale, Impôts, Douanes, Trésor, Magistrature, Diplomatie",
        "periode_habituelle": "Juillet – Octobre (selon arrêté annuel MINFOPRA / MINESUP)",
        "frais_dossier": "15 000 – 25 000 FCFA (indicatif)",
        "tutelle": "MINFOPRA / Université de Yaoundé II",
        "pieces_cles": "Fiche en ligne, casier judiciaire (B3), diplôme Licence/Bac certifié, acte de naissance, certificat médical",
    },
]


def _cosine(v1: list[float], v2: list[float]) -> float:
    if not v1 or not v2 or len(v1) != len(v2):
        return 0.0
    dot = sum(a * b for a, b in zip(v1, v2, strict=True))
    n1 = math.sqrt(sum(a * a for a in v1))
    n2 = math.sqrt(sum(b * b for b in v2))
    return dot / (n1 * n2) if n1 > 0.0 and n2 > 0.0 else 0.0


def _classify_subject_pole(matiere: str, groupe: str = "") -> str:
    """Associe automatiquement n'importe quelle matière camerounaise à son pôle disciplinaire."""
    m_norm = normalize_text(matiere)
    g_norm = normalize_text(groupe)
    for pole, keywords in SUBJECT_POLE_RULES:
        if any(k in m_norm for k in keywords):
            return pole
    if any(k in g_norm for k in ("professionnel", "pratique", "competences particulieres", "technique")):
        return "pratique_pro"
    if any(k in g_norm for k in ("commercial", "gestion", "econom")):
        return "eco_gestion"
    if any(k in g_norm for k in ("science", "1er groupe")):
        return "math_phys"
    if any(k in g_norm for k in ("lettre", "langue", "arts", "humaine")):
        return "langues_lettres"
    return "arts_divers"


def _parse_fcfa_range(text: str) -> tuple[int, int]:
    """Extrait une fourchette min/max en FCFA depuis une description textuelle de frais."""
    if not text:
        return (350000, 650000)
    norm = normalize_text(text)
    if "50 000" in norm or "50000" in norm:
        return (50000, 50000)
    nums: list[int] = []
    for m in re.finditer(r"(\d[\d\s.,]{1,10})\s*(?:millions?|m\b|fcfa)?", norm):
        raw = m.group(1).strip()
        full = m.group(0).strip()
        try:
            if "million" in full:
                val = int(float(raw.replace(" ", "").replace(",", ".")) * 1_000_000)
            else:
                digits = re.sub(r"[^\d]", "", raw)
                if not digits:
                    continue
                val = int(digits)
            if 20000 <= val <= 10_000_000:
                nums.append(val)
        except ValueError:
            continue
    if not nums:
        return (350000, 650000)
    return (min(nums), max(nums))


class AcademicRecommendationEngine:
    """Moteur Hybride Neuro-Symbolique (Règles + Embeddings NLP + Budget + Proximité + Employabilité)."""

    def __init__(self, tools: IPESKnowledgeTools):
        self.tools = tools
        self.universities_data: dict[str, Any] = (
            json.loads(UNIVERSITIES_PATH.read_text(encoding="utf-8"))
            if UNIVERSITIES_PATH.exists()
            else {}
        )
        self.market_data: dict[str, Any] = (
            json.loads(MARKET_PATH.read_text(encoding="utf-8"))
            if MARKET_PATH.exists()
            else {}
        )
        self._cursus_embeddings: dict[str, list[float]] = {}

    def _embed(self, text: str) -> list[float] | None:
        if not text or not hasattr(self.tools.retriever, "embed_query"):
            return None
        try:
            vec = self.tools.retriever.embed_query(text)
            return vec if isinstance(vec, list) and vec else None
        except Exception:
            return None

    def _get_cursus_embedding(self, cursus: dict[str, Any]) -> list[float] | None:
        cid = cursus["id"]
        if cid not in self._cursus_embeddings:
            vec = self._embed(f"{cursus['nom']} {cursus['semantic_profile']}")
            if vec:
                self._cursus_embeddings[cid] = vec
        return self._cursus_embeddings.get(cid)

    @staticmethod
    def _clean_subjects(raw_subjects: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
        cleaned: list[dict[str, Any]] = []
        for item in raw_subjects or []:
            if not isinstance(item, dict):
                continue
            matiere = str(item.get("matiere") or item.get("name") or "").strip()
            if not matiere:
                continue
            try:
                note = float(str(item.get("note", "")).replace(",", "."))
            except (TypeError, ValueError):
                continue
            note = max(0.0, min(20.0, note))
            raw_coef = item.get("coef")
            if raw_coef in (None, ""):
                coef = 1.0
            else:
                try:
                    coef = float(str(raw_coef).replace(",", "."))
                except (TypeError, ValueError):
                    coef = 1.0
            coef = max(0.5, min(12.0, coef))
            groupe = str(item.get("groupe") or "Général").strip() or "Général"
            pole = _classify_subject_pole(matiere, groupe)
            cleaned.append({
                "matiere": matiere[:80],
                "note": round(note, 2),
                "coef": round(coef, 1),
                "groupe": groupe[:60],
                "pole": pole,
                "pole_label": POLE_LABELS.get(pole, pole),
            })
        return cleaned

    @staticmethod
    def _analyze_academic_hidden_signals(
        subjects: list[dict[str, Any]],
        declared_avg: float | None,
        prev_avg: float | None,
        level: str,
        series: str,
    ) -> dict[str, Any]:
        """Extrait les moyennes par groupe, par pôle et les forces/vigilances cachées dans les notes."""
        # 1. Moyenne pondérée calculée depuis les matières
        if subjects:
            total_coef = sum(s["coef"] for s in subjects)
            weighted_avg = sum(s["note"] * s["coef"] for s in subjects) / max(0.5, total_coef)
            effective_avg = round(weighted_avg, 2)
        elif declared_avg is not None:
            effective_avg = round(max(0.0, min(20.0, declared_avg)), 2)
        else:
            effective_avg = 11.0

        # 2. Agrégation par Groupe officiel du bulletin
        group_map: dict[str, list[dict[str, Any]]] = {}
        pole_map: dict[str, list[dict[str, Any]]] = {}
        for s in subjects:
            group_map.setdefault(s["groupe"], []).append(s)
            pole_map.setdefault(s["pole"], []).append(s)

        group_stats: list[dict[str, Any]] = []
        for g_name, items in group_map.items():
            c_sum = sum(x["coef"] for x in items)
            g_avg = round(sum(x["note"] * x["coef"] for x in items) / max(0.5, c_sum), 2)
            delta = round(g_avg - effective_avg, 2)
            group_stats.append({
                "groupe": g_name,
                "moyenne": g_avg,
                "coef_total": round(c_sum, 1),
                "nb_matieres": len(items),
                "ecart_vs_generale": delta,
                "statut": "Point fort" if delta >= 1.2 else ("À renforcer" if delta <= -1.2 else "Équilibré"),
            })
        group_stats.sort(key=lambda x: -x["moyenne"])

        pole_stats: dict[str, dict[str, Any]] = {}
        for p_key, items in pole_map.items():
            c_sum = sum(x["coef"] for x in items)
            p_avg = round(sum(x["note"] * x["coef"] for x in items) / max(0.5, c_sum), 2)
            pole_stats[p_key] = {
                "pole": p_key,
                "label": POLE_LABELS.get(p_key, p_key),
                "moyenne": p_avg,
                "ecart_vs_generale": round(p_avg - effective_avg, 2),
                "matieres": [x["matiere"] for x in items],
            }

        dominant_pole = (
            max(pole_stats.values(), key=lambda x: x["moyenne"])
            if pole_stats
            else {"pole": "math_phys", "label": "Profil équilibré", "moyenne": effective_avg, "ecart_vs_generale": 0.0}
        )

        # 3. Dispersion & Signaux cachés (ce que la seule moyenne générale masque !)
        hidden_insights: list[dict[str, str]] = []
        notes_vals = [s["note"] for s in subjects]
        std_dev = (
            round(math.sqrt(sum((n - effective_avg) ** 2 for n in notes_vals) / len(notes_vals)), 2)
            if len(notes_vals) >= 2
            else 0.0
        )

        # Signal A : Force cachée dans un groupe du bulletin
        if group_stats and group_stats[0]["ecart_vs_generale"] >= 1.3:
            top_g = group_stats[0]
            hidden_insights.append({
                "type": "strength",
                "titre": f"Force cachée en {top_g['groupe']}",
                "detail": (
                    f"Votre groupe « {top_g['groupe']} » atteint {top_g['moyenne']}/20, soit +{top_g['ecart_vs_generale']} pts "
                    f"au-dessus de votre moyenne générale ({effective_avg}/20). C'est un levier d'orientation majeur."
                ),
            })

        # Signal B : Matières pépites qui dépassent nettement la moyenne générale
        standout_subjects = sorted(
            [s for s in subjects if (s["note"] - effective_avg) >= 2.0 and s["note"] >= 12.0],
            key=lambda x: -(x["note"] - effective_avg),
        )
        if standout_subjects:
            top_s_txt = ", ".join(f"{s['matiere']} ({s['note']}/20)" for s in standout_subjects[:3])
            hidden_insights.append({
                "type": "hidden_talent",
                "titre": "Talents disciplinaires masqués par la moyenne générale",
                "detail": (
                    f"Vos pics de performance en {top_s_txt} révèlent une aptitude ciblée "
                    f"que la moyenne globale ({effective_avg}/20) ne montre pas seule."
                ),
            })

        # Signal C : Forte asymétrie (profil spécialisé vs polyvalent)
        if std_dev >= 2.6:
            hidden_insights.append({
                "type": "asymmetry",
                "titre": f"Profil fortement spécialisé (écart-type {std_dev} pts)",
                "detail": (
                    "Vos notes varient fortement d'une matière à l'autre : privilégiez un cursus professionnalisant "
                    "ou spécialisé (BTS/HND, IUT, filière ciblée) qui valorise vos matières fortes plutôt qu'une filière trop généraliste."
                ),
            })

        # Signal D : Vigilance sur une matière clé < 10/20
        weak_core = sorted([s for s in subjects if s["note"] < 10.0 and s["coef"] >= 2], key=lambda x: x["note"])
        if weak_core:
            weak_txt = ", ".join(f"{s['matiere']} ({s['note']}/20)" for s in weak_core[:2])
            hidden_insights.append({
                "type": "warning",
                "titre": "Point de vigilance détecté",
                "detail": (
                    f"Des difficultés apparaissent en {weak_txt}. "
                    "Choisissez une filière où ces matières ne sont pas éliminatoires ou prévoyez une remise à niveau ciblée."
                ),
            })

        # Signal E : Trajectoire & Régularité (Probatoire / période antérieure -> Actuel)
        progression = None
        trajectory_score = 72.0
        trajectory_label = "Stable (référence unique)"
        if prev_avg is not None and 0.0 < prev_avg <= 20.0:
            progression = round(effective_avg - prev_avg, 2)
            if progression >= 1.0:
                trajectory_score = min(100.0, 82.0 + progression * 5.0)
                trajectory_label = f"En progression (+{progression} pts)"
                hidden_insights.append({
                    "type": "trajectory",
                    "titre": "Dynamique ascendante confirmée",
                    "detail": (
                        f"Progression de +{progression} pts par rapport à votre moyenne antérieure ({prev_avg}/20 → {effective_avg}/20), "
                        "signe fort de résilience académique."
                    ),
                })
            elif progression <= -1.0:
                trajectory_score = max(40.0, 68.0 + progression * 6.0)
                trajectory_label = f"En baisse ({progression} pts)"
                hidden_insights.append({
                    "type": "warning",
                    "titre": "Baisse de trajectoire à sécuriser",
                    "detail": (
                        f"Recul de {progression} pts ({prev_avg}/20 → {effective_avg}/20) : "
                        "privilégiez un parcours progressif et encadré (BTS/HND ou IUT) pour reprendre confiance."
                    ),
                })
            else:
                trajectory_score = 80.0 if effective_avg >= 12.0 else 72.0
                trajectory_label = f"Régulier ({progression:+.2f} pts)"
        elif effective_avg >= 14.0:
            trajectory_score = 90.0
            trajectory_label = "Excellent niveau"
        elif effective_avg >= 12.0:
            trajectory_score = 78.0
            trajectory_label = "Bon niveau"
        elif effective_avg < 10.0:
            trajectory_score = 55.0
            trajectory_label = "Consolidation conseillée"

        # Signal F : Recommandation d'étape adaptée au niveau scolaire actuel
        level_guidance = ""
        if level == "college_bepc":
            level_guidance = (
                f"En classe de 3ème / BEPC, votre priorité est le choix de la série de Seconde : "
                f"votre pôle dominant ({dominant_pole['label']}) oriente vers une série cohérente avant le post-Bac."
            )
        elif level == "lycee_seconde_premiere":
            level_guidance = (
                f"En {series or 'Seconde/Première'}, vous avez encore le temps de renforcer vos matières clés "
                f"et d'ajuster votre spécialisation vers le Bac / Probatoire le plus rentable pour votre profil."
            )
        elif level == "sans_bac_reorientation":
            level_guidance = (
                "Sans le Bac ou en réorientation, privilégiez une qualification rapide et concrète (MINEFOP CQP/DQP, CAP/BT, "
                "Capacité en Droit ou candidat libre accompagné) adossée à vos aptitudes pratiques."
            )
        else:
            level_guidance = (
                f"Au niveau {series or 'Terminale / Post-Bac'}, vous pouvez directement candidater aux Universités d'État, "
                "aux concours nationaux ou aux IPES autorisés MINESUP alignés avec votre profil."
            )

        return {
            "effective_avg": effective_avg,
            "prev_avg": prev_avg,
            "progression": progression,
            "trajectory_score": round(trajectory_score, 1),
            "trajectory_label": trajectory_label,
            "std_dev": std_dev,
            "group_stats": group_stats,
            "pole_stats": pole_stats,
            "dominant_pole": dominant_pole,
            "hidden_insights": hidden_insights[:5],
            "level_guidance": level_guidance,
        }

    def _compute_proximity_score(
        self,
        student_city: str,
        student_region: str,
        target_city: str,
        target_region: str,
        mobility: str,
    ) -> tuple[float, str]:
        s_city = normalize_text(student_city)
        s_reg = normalize_region(student_region or CITY_TO_REGION.get(s_city, ""))
        t_city = normalize_text(target_city)
        t_reg = normalize_region(target_region or CITY_TO_REGION.get(t_city, ""))

        if not s_city and not s_reg:
            return (80.0, "Mobilité nationale")
        if s_city and t_city and (s_city in t_city or t_city in s_city):
            return (100.0, "Même ville")
        if s_reg and t_reg and s_reg == t_reg:
            return (84.0 if mobility != "ville" else 62.0, "Même région")
        if s_reg and t_reg and t_reg in NEIGHBOR_REGIONS.get(s_reg, set()):
            if mobility == "pays":
                return (74.0, "Région voisine")
            if mobility == "region":
                return (48.0, "Hors région (voisine)")
            return (35.0, "Hors ville")
        if mobility == "pays":
            return (64.0, "Mobilité nationale")
        if mobility == "region":
            return (32.0, "Région éloignée")
        return (20.0, "Éloigné")

    @staticmethod
    def _compute_budget_score(
        budget_max: int,
        min_cost: int,
        typical_cost: int,
        is_public: bool = False,
    ) -> tuple[float, str]:
        if is_public:
            if budget_max >= 50000:
                return (100.0, "Très accessible (50 000 FCFA/an)")
            return (88.0, "Tarif public (50 000 FCFA/an)")
        if budget_max <= 0:
            return (70.0, "Budget non précisé")
        if budget_max >= typical_cost:
            return (96.0, "Dans votre budget")
        if budget_max >= min_cost:
            return (78.0, "Budget juste (accessible)")
        ratio = budget_max / max(1, min_cost)
        if ratio >= 0.75:
            return (54.0, "Légèrement au-dessus du budget")
        return (26.0, "Hors budget (prévoir bourse ou public)")

    def analyze(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Exécute l'analyse complète neuro-symbolique XAI et retourne KPIs, cursus et établissements."""
        level = str(payload.get("level") or "terminale_bac").strip()
        system = str(payload.get("system") or "francophone").strip()
        series = str(payload.get("series") or "").strip()
        ville = str(payload.get("ville") or "").strip()
        region = str(payload.get("region") or "").strip()
        if not region and ville:
            region = CITY_TO_REGION.get(normalize_text(ville), "")
        mobility = str(payload.get("mobility") or "region").strip()  # "ville" | "region" | "pays"
        if mobility not in ("ville", "region", "pays"):
            mobility = "region"

        try:
            budget_max = int(float(str(payload.get("budget_max_fcfa", 500000)).replace(" ", "")))
        except (TypeError, ValueError):
            budget_max = 500000
        budget_max = max(0, min(10_000_000, budget_max))

        try:
            declared_avg = float(str(payload.get("moyenne_generale", "")).replace(",", ".")) if payload.get("moyenne_generale") not in (None, "") else None
        except (TypeError, ValueError):
            declared_avg = None
        try:
            prev_avg = float(str(payload.get("moyenne_anterieure", "")).replace(",", ".")) if payload.get("moyenne_anterieure") not in (None, "") else None
        except (TypeError, ValueError):
            prev_avg = None

        subjects = self._clean_subjects(payload.get("subjects"))
        interests_text = str(payload.get("interests_text") or "").strip()
        selected_domains = [str(x).strip() for x in (payload.get("preferred_domains") or []) if str(x).strip()]
        preferred_track = str(payload.get("preferred_track") or "equilibre").strip()  # court_pro | universite_etat | ingenieur_cpge | equilibre

        # 1. Analyse académique & détection des signaux cachés
        acad = self._analyze_academic_hidden_signals(subjects, declared_avg, prev_avg, level, series)
        eff_avg = acad["effective_avg"]
        pole_stats = acad["pole_stats"]
        traj_score = acad["trajectory_score"]

        # 2. Vectorisation NLP des préférences (FastEmbed / SBERT)
        combined_interest = f"{interests_text} {' '.join(selected_domains)}".strip()
        user_vec = self._embed(combined_interest) if combined_interest else None
        interest_tokens = set(tokenize(combined_interest)) if combined_interest else set()

        # Index rapide des 11 Universités d'État
        pub_univs = self.universities_data.get("universites_etat", [])
        pub_by_id = {u["id"]: u for u in pub_univs}

        # 3. Évaluation des 10 cursus sur les 6 dimensions XAI
        evaluated_cursus: list[dict[str, Any]] = []
        series_upper = normalize_text(series).upper()

        for cursus in CURSUS_CATALOG:
            # Dim 1 : Score académique ciblé sur les pôles requis (pas juste la moyenne générale!)
            weighted_pole_sum = 0.0
            total_w = 0.0
            key_evidence_poles: list[str] = []
            for p_key, w in cursus["pole_weights"].items():
                if p_key in pole_stats:
                    p_avg = pole_stats[p_key]["moyenne"]
                    weighted_pole_sum += p_avg * w
                    total_w += w
                    if w >= 0.25:
                        key_evidence_poles.append(f"{POLE_LABELS[p_key].split('(')[0].strip()} ({p_avg}/20)")
            pole_score_20 = (weighted_pole_sum / total_w) if total_w > 0 else eff_avg

            # Bonus/malus symbolique d'éligibilité série (Hard + Soft Rules par tokens exacts)
            series_fit = 0.0
            if series_upper:
                series_tokens = set(re.findall(r"[A-Z0-9]+", series_upper))
                if any(s_code in series_tokens for s_code in cursus["preferred_series"]):
                    series_fit = 8.0
                else:
                    series_fit = -6.0
            academic_score = min(100.0, max(25.0, (pole_score_20 / 16.5) * 86.0 + series_fit))
            if eff_avg < cursus["hard_min_avg"] and pole_score_20 < cursus["hard_min_avg"] + 1.0:
                academic_score = max(25.0, academic_score - 14.0)

            # Dim 2 : Trajectoire & Régularité
            trajectory_dim = traj_score

            # Dim 3 : Affinité sémantique NLP (SBERT cosinus + lexical + domaines cochés)
            if combined_interest:
                sem_sim = 0.0
                c_vec = self._get_cursus_embedding(cursus)
                if user_vec and c_vec:
                    # Rescale cosine typical range [0.25, 0.78] -> [35, 100]
                    raw_cos = max(0.0, _cosine(user_vec, c_vec))
                    sem_sim = min(100.0, max(20.0, (raw_cos - 0.18) / 0.58 * 100.0))
                prof_tokens = set(tokenize(f"{cursus['nom']} {cursus['semantic_profile']}"))
                lex_overlap = len(interest_tokens & prof_tokens) / max(1, min(len(interest_tokens), 5))
                lex_sim = min(100.0, lex_overlap * 100.0)
                domain_bonus = 24.0 if any(
                    normalize_text(d) in normalize_text(f"{cursus['id']} {cursus['domaine_court']} {cursus['nom']}")
                    for d in selected_domains
                ) else 0.0
                nlp_score = min(100.0, (0.65 * sem_sim + 0.35 * lex_sim if user_vec and c_vec else max(35.0, lex_sim * 0.85)) + domain_bonus)
            else:
                # Pas d'intérêt renseigné -> aligné sur les forces académiques détectées
                nlp_score = min(92.0, max(45.0, academic_score * 0.92))

            # Dim 4 : Viabilité financière (Public 50k toujours possible + IPES selon budget)
            if budget_max <= 150000:
                budget_dim, budget_badge = self._compute_budget_score(budget_max, 50000, 50000, is_public=True)
            else:
                b_ipes, b_badge = self._compute_budget_score(
                    budget_max, cursus["ipes_min_cost_fcfa"], cursus["ipes_typical_cost_fcfa"], is_public=False
                )
                # Si public dispo dans cette filière, le cursus reste viable financièrement via le public !
                budget_dim = max(b_ipes, 82.0 if preferred_track != "court_pro" else b_ipes)
                budget_badge = b_badge if b_ipes >= 75 else "Accessible via Université d'État (50 000 FCFA/an)"

            # Dim 5 : Proximité géographique (meilleure université publique / IPES pour cette filière)
            best_prox = 65.0
            best_prox_label = "Disponible au Cameroun"
            for uid in cursus["public_univ_matches"]:
                u = pub_by_id.get(uid)
                if not u:
                    continue
                ps, pl = self._compute_proximity_score(ville, region, u["ville"], u["region"], mobility)
                if ps > best_prox:
                    best_prox, best_prox_label = ps, pl
            if ville or region:
                # Vérifie aussi la présence d'IPES dans la ville/région pour cette filière
                sample_ipes = self.tools.search_ipes(
                    mot_cle=cursus["ipes_keywords"][0],
                    ville=ville if mobility == "ville" else "",
                    region=region if mobility != "pays" else "",
                    limit=3,
                ).get("resultats", [])
                for ip in sample_ipes:
                    ps, pl = self._compute_proximity_score(ville, region, ip.get("ville", ""), ip.get("region", ""), mobility)
                    if ps > best_prox:
                        best_prox, best_prox_label = ps, pl

            # Dim 6 : Employabilité Cameroun 2025-2026
            emp_dim = float(cursus["employability_score"])

            # Bonus préférence de durée/voie
            track_adj = 0.0
            if preferred_track == "ingenieur_cpge" and eff_avg >= 13.0 and cursus["id"] in ("informatique_ia", "genie_civil_btp", "genie_indus_elec", "agronomie_env"):
                track_adj = 3.5
            elif preferred_track == "court_pro" and cursus["id"] in ("informatique_ia", "sante_paramedical", "genie_civil_btp", "genie_indus_elec", "finance_gestion", "logistique_douane", "hotellerie_mode_art"):
                track_adj = 3.0

            global_score = round(
                min(
                    99.0,
                    0.30 * academic_score
                    + 0.10 * trajectory_dim
                    + 0.25 * nlp_score
                    + 0.15 * budget_dim
                    + 0.10 * best_prox
                    + 0.10 * emp_dim
                    + track_adj,
                ),
                1,
            )

            # Justificatifs explicables XAI (clairs, factuels, personnalisés)
            justifications: list[str] = []
            if key_evidence_poles:
                justifications.append(
                    f"Académique ({round(academic_score)}%) : appuyé par vos performances en {', '.join(key_evidence_poles[:2])} (note ciblée {round(pole_score_20, 1)}/20)."
                )
            else:
                justifications.append(
                    f"Académique ({round(academic_score)}%) : compatible avec votre moyenne de {eff_avg}/20 ({series or level})."
                )
            if combined_interest:
                justifications.append(
                    f"Affinité & intérêts ({round(nlp_score)}%) : forte cohérence sémantique avec vos préférences exprimées."
                    if nlp_score >= 68
                    else f"Affinité & intérêts ({round(nlp_score)}%) : piste complémentaire cohérente avec vos notes."
                )
            justifications.append(
                f"Budget & proximité : {budget_badge} · {best_prox_label}."
            )
            justifications.append(
                f"Marché Cameroun ({round(emp_dim)}%) : {cursus['demand_label']} (repère {cursus['salary_range_fcfa']})."
            )

            # Voie d'entrée recommandée selon le niveau et le profil
            if level in ("college_bepc", "lycee_seconde_premiere"):
                recommended_entry = f"Étape immédiate : viser {cursus['prebac_series']}, puis {cursus['cycles']}"
            elif level == "sans_bac_reorientation":
                recommended_entry = "Étape immédiate : formation qualifiante MINEFOP (CQP/DQP) ou passerelle professionnelle"
            elif budget_max <= 150000:
                recommended_entry = f"Voie prioritaire : Université d'État (50 000 FCFA/an) ou concours ({cursus['public_schools_highlight'].split(',')[0]})"
            elif eff_avg >= 14.0 and preferred_track != "court_pro":
                recommended_entry = "Voie prioritaire : Concours Grande École / CPGE / Cycle Ingénieur ou Licence sélective"
            else:
                recommended_entry = "Voie prioritaire : BTS/HND (2 ans) → Licence Professionnelle ou Université d'État"

            evaluated_cursus.append({
                "id": cursus["id"],
                "nom": cursus["nom"],
                "domaine_court": cursus["domaine_court"],
                "cycles": cursus["cycles"],
                "recommended_entry": recommended_entry,
                "prebac_series": cursus["prebac_series"],
                "score": global_score,
                "dimensions": {
                    "academique": round(academic_score, 1),
                    "trajectoire": round(trajectory_dim, 1),
                    "interets_nlp": round(nlp_score, 1),
                    "budget": round(budget_dim, 1),
                    "proximite": round(best_prox, 1),
                    "employabilite": round(emp_dim, 1),
                },
                "budget_badge": budget_badge,
                "proximity_label": best_prox_label,
                "demand_label": cursus["demand_label"],
                "salary_range_fcfa": cursus["salary_range_fcfa"],
                "public_schools_highlight": cursus["public_schools_highlight"],
                "riasec": cursus["riasec"],
                "justifications": justifications,
                "chat_prompt": (
                    f"Mon profil ScoGuide ({series or level}, moyenne {eff_avg}/20, pôle dominant : {acad['dominant_pole']['label']}, "
                    f"ville : {ville or 'Cameroun'}, budget : {budget_max:,} FCFA/an) recommande « {cursus['nom']} » ({global_score}/100). "
                    f"Détaille-moi le plan concret d'admission (public + IPES), les débouchés et les étapes clés."
                ).replace(",", " "),
            })

        evaluated_cursus.sort(key=lambda x: -x["score"])
        top_cursus = evaluated_cursus[:4]

        # 4. Recommandation d'établissements (Universités d'État + IPES autorisés MINESUP)
        institutions = self._recommend_institutions(
            top_cursus=top_cursus,
            pub_by_id=pub_by_id,
            ville=ville,
            region=region,
            mobility=mobility,
            budget_max=budget_max,
            system=system,
            eff_avg=eff_avg,
            series=series,
        )

        # 5. KPIs de synthèse pour le Dashboard
        top1 = top_cursus[0]
        accessible_count = sum(1 for inst in institutions if inst["budget_compatible"])
        public_count = sum(1 for inst in institutions if inst["category"] == "public")
        ipes_count = sum(1 for inst in institutions if inst["category"] == "ipes")

        kpis = {
            "top_match_score": top1["score"],
            "top_cursus_name": top1["domaine_court"],
            "effective_avg": eff_avg,
            "dominant_pole": acad["dominant_pole"]["label"],
            "dominant_pole_avg": acad["dominant_pole"]["moyenne"],
            "trajectory_label": acad["trajectory_label"],
            "progression": acad["progression"],
            "employability_index": top1["dimensions"]["employabilite"],
            "compatible_institutions": len(institutions),
            "budget_compatible_institutions": accessible_count,
            "public_options": public_count,
            "ipes_options": ipes_count,
            "budget_max_fcfa": budget_max,
            "ville_cible": ville or region or "Tout le Cameroun",
        }

        return {
            "kpis": kpis,
            "academic_analysis": {
                "effective_avg": acad["effective_avg"],
                "prev_avg": acad["prev_avg"],
                "progression": acad["progression"],
                "std_dev": acad["std_dev"],
                "group_stats": acad["group_stats"],
                "pole_stats": sorted(pole_stats.values(), key=lambda x: -x["moyenne"]),
                "hidden_insights": acad["hidden_insights"],
                "level_guidance": acad["level_guidance"],
            },
            "recommended_cursus": top_cursus,
            "recommended_institutions": institutions[:8],
            "profile_summary_for_chat": (
                f"Profil scolaire ScoGuide : niveau={level}, système={system}, série={series or 'non précisée'}, "
                f"moyenne={eff_avg}/20 (pôle dominant : {acad['dominant_pole']['label']} à {acad['dominant_pole']['moyenne']}/20), "
                f"ville={ville or 'non précisée'}, région={region or 'toutes'}, mobilité={mobility}, "
                f"budget max={budget_max} FCFA/an, top cursus recommandé={top1['nom']} ({top1['score']}/100)."
            ),
        }

    def _recommend_institutions(
        self,
        *,
        top_cursus: list[dict[str, Any]],
        pub_by_id: dict[str, dict[str, Any]],
        ville: str,
        region: str,
        mobility: str,
        budget_max: int,
        system: str,
        eff_avg: float,
        series: str,
    ) -> list[dict[str, Any]]:
        cursus_by_id = {c["id"]: c for c in CURSUS_CATALOG}
        results: list[dict[str, Any]] = []
        seen_keys: set[str] = set()

        # A. Universités d'État pertinentes pour les 2 meilleurs cursus
        for rank_idx, tc in enumerate(top_cursus[:2]):
            c_def = cursus_by_id[tc["id"]]
            for uid in c_def["public_univ_matches"]:
                u = pub_by_id.get(uid)
                if not u or uid in seen_keys:
                    continue
                seen_keys.add(uid)
                prox_score, prox_label = self._compute_proximity_score(ville, region, u["ville"], u["region"], mobility)
                bud_score, bud_label = self._compute_budget_score(budget_max, 50000, 50000, is_public=True)
                sys_bonus = 8.0 if (system == "anglophone" and "anglophone" in normalize_text(u["systeme"])) or (system != "anglophone" and "francophone" in normalize_text(u["systeme"])) else 0.0
                rel_score = 94.0 if rank_idx == 0 else 82.0
                score = round(min(99.0, 0.38 * rel_score + 0.30 * bud_score + 0.24 * prox_score + 0.08 * min(100.0, eff_avg * 6.0) + sys_bonus * 0.5), 1)
                results.append({
                    "id": uid,
                    "ipes_id": "",
                    "category": "public",
                    "category_label": "Université d'État",
                    "nom": f"{u['nom']} ({u['sigle']})",
                    "ville": u["ville"],
                    "region": u["region"],
                    "systeme": u["systeme"],
                    "frais_indicatifs": "50 000 FCFA / an (droits universitaires ; concours pour Grandes Écoles)",
                    "budget_compatible": True,
                    "budget_label": bud_label,
                    "proximity_label": prox_label,
                    "cursus_cible": tc["domaine_court"],
                    "score": score,
                    "site_web": u.get("site_web", ""),
                    "justification": (
                        f"Université publique alignée avec « {tc['domaine_court']} » ({prox_label}, droits officiels 50 000 FCFA/an). "
                        f"Pôles clés : {'; '.join(u.get('grandes_ecoles_instituts', [])[:2])}."
                    ),
                    "chat_prompt": (
                        f"Quelles sont les conditions d'admission, filières et modalités pour étudier {tc['domaine_court']} à {u['nom']} "
                        f"avec mon profil ({series or 'Bac'}, moyenne {eff_avg}/20) ?"
                    ),
                })

        # B. IPES autorisés MINESUP pertinents pour les 2 meilleurs cursus
        lang_filter = "anglais" if system == "anglophone" else ""
        for rank_idx, tc in enumerate(top_cursus[:2]):
            c_def = cursus_by_id[tc["id"]]
            kw = c_def["ipes_keywords"][0]
            ipes_hits = self.tools.search_ipes(
                mot_cle=kw,
                ville=ville if mobility == "ville" else "",
                region=region if mobility == "region" else "",
                langue=lang_filter,
                limit=8,
            ).get("resultats", [])
            if len(ipes_hits) < 3:
                ipes_hits = self.tools.search_ipes(
                    mot_cle=kw,
                    region=region if mobility != "pays" else "",
                    limit=8,
                ).get("resultats", [])
            if len(ipes_hits) < 3:
                ipes_hits = self.tools.search_ipes(mot_cle=kw, limit=6).get("resultats", [])

            for ip in ipes_hits[:5]:
                iid = ip.get("id", "")
                if not iid or iid in seen_keys:
                    continue
                seen_keys.add(iid)
                full_ip = self.tools.ipes_by_id.get(iid, {})
                frais_txt = full_ip.get("frais_scolarite_indicatifs") or f"{c_def['ipes_min_cost_fcfa']:,} – {c_def['ipes_typical_cost_fcfa']:,} FCFA/an (indicatif)".replace(",", " ")
                min_c, max_c = _parse_fcfa_range(frais_txt)
                bud_score, bud_label = self._compute_budget_score(budget_max, min_c, max_c, is_public=False)
                prox_score, prox_label = self._compute_proximity_score(ville, region, ip.get("ville", ""), ip.get("region", ""), mobility)
                rel_score = 92.0 if rank_idx == 0 else 80.0
                rank_bonus = 4.0 if full_ip.get("classement_et_distinctions") else 0.0
                score = round(min(98.0, 0.36 * rel_score + 0.30 * bud_score + 0.24 * prox_score + 0.10 * min(100.0, 65.0 + eff_avg * 2.0) + rank_bonus), 1)
                dips = ", ".join((ip.get("diplomes_offerts") or [])[:3])
                results.append({
                    "id": iid,
                    "ipes_id": iid,
                    "category": "ipes",
                    "category_label": "IPES Autorisé MINESUP",
                    "nom": ip.get("denomination", ""),
                    "ville": ip.get("ville", ""),
                    "region": ip.get("region", ""),
                    "systeme": ", ".join(ip.get("langues") or ["Français"]),
                    "frais_indicatifs": frais_txt,
                    "budget_compatible": bud_score >= 70.0,
                    "budget_label": bud_label,
                    "proximity_label": prox_label,
                    "cursus_cible": tc["domaine_court"],
                    "score": score,
                    "site_web": (ip.get("sites_web") or [""])[0],
                    "justification": (
                        f"IPES autorisé MINESUP proposant {tc['domaine_court']} ({dips or 'BTS/Licence'}) à {ip.get('ville', '')} — "
                        f"{prox_label} · {bud_label}."
                    ),
                    "chat_prompt": (
                        f"Donne-moi la fiche complète, les frais indicatifs et les modalités pour faire {tc['domaine_court']} à {ip.get('denomination', '')} ({ip.get('ville', '')})."
                    ),
                })

        results.sort(key=lambda x: (-x["score"], 0 if x["budget_compatible"] else 1))
        # Assurer un bon équilibre Public + IPES dans le top 8
        publics = [r for r in results if r["category"] == "public"][:4]
        ipes_list = [r for r in results if r["category"] == "ipes"][:4]
        merged = sorted(publics + ipes_list, key=lambda x: -x["score"])
        return merged

    def parse_bulletin(
        self,
        *,
        filename: str = "",
        mime_type: str = "",
        raw_bytes: bytes = b"",
        text_content: str = "",
    ) -> dict[str, Any]:
        """Extrait automatiquement les matières, notes, coefficients et groupes d'un bulletin (Image via Gemini Vision ou Texte/CSV)."""
        # 1. Si image + Gemini configuré -> extraction structurée Vision
        if raw_bytes and mime_type.startswith("image/") and Config.GEMINI_API_KEY and Config.GEMINI_API_KEY != "your_gemini_api_key_here":
            try:
                from google import genai
                from google.genai import types

                client = genai.Client(api_key=Config.GEMINI_API_KEY)
                prompt = (
                    "Tu es un extracteur précis de bulletins scolaires camerounais (Primaire, Collège, Lycée Général, Lycée Technique, GCE). "
                    "Extrais STRICTEMENT en JSON valide (sans markdown) les champs suivants :\n"
                    '{"classe": "ex. Seconde C2 ou Terminale D", "series": "ex. Bac C ou F4", "moyenne_generale": 12.12, '
                    '"moyenne_anterieure": null, "subjects": [{"matiere": "Mathématiques", "note": 14.5, "coef": 4, "groupe": "1er Groupe (Sciences)"}]}\n'
                    "Utilise les notes sur 20 (MOY ou NOTE TRIM). Si un champ est illisible, mets null. Ne fabrique aucune matière absente."
                )
                resp = client.models.generate_content(
                    model=Config.GEMINI_MODEL,
                    contents=[
                        types.Part.from_bytes(data=raw_bytes, mime_type=mime_type),
                        prompt,
                    ],
                    config=types.GenerateContentConfig(temperature=0.0, max_output_tokens=1600),
                )
                raw_txt = (getattr(resp, "text", "") or "").strip()
                m_json = re.search(r"\{[\s\S]*\}", raw_txt)
                if m_json:
                    parsed = json.loads(m_json.group(0))
                    subjects = self._clean_subjects(parsed.get("subjects"))
                    if subjects:
                        return {
                            "ok": True,
                            "source": "gemini-vision",
                            "classe": str(parsed.get("classe") or ""),
                            "series": str(parsed.get("series") or ""),
                            "moyenne_generale": parsed.get("moyenne_generale"),
                            "moyenne_anterieure": parsed.get("moyenne_anterieure"),
                            "subjects": subjects,
                        }
            except Exception as exc:
                logger.warning("Extraction Gemini Vision du bulletin échouée : %s", exc)

        # 2. Fallback / Texte structuré (CSV, JSON, ou lignes "Matière : 14.5 coef 4")
        content = text_content or (raw_bytes.decode("utf-8", errors="ignore") if raw_bytes and not mime_type.startswith("image/") else "")
        if content.strip():
            # Essai JSON
            try:
                obj = json.loads(content)
                if isinstance(obj, dict) and isinstance(obj.get("subjects"), list):
                    subs = self._clean_subjects(obj["subjects"])
                    if subs:
                        return {
                            "ok": True,
                            "source": "json",
                            "classe": str(obj.get("classe") or ""),
                            "series": str(obj.get("series") or ""),
                            "moyenne_generale": obj.get("moyenne_generale"),
                            "moyenne_anterieure": obj.get("moyenne_anterieure"),
                            "subjects": subs,
                        }
            except (json.JSONDecodeError, TypeError, ValueError):
                logger.debug("Contenu bulletin non JSON, bascule vers le parseur CSV/texte.")

            # Essai CSV / texte ligne par ligne
            extracted: list[dict[str, Any]] = []
            for line in content.splitlines():
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                # Format CSV : Matiere,Note,Coef,Groupe (ou ;)
                sep = ";" if ";" in line else ("," if line.count(",") >= 1 else None)
                if sep:
                    cols = [c.strip() for c in line.split(sep)]
                    if len(cols) >= 2:
                        try:
                            note = float(cols[1].replace(",", ".").replace("/20", ""))
                            coef = float(cols[2].replace(",", ".")) if len(cols) >= 3 and cols[2] else 1.0
                            grp = cols[3] if len(cols) >= 4 and cols[3] else "Général"
                            extracted.append({"matiere": cols[0], "note": note, "coef": coef, "groupe": grp})
                            continue
                        except ValueError:
                            pass
                # Format texte libre : "Mathématiques : 14.5/20 (coef 5)"
                m = re.match(r"^([A-Za-zÀ-ÿ0-9\s'&\-/]+?)[\s:=-]+(\d{1,2}(?:[.,]\d{1,2})?)\s*(?:/\s*20)?(?:.*?coef[^\d]*(\d+(?:[.,]\d+)?))?", line, flags=re.IGNORECASE)
                if m:
                    extracted.append({
                        "matiere": m.group(1).strip(),
                        "note": float(m.group(2).replace(",", ".")),
                        "coef": float(m.group(3).replace(",", ".")) if m.group(3) else 1.0,
                        "groupe": "Général",
                    })
            subs = self._clean_subjects(extracted)
            if subs:
                return {
                    "ok": True,
                    "source": "text-parser",
                    "classe": "",
                    "series": "",
                    "moyenne_generale": None,
                    "moyenne_anterieure": None,
                    "subjects": subs,
                }

        return {
            "ok": False,
            "error": (
                "Impossible d'extraire automatiquement les notes de ce fichier. "
                "Importez un bulletin image net (avec clé Gemini active), un fichier CSV (`Matière;Note;Coef;Groupe`) ou saisissez vos matières directement."
            ),
        }

    def get_presets_payload(self) -> dict[str, Any]:
        return {
            "presets": LEVEL_PRESETS,
            "domains": [{"id": c["id"], "label": c["domaine_court"], "nom": c["nom"]} for c in CURSUS_CATALOG],
            "regions": sorted(self.tools.by_region_city.keys()),
            "villes_par_region": {r: sorted(cities.keys()) for r, cities in self.tools.by_region_city.items()},
        }

    def get_concours_payload(self, niveau: str = "") -> dict[str, Any]:
        nv = normalize_text(niveau)
        items = [c for c in CONCOURS_CATALOG if not nv or c["niveau"] == nv]
        return {"total": len(items), "concours": items}

    def get_universities_payload(
        self,
        region: str = "",
        category: str = "",
        query: str = "",
        domaine: str = "",
        diplome: str = "",
        langue: str = "",
        systeme: str = "",
        private_type: str = "",
        page: int = 1,
        per_page: int = 6,
        limit: int | None = None,
    ) -> dict[str, Any]:
        reg_n = normalize_region(region)
        cat_n = normalize_text(category)
        q_n = normalize_text(query)
        sys_n = normalize_text(systeme)
        ptype_n = normalize_text(private_type)
        safe_page = max(1, int(page or 1))
        safe_per_page = max(1, min(int(limit if limit is not None else (per_page or 6)), 120))

        all_public = list(self.universities_data.get("universites_etat", []))
        public_list = []
        if cat_n in ("", "all", "public"):
            for u in all_public:
                if reg_n and normalize_region(u.get("region", "")) != reg_n:
                    continue
                if sys_n and sys_n not in normalize_text(str(u.get("systeme", ""))):
                    continue
                if q_n:
                    blob = normalize_text(
                        " ".join([
                            str(u.get("nom", "")),
                            str(u.get("sigle", "")),
                            str(u.get("ville", "")),
                            str(u.get("region", "")),
                            str(u.get("systeme", "")),
                            " ".join(u.get("facultes", []) or []),
                            " ".join(u.get("grandes_ecoles_instituts", []) or []),
                        ])
                    )
                    if q_n not in blob:
                        continue
                public_list.append(u)

        all_private_raw = list(self.universities_data.get("universites_privees_et_grands_ipes", []))
        private_list = []
        if cat_n in ("", "all", "private", "prive"):
            for idx, item in enumerate(all_private_raw, start=1):
                ville_raw = str(item.get("ville", ""))
                cat_label = str(item.get("categorie", ""))
                first_city = ville_raw.split("/")[0].split("(")[0].strip()
                inferred_region = CITY_TO_REGION.get(normalize_text(first_city), "")
                if not inferred_region:
                    for c_key, r_val in CITY_TO_REGION.items():
                        if c_key and c_key in normalize_text(ville_raw):
                            inferred_region = r_val
                            break
                is_confessionnelle = "confessionnelle" in normalize_text(cat_label)
                is_univ = "universite privee" in normalize_text(cat_label)
                etab_type = "universite" if is_univ else "grand_institut"

                if reg_n and normalize_region(inferred_region) != reg_n:
                    continue
                if ptype_n:
                    if ptype_n == "universite" and not is_univ:
                        continue
                    if ptype_n == "confessionnelle" and not is_confessionnelle:
                        continue
                    if ptype_n == "grand_institut" and is_univ:
                        continue
                if q_n:
                    blob = normalize_text(
                        " ".join([
                            str(item.get("nom", "")),
                            ville_raw,
                            inferred_region,
                            cat_label,
                            str(item.get("points_cles", "")),
                        ])
                    )
                    if q_n not in blob:
                        continue
                private_list.append(
                    {
                        "id": f"UNIV-PRIV-{idx:02d}",
                        "nom": str(item.get("nom", "")),
                        "ville": ville_raw,
                        "region": inferred_region or "Cameroun",
                        "categorie": cat_label,
                        "type_etab": etab_type,
                        "points_cles": str(item.get("points_cles", "")),
                    }
                )

        ipes_list = []
        ipes_matched = 0
        ipes_total_pages = 1
        if cat_n in ("", "all", "ipes"):
            if q_n or region or domaine or diplome or langue:
                search_res = self.tools.search_ipes(
                    mot_cle=query,
                    region=region,
                    domaine=domaine,
                    diplome=diplome,
                    langue=langue,
                    limit=500,
                )
                all_matched = search_res.get("resultats", [])
                ipes_matched = int(search_res.get("total_trouve", len(all_matched)))
            else:
                all_matched = self.tools.ipes_list
                ipes_matched = len(all_matched)

            ipes_total_pages = max(1, (ipes_matched + safe_per_page - 1) // safe_per_page)
            safe_page = min(safe_page, ipes_total_pages)
            start_idx = (safe_page - 1) * safe_per_page
            ipes_list = all_matched[start_idx : start_idx + safe_per_page]

        stats = self.tools.summary_stats
        return {
            "public_count": len(public_list),
            "public_universities": public_list,
            "private_count": len(private_list),
            "private_universities": private_list,
            "ipes_total_national": len(self.tools.ipes_list),
            "ipes_matched_count": ipes_matched,
            "ipes_page": safe_page,
            "ipes_per_page": safe_per_page,
            "ipes_total_pages": ipes_total_pages,
            "ipes_sample": ipes_list,
            "domains_list": list(stats.get("ipes_by_domain", {}).keys()),
            "diplomas_list": list(stats.get("ipes_by_diploma", {}).keys()),
            "region_counts": {r: sum(len(v) for v in cities.values()) for r, cities in self.tools.by_region_city.items()},
        }

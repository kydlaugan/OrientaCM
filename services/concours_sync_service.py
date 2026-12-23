"""Service de gestion, stockage ORM et synchronisation Web des concours nationaux du Cameroun."""

from __future__ import annotations

import hashlib
import re
from typing import Any

from django.db.models import Max, Q
from django.utils import timezone
from django.utils.text import slugify

from scoguide.models import Concours
from services.recommendation_engine import CONCOURS_CATALOG
from services.web_search_service import CameroonWebSearchService

# Concours officiels complémentaires couvrant tout l'écosystème camerounais (BEPC, Bac/GCE, Licence)
EXTRA_OFFICIAL_CONCOURS: list[dict[str, str]] = [
    {
        "id": "iai_cameroun",
        "nom": "IAI-Cameroun — Institut Africain d'Informatique",
        "niveau": "bac",
        "niveau_label": "Bac / GCE A-Level",
        "series": "Bac C, D, E, TI, F / GCE A-Level",
        "ville": "Yaoundé (Nkolanga) & centres régionaux",
        "domaine": "Génie Logiciel, Systèmes & Réseaux, Maintenance Informatique",
        "periode_habituelle": "Juillet – Septembre",
        "frais_dossier": "20 000 FCFA (indicatif)",
        "tutelle": "École Inter-États / MINESUP",
        "pieces_cles": "Fiche en ligne, acte de naissance, diplôme Bac/GCE certifié, certificat médical, quittance",
    },
    {
        "id": "enspd_douala",
        "nom": "ENSPD — École Nationale Supérieure Polytechnique de Douala",
        "niveau": "bac",
        "niveau_label": "Bac / GCE A-Level",
        "series": "Bac C, D, E, F, TI / GCE A-Level Science",
        "ville": "Douala",
        "domaine": "Génie Industriel, Informatique, Maritime, Énergétique, Génie Civil, Automobile",
        "periode_habituelle": "Juin – Août",
        "frais_dossier": "20 000 FCFA (indicatif)",
        "tutelle": "Université de Douala / MINESUP",
        "pieces_cles": "Fiche en ligne ENSPD, relevés Probatoire & Bac certifiés, acte de naissance, reçu bancaire",
    },
    {
        "id": "enspm_maroua",
        "nom": "ENSPM — École Nationale Supérieure Polytechnique de Maroua",
        "niveau": "bac",
        "niveau_label": "Bac / GCE A-Level",
        "series": "Bac C, D, E, F, TI / GCE A-Level Science",
        "ville": "Maroua",
        "domaine": "Informatique, Télécoms, Énergies Renouvelables, Génie Civil, Agriculture, Hydraulique",
        "periode_habituelle": "Juillet – Septembre",
        "frais_dossier": "20 000 FCFA (indicatif)",
        "tutelle": "Université de Maroua / MINESUP",
        "pieces_cles": "Fiche en ligne, acte de naissance, relevés & diplôme Bac certifiés, certificat médical",
    },
    {
        "id": "nahpi_bamenda",
        "nom": "NAHPI — National Higher Polytechnic Institute (University of Bamenda)",
        "niveau": "bac",
        "niveau_label": "GCE A-Level / Bac",
        "series": "GCE A-Level Science (2+ papers) / Bac C, D, E, F",
        "ville": "Bambili / Bamenda",
        "domaine": "Computer Engineering, Civil Engineering, Electrical & Electronic, Mechanical, Chemical Engineering",
        "periode_habituelle": "Juillet – Septembre",
        "frais_dossier": "20 000 FCFA (indicatif)",
        "tutelle": "University of Bamenda / MINESUP",
        "pieces_cles": "Online form, GCE O/A-Level or Bac transcripts, birth certificate, medical certificate, fee receipt",
    },
    {
        "id": "ens_cameroun",
        "nom": "ENS — Écoles Normales Supérieures (Yaoundé, Maroua, Bertoua, Bambili)",
        "niveau": "bac",
        "niveau_label": "Bac / GCE A-Level (1er cycle) & Licence (2nd cycle)",
        "series": "Toutes séries selon la filière disciplinaire (Maths, Lettres, Info, Sciences, Langues)",
        "ville": "Yaoundé / Maroua / Bertoua / Bambili",
        "domaine": "Enseignement Secondaire Général (DIPES I & DIPES II), Conseiller d'Orientation",
        "periode_habituelle": "Juillet – Octobre",
        "frais_dossier": "20 000 FCFA (indicatif)",
        "tutelle": "MINESUP",
        "pieces_cles": "Fiche en ligne, acte de naissance, diplôme certifié, casier judiciaire B3, certificat médical",
    },
    {
        "id": "enset_cameroun",
        "nom": "ENSET — Écoles Normales Supérieures d'Enseignement Technique (Douala, Ebolowa, Kumba, Bambili)",
        "niveau": "bac",
        "niveau_label": "Bac Technique / Général / GCE A-Level",
        "series": "Bac F, E, G, CG, ACA, C, D, TI / GCE A-Level",
        "ville": "Douala / Ebolowa / Kumba / Bambili",
        "domaine": "Enseignement Technique (Génie Civil, Électrique, Mécanique, Informatique, Gestion, Couture)",
        "periode_habituelle": "Juillet – Octobre",
        "frais_dossier": "20 000 FCFA (indicatif)",
        "tutelle": "MINESUP",
        "pieces_cles": "Fiche en ligne, acte de naissance, diplômes certifiés, casier judiciaire B3, certificat médical",
    },
    {
        "id": "iut_cameroun",
        "nom": "IUT — Instituts Universitaires de Technologie (Douala, Bandjoun, Ngaoundéré, Mbalmayo)",
        "niveau": "bac",
        "niveau_label": "Bac / GCE A-Level",
        "series": "Bac C, D, E, F, G, TI, A4 (selon spécialité DUT/BTS)",
        "ville": "Douala / Bandjoun / Ngaoundéré / Mbalmayo",
        "domaine": "Génie Informatique, Génie Civil, Génie Électrique, Maintenance, Gestion des Entreprises, Bois",
        "periode_habituelle": "Juillet – Septembre",
        "frais_dossier": "20 000 FCFA (indicatif)",
        "tutelle": "Universités d'État / MINESUP",
        "pieces_cles": "Fiche d'inscription en ligne, relevés Probatoire & Bac, acte de naissance, quittance",
    },
    {
        "id": "issea_yaounde",
        "nom": "ISSEA — Institut Sous-Régional de Statistique et d'Économie Appliquée",
        "niveau": "bac",
        "niveau_label": "Bac C, D, E / Licence Maths-Éco",
        "series": "Bac C, D, E (cycle ITS/AS) ou Licence Maths/Éco (cycle ISE)",
        "ville": "Yaoundé",
        "domaine": "Statistique, Data Science, Actuariat, Économétrie, Économie Appliquée",
        "periode_habituelle": "Février – Avril",
        "frais_dossier": "15 000 – 25 000 FCFA (indicatif)",
        "tutelle": "CEMAC / ISSEA",
        "pieces_cles": "Fiche d'inscription ISSEA, acte de naissance, diplômes/attestations certifiés, photos 4x4",
    },
    {
        "id": "egcim_esmv",
        "nom": "EGCIM & ESMV — Génie Chimique, Mines & Médecine Vétérinaire (Ngaoundéré)",
        "niveau": "bac",
        "niveau_label": "Bac C, D / GCE A-Level Science",
        "series": "Bac C, D / GCE A-Level (Maths, Physique, Chimie, Biologie)",
        "ville": "Ngaoundéré",
        "domaine": "Génie Chimique, Industries Minérales, Pétrole, Sciences & Médecine Vétérinaire",
        "periode_habituelle": "Juillet – Septembre",
        "frais_dossier": "20 000 FCFA (indicatif)",
        "tutelle": "Université de Ngaoundéré / MINESUP",
        "pieces_cles": "Fiche en ligne, acte de naissance, relevés & Bac certifiés, certificat médical, quittance",
    },
    {
        "id": "injs_yaounde",
        "nom": "INJS — Institut National de la Jeunesse et des Sports",
        "niveau": "bac",
        "niveau_label": "Bac / GCE A-Level (ou BEPC selon cycle)",
        "series": "Toutes séries + aptitude physique et sportive",
        "ville": "Yaoundé",
        "domaine": "Éducation Physique et Sportive, Animation de Jeunesse, Management du Sport",
        "periode_habituelle": "Juin – Août",
        "frais_dossier": "15 000 – 20 000 FCFA (indicatif)",
        "tutelle": "MINSEP / MINJEC / MINESUP",
        "pieces_cles": "Demande timbrée, certificat médical d'aptitude sportive, diplôme certifié, acte de naissance, B3",
    },
    {
        "id": "iford_yaounde",
        "nom": "IFORD — Institut de Formation et de Recherche Démographiques",
        "niveau": "licence",
        "niveau_label": "Licence / Master (Bac+3 minimum)",
        "series": "Licence Maths, Statistique, Économie, Sociologie, Géographie, Sciences Sociales",
        "ville": "Yaoundé",
        "domaine": "Démographie, Statistiques Sociales, Politiques Publiques de Population",
        "periode_habituelle": "Janvier – Mars",
        "frais_dossier": "Selon communiqué annuel IFORD",
        "tutelle": "Institution Inter-États / Université de Yaoundé II",
        "pieces_cles": "Dossier de candidature IFORD, diplôme Licence certifié, relevés universitaires, CV, acte de naissance",
    },
    {
        "id": "emia_cameroun",
        "nom": "EMIA — École Militaire Interarmées (Officiers d'Active)",
        "niveau": "licence",
        "niveau_label": "Licence / Master (ou Bac pour cycles spécifiques)",
        "series": "Licence universitaire (toutes disciplines) + conditions d'âge et d'aptitude physique",
        "ville": "Yaoundé (centres dans les 10 régions)",
        "domaine": "Défense Nationale, Commandement Militaire, Génie Militaire, Santé Militaire",
        "periode_habituelle": "Mars – Juin (selon communiqué MINDEF)",
        "frais_dossier": "Selon communiqué MINDEF",
        "tutelle": "MINDEF (Ministère de la Défense)",
        "pieces_cles": "Demande timbrée, acte de naissance, casier judiciaire B3, diplôme certifié, certificat de célibat/médical",
    },
    {
        "id": "dgsn_police",
        "nom": "DGSN — Concours de la Sûreté Nationale (Gardiens de la Paix, Inspecteurs, Officiers, Commissaires)",
        "niveau": "bepc",
        "niveau_label": "BEPC / Probatoire / Bac / Licence (selon corps)",
        "series": "BEPC (GPX), Probatoire (IP), Bac (OP), Licence Droit/Sc.Po/Éco (CP)",
        "ville": "Yaoundé & 10 chefs-lieux de région",
        "domaine": "Sécurité Publique, Police Judiciaire, Renseignement, Ordre Public",
        "periode_habituelle": "Selon arrêté présidentiel / DGSN",
        "frais_dossier": "15 000 – 25 000 FCFA (indicatif)",
        "tutelle": "DGSN (Délégation Générale à la Sûreté Nationale)",
        "pieces_cles": "Inscription en ligne concours-dgsn.cm, acte de naissance, diplôme certifié, casier B3, certificat médical",
    },
    {
        "id": "minefop_cqp_dqp",
        "nom": "MINEFOP — Examens Nationaux CQP & DQP (Formations Professionnelles sans Bac)",
        "niveau": "bepc",
        "niveau_label": "CEP / BEPC / Sans Bac",
        "series": "Ouvert dès le niveau 3ème / BEPC ou sans diplôme selon le métier",
        "ville": "Toutes les 10 régions (Centres agréés MINEFOP)",
        "domaine": "Mécanique Auto, Électricité, Couture, Informatique Bureautique, Infographie, Cuisine, BTP",
        "periode_habituelle": "Sessions annuelles (Juin – Octobre)",
        "frais_dossier": "10 000 – 20 000 FCFA (indicatif)",
        "tutelle": "MINEFOP",
        "pieces_cles": "Attestation de formation en centre agréé MINEFOP, acte de naissance, photos 4x4, quittance",
    },
]

WEB_SYNC_QUERIES = [
    "concours officiel cameroun MINESUP 2025 2026 communiqué ouverture",
    "concours ENSPY FMSB ESSEC ESSTIC ENSTP cameroun 2025 2026",
    "concours ENAM IRIC MINFOPRA MINSANTE IDE cameroun 2025 2026",
]


def _detect_level_from_text(text: str) -> tuple[str, str]:
    low = (text or "").lower()
    if any(k in low for k in ("enam", "iric", "iford", "licence", "master", "doctorat", "magistrat", "commissaire")):
        return "licence", "Licence / Master"
    if any(k in low for k in ("bepc", "o-level", "enieg", "eniet", "aide-soignant", "cap ", "cqp", "dqp")):
        return "bepc", "BEPC / CAP / GCE O-Level"
    return "bac", "Bac / GCE A-Level"


def _clean_web_title(title: str) -> str:
    cleaned = re.sub(r"\s+", " ", (title or "").strip())
    cleaned = re.sub(r"\s*[\|\-–—]\s*(Kamerpower|InfosConcoursEducation|MINESUP|Mina|Cameroon).*$", "", cleaned, flags=re.I)
    return cleaned[:210].strip(" -|:")


def ensure_concours_seeded() -> int:
    """Garantit que le référentiel officiel de base des concours est présent dans Django ORM."""
    if Concours.objects.exists():
        return Concours.objects.count()
    return seed_official_concours()


def seed_official_concours() -> int:
    """Insère/met à jour de manière idempotente tous les concours officiels vérifiés."""
    now = timezone.now()
    all_items = [*CONCOURS_CATALOG, *EXTRA_OFFICIAL_CONCOURS]
    upserted = 0
    for item in all_items:
        slug = slugify(item["id"])[:120]
        if not slug:
            continue
        Concours.objects.update_or_create(
            slug=slug,
            defaults={
                "nom": item["nom"][:220],
                "niveau": item.get("niveau", "bac"),
                "niveau_label": item.get("niveau_label", "Bac / GCE A-Level")[:100],
                "series": item.get("series", "")[:220],
                "ville": item.get("ville", "Cameroun")[:160],
                "domaine": item.get("domaine", "")[:260],
                "periode_habituelle": item.get("periode_habituelle", "Annuel")[:140],
                "frais_dossier": item.get("frais_dossier", "Selon arrêté")[:120],
                "tutelle": item.get("tutelle", "MINESUP")[:180],
                "pieces_cles": item.get("pieces_cles", ""),
                "is_web_discovered": False,
                "last_synced_at": now,
            },
        )
        upserted += 1
    return upserted


def sync_concours_from_web(*, max_queries: int = 3) -> dict[str, Any]:
    """Synchronise la base Django Concours avec la veille web en temps réel (MINESUP/portails CM)."""
    seeded = seed_official_concours()
    web = CameroonWebSearchService(timeout=8.0, max_results=5)
    now = timezone.now()
    web_upserted = 0

    existing_titles = {c.nom.lower() for c in Concours.objects.all()}

    for query in WEB_SYNC_QUERIES[:max_queries]:
        res = web.search_and_condense(query=query, top_k=5)
        for hit in res.get("results", []):
            title = _clean_web_title(str(hit.get("title") or ""))
            snippet = str(hit.get("snippet") or "").strip()
            url = str(hit.get("url") or "").strip()
            if len(title) < 12 or not url:
                continue
            combined = f"{title} {snippet}".lower()
            if "concours" not in combined and "admission" not in combined and "recrutement" not in combined:
                continue
            if title.lower() in existing_titles:
                continue

            niveau, niveau_label = _detect_level_from_text(combined)
            digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:8]
            slug = f"web-{slugify(title)[:95]}-{digest}"[:120]

            Concours.objects.update_or_create(
                slug=slug,
                defaults={
                    "nom": title,
                    "niveau": niveau,
                    "niveau_label": niveau_label,
                    "series": "Voir communiqué officiel / demander à l'Assistant IA",
                    "ville": "Cameroun",
                    "domaine": "Concours national / Communiqué actualisé",
                    "periode_habituelle": "Session 2025–2026 (veille web)",
                    "frais_dossier": "Selon arrêté officiel",
                    "tutelle": str(hit.get("domain") or "Portail officiel Cameroun")[:180],
                    "pieces_cles": snippet[:500] or "Consultez le communiqué officiel ou l'Assistant IA.",
                    "source_url": url[:500],
                    "is_web_discovered": True,
                    "last_synced_at": now,
                },
            )
            existing_titles.add(title.lower())
            web_upserted += 1

    return {
        "seeded": seeded,
        "web_upserted": web_upserted,
        "total_db": Concours.objects.count(),
        "synced_at": now.replace(microsecond=0).isoformat(),
    }


def query_concours(niveau: str = "", query: str = "") -> dict[str, Any]:
    """Interroge la table Django Concours (auto-seed si vide) avec filtres niveau & recherche."""
    ensure_concours_seeded()

    qs = Concours.objects.all()
    niv = (niveau or "").strip().lower()
    if niv in ("bepc", "bac", "licence", "autre"):
        qs = qs.filter(niveau=niv)

    q = (query or "").strip()
    if q:
        qs = qs.filter(
            Q(nom__icontains=q)
            | Q(domaine__icontains=q)
            | Q(series__icontains=q)
            | Q(ville__icontains=q)
            | Q(tutelle__icontains=q)
            | Q(pieces_cles__icontains=q)
        )

    items = [c.serialize() for c in qs]
    last_sync = Concours.objects.aggregate(ts=Max("last_synced_at")).get("ts")
    web_count = Concours.objects.filter(is_web_discovered=True).count()

    return {
        "concours": items,
        "total": len(items),
        "total_stored": Concours.objects.count(),
        "web_discovered_count": web_count,
        "last_synced_at": last_sync.replace(microsecond=0).isoformat() if last_sync else None,
        "data_source": "django_db_with_web_sync",
    }

"""Synchronise les données enrichies (tarifs, classements, marché de l'emploi, parcours)
dans ipes_structured.json et rag_chunks.jsonl, puis lance la réindexation ChromaDB.

Idempotent : peut être relancé à tout moment sans créer de doublons.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import Config

MARKET_PATH = Config.RAG_DATA_DIR / "marche_emploi_et_parcours_cm.json"
TUITION_PATH = Config.RAG_DATA_DIR / "tarifs_et_classement_ipes_cm.json"
UNIVERSITIES_PATH = Config.RAG_DATA_DIR / "universites_publiques_et_privees_cm.json"
SCHOOL_GUIDE_PATH = Config.RAG_DATA_DIR / "orientation_scolaire_complete_cm.json"
ENRICH_PREFIX = "ENRICH-"


def _merge_unique(existing: list[str] | None, additions: list[str]) -> list[str]:
    res = list(existing or [])
    seen = {x.strip().lower() for x in res if x}
    for item in additions:
        clean = (item or "").strip()
        if clean and clean.lower() not in seen:
            res.append(clean)
            seen.add(clean.lower())
    return res


def enrich_ipes_structured(tuition_data: dict[str, Any]) -> int:
    ipes_list: list[dict[str, Any]] = json.loads(Config.IPES_PATH.read_text(encoding="utf-8"))
    by_id = {ip["id"]: ip for ip in ipes_list}
    updated_count = 0

    for entry in tuition_data.get("tarifs_grands_etablissements", []):
        ipes_id = entry.get("ipes_id")
        if not ipes_id or ipes_id not in by_id:
            continue
        ip = by_id[ipes_id]
        contacts = ip.setdefault("contacts", {})
        site = (entry.get("site_web") or "").strip()
        if site and "|" not in site:
            contacts["sites_web"] = _merge_unique(contacts.get("sites_web"), [site])
        ip["frais_scolarite_indicatifs"] = entry.get("frais_scolarite_indicatifs", "")
        ip["classement_et_distinctions"] = entry.get("classement_distinction", "")
        ip["mise_a_jour_enrichie"] = tuition_data.get("meta", {}).get("derniere_mise_a_jour", "2026")
        updated_count += 1

    # Aussi enrichir IPES-LIT-084 (second bloc IUG Douala)
    if "IPES-LIT-083" in by_id and "IPES-LIT-084" in by_id:
        src = by_id["IPES-LIT-083"]
        dst = by_id["IPES-LIT-084"]
        dst.setdefault("contacts", {})["sites_web"] = _merge_unique(
            dst.get("contacts", {}).get("sites_web"),
            src.get("contacts", {}).get("sites_web", []),
        )
        dst["frais_scolarite_indicatifs"] = src.get("frais_scolarite_indicatifs", "")
        dst["classement_et_distinctions"] = src.get("classement_et_distinctions", "")
        dst["mise_a_jour_enrichie"] = src.get("mise_a_jour_enrichie", "2026")
        updated_count += 1

    Config.IPES_PATH.write_text(json.dumps(ipes_list, ensure_ascii=False, indent=2), encoding="utf-8")
    return updated_count


def build_enriched_chunks(
    market_data: dict[str, Any],
    tuition_data: dict[str, Any],
    universities_data: dict[str, Any] | None = None,
    school_guide_data: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    chunks: list[dict[str, Any]] = []

    # 1. Comparatif des parcours post-Bac au Cameroun
    parcours_lines = [
        "Comparatif officiel et pratique des parcours post-Bac au Cameroun (BTS, HND, Licence Pro, Master, CPGE, Ingénieur) — mise à jour 2026 :",
        f"Repère national : SMIG secteur formel = {market_data['meta']['smig_formel_mensuel_fcfa']} FCFA/mois ; Bilinguisme FR/EN = {market_data['meta']['bonus_bilinguisme_fr_en']}.",
    ]
    for p in market_data.get("comparatif_parcours_post_bac", []):
        parcours_lines.append(
            f"- {p['cycle']} ({p['duree']}) | Accès : {p['acces']} | Coût indicatif : {p['cout_annuel_indicatif_fcfa']} | Points forts : {p['avantages']}"
        )
    chunks.append({
        "chunk_id": f"{ENRICH_PREFIX}PARCOURS-001",
        "doc_type": "market_career",
        "title": "Comparatif des parcours post-Bac au Cameroun (BTS, HND, Licence Pro, Master, CPGE, Ingénieur)",
        "text": "\n".join(parcours_lines),
        "metadata": {
            "source": "Mise à jour marché & parcours Cameroun 2026",
            "category": "parcours",
            "diplomes": ["BTS", "HND", "Licence Professionnelle", "Master Professionnel", "Ingénieur", "CPGE"],
            "langues": ["français", "anglais"],
            "pages": [],
        },
    })

    # 2. Un chunk riche par grand secteur / métier (marché, salaires FCFA, parcours, employeurs)
    for idx, sec in enumerate(market_data.get("secteurs", []), 1):
        sal_parts = [f"{k.replace('_', ' ')} : {v}" for k, v in sec.get("salaires_mensuels_fcfa", {}).items()]
        text = (
            f"Domaine : {sec['domaine']} (Marché de l'emploi Cameroun 2025-2026)\n"
            f"Demande sur le marché : {sec['demande_marche']}\n"
            f"Séries Bac / GCE recommandées : {', '.join(sec.get('series_bac_recommandees', []))}\n"
            f"Parcours conseillés : {' ; '.join(sec.get('parcours_types', []))}\n"
            f"Métiers porteurs : {', '.join(sec.get('metiers_porteurs', []))}\n"
            f"Salaires mensuels indicatifs au Cameroun (FCFA) : {' | '.join(sal_parts)}\n"
            f"Employeurs types : {sec.get('employeurs_types', '')}\n"
            f"Compétences clés recherchées : {sec.get('competences_cles', '')}"
        )
        chunks.append({
            "chunk_id": f"{ENRICH_PREFIX}MARKET-{idx:03d}",
            "doc_type": "market_career",
            "title": f"Marché de l'emploi, salaires FCFA et parcours : {sec['domaine']}",
            "text": text,
            "metadata": {
                "source": "Marché de l'emploi Cameroun 2025-2026",
                "sector_id": sec["id"],
                "langues": ["français", "anglais"],
                "pages": [],
            },
        })

    # 3. Fourchettes générales des frais de scolarité dans les IPES au Cameroun
    fg = tuition_data.get("fourchettes_generales_ipes_cameroun", {})
    tuition_overview = (
        "Grille générale des prix et frais de scolarité (pensions) dans les IPES au Cameroun (2025-2026, en FCFA) :\n"
        f"- BTS / HND (Bac +2) : {fg.get('bts_hnd_bac_plus_2', {}).get('pension_annuelle_fcfa', '')}. "
        f"Frais d'inscription/dossier : {fg.get('bts_hnd_bac_plus_2', {}).get('frais_inscription_dossier_fcfa', '')}. "
        f"{fg.get('bts_hnd_bac_plus_2', {}).get('notes', '')}\n"
        f"- Licence Professionnelle / Bachelor (Bac +3) : {fg.get('licence_pro_bachelor_bac_plus_3', {}).get('pension_annuelle_fcfa', '')}.\n"
        f"- Master Professionnel / Ingénieur / MBA (Bac +5) : {fg.get('master_ingenieur_mba_bac_plus_5', {}).get('pension_annuelle_fcfa', '')}.\n"
        f"- Modalités de paiement : {fg.get('modalites_paiement', '')}\n"
        f"Note : {tuition_data.get('meta', {}).get('avertissement', '')}"
    )
    chunks.append({
        "chunk_id": f"{ENRICH_PREFIX}TUITION-000",
        "doc_type": "tuition_and_rankings",
        "title": "Fourchettes de prix et frais de scolarité (pension FCFA) dans les IPES au Cameroun",
        "text": tuition_overview,
        "metadata": {
            "source": "Guide tarifs IPES Cameroun 2025-2026",
            "diplomes": ["BTS", "HND", "Licence Professionnelle", "Master Professionnel", "Ingénieur", "CPGE"],
            "langues": ["français", "anglais"],
            "pages": [],
        },
    })

    # 4. Classement MINESUP (Groupes I, II, III, Palmes d'or) & Actualités réglementaires 2023-2026
    cl = tuition_data.get("classement_minesup_et_reforme_2023_2026", {})
    chunks.append({
        "chunk_id": f"{ENRICH_PREFIX}RANKING-001",
        "doc_type": "tuition_and_rankings",
        "title": "Classement des meilleures IPES au Cameroun par le MINESUP (Groupes I, II, III, BTS/HND)",
        "text": (
            f"Classement et catégorisation des IPES au Cameroun (MINESUP / DAEQ-DAUQ) :\n"
            f"{cl.get('fonctionnement_classement_bts_hnd', '')}\n"
            "Catégories de classement :\n- " + "\n- ".join(cl.get("groupes_classement", [])) + "\n"
            "Établissements de référence régulièrement classés :\n- "
            + "\n- ".join(cl.get("etablissements_de_reference_reconnus", []))
        ),
        "metadata": {
            "source": "Classements MINESUP & Palmarès BTS/HND 2024-2026",
            "langues": ["français", "anglais"],
            "pages": [],
        },
    })

    chunks.append({
        "chunk_id": f"{ENRICH_PREFIX}MINESUP-2026",
        "doc_type": "minesup_update",
        "title": "Actualités réglementaires MINESUP 2023-2026 : Loi 2023, CNESP, assainissement et vérification des IPES",
        "text": (
            "Actualités et réformes récentes de l'enseignement supérieur privé au Cameroun (2023-2026) :\n- "
            + "\n- ".join(cl.get("actualites_reglementaires_2023_2026", []))
        ),
        "metadata": {
            "source": "MINESUP / CNESP 2023-2026",
            "langues": ["français", "anglais"],
            "pages": [],
        },
    })

    # 5. Un chunk par grand établissement (prix indicatifs + classement + site officiel)
    for idx, school in enumerate(tuition_data.get("tarifs_grands_etablissements", []), 1):
        city = school.get("ville", "")
        text = (
            f"Établissement : {school['nom']} ({city})\n"
            f"Site officiel : {school.get('site_web') or 'Contacter la scolarité'}\n"
            f"Classement / Distinctions : {school.get('classement_distinction', '')}\n"
            f"Frais de scolarité / Pension indicatifs (FCFA, 2025-2026) : {school.get('frais_scolarite_indicatifs', '')}\n"
            "Conseil : Confirmez toujours la fiche financière de l'année en cours directement auprès du service des admissions."
        )
        meta: dict[str, Any] = {
            "source": "Tarifs & Classements IPES Cameroun 2025-2026",
            "ville": city,
            "langues": ["français", "anglais"],
            "pages": [],
        }
        if school.get("ipes_id"):
            meta["ipes_id"] = school["ipes_id"]
        chunks.append({
            "chunk_id": f"{ENRICH_PREFIX}SCHOOL-{idx:03d}",
            "doc_type": "tuition_and_rankings",
            "title": f"Tarifs, classement et infos actualisées : {school['nom']} ({city})",
            "text": text,
            "metadata": meta,
        })

    # 6. Universités d'État (publiques), Grandes Écoles publiques & Panorama Universités Privées / IPES
    if universities_data:
        u_meta = universities_data.get("meta", {})
        pub_univs = universities_data.get("universites_etat", [])
        ge_pub = universities_data.get("grandes_ecoles_publiques_hors_universites", [])
        priv_univs = universities_data.get("universites_privees_et_grands_ipes", [])

        # 6a. Liste complète et officielle des 11 Universités d'État du Cameroun
        pub_lines = [
            f"Liste officielle complète des {len(pub_univs)} Universités d'État (publiques) du Cameroun (MINESUP — mise à jour {u_meta.get('derniere_mise_a_jour', '2026')}) :",
            f"Droits universitaires officiels : {u_meta.get('droits_universitaires_publics_fcfa', '50 000 FCFA / an')}.",
        ]
        for idx, u in enumerate(pub_univs, 1):
            ecoles_short = "; ".join(u.get("grandes_ecoles_instituts", [])[:3])
            pub_lines.append(
                f"{idx}. {u['nom']} ({u['sigle']}) — {u['ville']} ({u['region']}) | Système : {u['systeme']} | "
                f"Création : {u['creation']} | Grandes écoles / pôles : {ecoles_short} | Site : {u.get('site_web', '')}"
            )
        chunks.append({
            "chunk_id": f"{ENRICH_PREFIX}UNIV-PUB-000",
            "doc_type": "public_and_private_universities",
            "title": "Liste officielle complète des 11 Universités d'État (publiques) du Cameroun",
            "text": "\n".join(pub_lines),
            "metadata": {
                "source": u_meta.get("source", "MINESUP Cameroun"),
                "category": "universites_etat",
                "langues": ["français", "anglais"],
                "pages": [],
            },
        })

        # 6b. Une fiche détaillée par Université d'État
        for idx, u in enumerate(pub_univs, 1):
            u_text = (
                f"Université d'État (publique) : {u['nom']} ({u['sigle']})\n"
                f"Localisation : {u['ville']}, Région : {u['region']} | Création : {u['creation']} | Système : {u['systeme']}\n"
                f"Site officiel : {u.get('site_web', '')}\n"
                f"Facultés : {'; '.join(u.get('facultes', []))}\n"
                f"Grandes Écoles et Instituts rattachés : {'; '.join(u.get('grandes_ecoles_instituts', []))}\n"
                f"Accès et frais : {u.get('acces_et_frais', '')}"
            )
            chunks.append({
                "chunk_id": f"{ENRICH_PREFIX}UNIV-PUB-{idx:03d}",
                "doc_type": "public_and_private_universities",
                "title": f"Université d'État : {u['nom']} ({u['sigle']} — {u['ville']}, {u['region']})",
                "text": u_text,
                "metadata": {
                    "source": u_meta.get("source", "MINESUP Cameroun"),
                    "category": "universite_etat_detail",
                    "ville": u["ville"],
                    "region": u["region"],
                    "langues": ["anglais"] if u["systeme"] == "Anglophone" else ["français", "anglais"],
                    "pages": [],
                },
            })

        # 6c. Grandes Écoles Publiques hors universités / inter-États
        ge_lines = [
            "Grandes Écoles Publiques et Écoles Inter-États majeures au Cameroun (accès sur concours national ou international) :",
        ]
        for ge in ge_pub:
            ge_lines.append(
                f"- {ge['nom']} ({ge['ville']}) | Domaines : {ge['domaines']} | Accès : {ge['acces']}"
            )
        chunks.append({
            "chunk_id": f"{ENRICH_PREFIX}UNIV-GE-001",
            "doc_type": "public_and_private_universities",
            "title": "Grandes Écoles Publiques et Inter-États du Cameroun (ENAM, ENSTP, SUP'PTIC, IAI, ISSEA, INJS)",
            "text": "\n".join(ge_lines),
            "metadata": {
                "source": u_meta.get("source", "MINESUP Cameroun"),
                "category": "grandes_ecoles_publiques",
                "langues": ["français", "anglais"],
                "pages": [],
            },
        })

        # 6d. Panorama complet Universités Publiques + Universités Privées + 413 IPES autorisés MINESUP
        pano_lines = [
            "Panorama officiel de l'enseignement supérieur au Cameroun (Public, Universités Privées et IPES autorisés MINESUP) :",
            f"- Secteur public : {len(pub_univs)} Universités d'État (Yaoundé I, Yaoundé II, Douala, Dschang, Ngaoundéré, Buea, Bamenda, Maroua, Bertoua, Ebolowa, Garoua) — droits universitaires 50 000 FCFA/an en faculté, plus Grandes Écoles publiques sur concours (ENSPY, ENSPD, FMSB, ESSTIC, IRIC, ESSEC, ENSET, FASA, ENAM, ENSTP, SUP'PTIC).",
            f"- Secteur privé : Universités privées confessionnelles et laïques + {u_meta.get('nombre_ipes_repertoire_2022', 413)} IPES autorisés dans le Répertoire MINESUP (sous tutelle académique des universités d'État pour les diplômes nationaux BTS/HND/Licence Pro/Master Pro). Frais indicatifs : ~300 000 à 800 000 FCFA/an en BTS/HND/Licence Pro, jusqu'à 1 000 000–3 000 000 FCFA/an pour les écoles d'ingénieurs et pôles internationaux.",
            "Principales Universités Privées et Grands Pôles IPES reconnus au Cameroun :",
        ]
        for pv in priv_univs:
            pano_lines.append(
                f"- {pv['nom']} ({pv['ville']}) — {pv['categorie']} : {pv['points_cles']}"
            )
        chunks.append({
            "chunk_id": f"{ENRICH_PREFIX}UNIV-PANORAMA-001",
            "doc_type": "public_and_private_universities",
            "title": "Panorama complet des universités au Cameroun : 11 Universités d'État (publiques), Universités Privées et 413 IPES",
            "text": "\n".join(pano_lines),
            "metadata": {
                "source": u_meta.get("source", "MINESUP Cameroun"),
                "category": "panorama_public_prive",
                "langues": ["français", "anglais"],
                "pages": [],
            },
        })

    # 7. Guide complet d'orientation scolaire au Cameroun (Collège, Lycée, Séries, MINEFOP, Concours, Bourses, Équivalences)
    if school_guide_data:
        g_meta = school_guide_data.get("meta", {})
        g_source = g_meta.get("source", "OrientaCM — Guide complet orientation scolaire Cameroun")

        arch = school_guide_data.get("architecture_systeme_educatif", {})
        if arch:
            arch_text = (
                f"{arch.get('resume', '')}\n\n"
                "Sous-système Francophone :\n- " + "\n- ".join(arch.get("francophone", [])) + "\n\n"
                "Sous-système Anglophone :\n- " + "\n- ".join(arch.get("anglophone", [])) + "\n\n"
                f"Passerelles et bilinguisme : {arch.get('passerelles_et_bilinguisme', '')}"
            )
            chunks.append({
                "chunk_id": f"{ENRICH_PREFIX}GUIDE-SYS-001",
                "doc_type": "school_orientation_guide",
                "title": "Architecture complète du système éducatif camerounais (Francophone, Anglophone, MINEDUB, MINESEC, MINESUP, MINEFOP)",
                "text": arch_text,
                "metadata": {"source": g_source, "category": "systeme_educatif", "langues": ["français", "anglais"], "pages": []},
            })

        series_list = school_guide_data.get("guide_series_secondaire", [])
        if series_list:
            series_lines = ["Guide officiel du choix de série au Lycée / Secondaire au Cameroun (après la 3ème / BEPC / GCE O-Level) :"]
            for s in series_list:
                series_lines.append(
                    f"- {s['nom']} | Matières clés : {s['matieres_cles']} | Profil adapté : {s['profil_adapte']} | Débouchés : {s['debouches_post_bac']}"
                )
            chunks.append({
                "chunk_id": f"{ENRICH_PREFIX}GUIDE-SERIES-001",
                "doc_type": "school_orientation_guide",
                "title": "Choisir sa série au Lycée / Secondaire au Cameroun (A4, C, D, TI, E, F, CG/ACA/ACC/FIG, GCE A-Level)",
                "text": "\n".join(series_lines),
                "metadata": {"source": g_source, "category": "series_secondaire", "langues": ["français", "anglais"], "pages": []},
            })

        alt = school_guide_data.get("alternatives_sans_bac_et_reorientation", {})
        if alt:
            alt_text = (
                f"{alt.get('resume', '')}\n\n"
                "Voies concrètes sans le Bac ou après un échec (BEPC, Probatoire, Bac, réorientation) :\n- "
                + "\n- ".join(alt.get("voies_concretes", []))
            )
            chunks.append({
                "chunk_id": f"{ENRICH_PREFIX}GUIDE-MINEFOP-001",
                "doc_type": "school_orientation_guide",
                "title": "Orientation sans le Bac, réorientation et formations professionnelles MINEFOP (CAP, CQP, DQP, Capacité en Droit)",
                "text": alt_text,
                "metadata": {"source": g_source, "category": "sans_bac_minefop", "langues": ["français", "anglais"], "pages": []},
            })

        conc = school_guide_data.get("grands_concours_cameroun", {})
        if conc:
            conc_text = (
                f"{conc.get('resume', '')}\n\n"
                "Principaux concours officiels par niveau :\n- " + "\n- ".join(conc.get("par_niveau", [])) + "\n\n"
                f"Conseils de préparation : {conc.get('conseils_preparation', '')}"
            )
            chunks.append({
                "chunk_id": f"{ENRICH_PREFIX}GUIDE-CONCOURS-001",
                "doc_type": "school_orientation_guide",
                "title": "Grands concours nationaux au Cameroun (ENSPY, FMSB, ENAM, ENSTP, SUP'PTIC, ENS, ENIEG, IDE MINSANTE, IRIC, ESSTIC)",
                "text": conc_text,
                "metadata": {"source": g_source, "category": "concours", "langues": ["français", "anglais"], "pages": []},
            })

        bourses = school_guide_data.get("bourses_et_etudes_etranger", {})
        if bourses:
            b_text = (
                "Bourses d'études locales et de coopération bilatérale (Cameroun / MINESUP) :\n- "
                + "\n- ".join(bourses.get("bourses_locales_et_cooperation", []))
                + "\n\nÉtudes à l'étranger depuis le Cameroun (France Campus France, Canada, Allemagne DAAD, UK/USA) :\n- "
                + "\n- ".join(bourses.get("etudes_etranger_etapes", []))
            )
            chunks.append({
                "chunk_id": f"{ENRICH_PREFIX}GUIDE-BOURSES-001",
                "doc_type": "school_orientation_guide",
                "title": "Bourses d'études au Cameroun et études à l'étranger (MINESUP, Campus France, Canada, DAAD, Chine, Maroc)",
                "text": b_text,
                "metadata": {"source": g_source, "category": "bourses_etranger", "langues": ["français", "anglais"], "pages": []},
            })

        eq = school_guide_data.get("equivalences_et_demarches_officielles", {})
        if eq:
            eq_text = (
                f"Vérification d'agrément IPES / centre MINEFOP : {eq.get('verification_agrement_ipes', '')}\n\n"
                f"Équivalence de diplômes étrangers (MINESUP / CNEFDE) : {eq.get('equivalence_diplome_minesup', '')}\n\n"
                f"Authentification des diplômes (OBC, GCE Board, DAUQ) : {eq.get('authentification_diplomes', '')}"
            )
            chunks.append({
                "chunk_id": f"{ENRICH_PREFIX}GUIDE-EQUIV-001",
                "doc_type": "school_orientation_guide",
                "title": "Équivalences de diplômes, authentification (OBC, GCE Board, MINESUP) et vérification d'agrément",
                "text": eq_text,
                "metadata": {"source": g_source, "category": "equivalences_demarches", "langues": ["français", "anglais"], "pages": []},
            })

        meth = school_guide_data.get("methode_orientation_et_reussite", {})
        if meth:
            m_text = (
                "Méthode en 4 critères pour choisir sa série, son école ou son métier au Cameroun :\n- "
                + "\n- ".join(meth.get("methode_4_criteres", []))
                + f"\n\nStratégies de réussite aux examens (BEPC, Probatoire, Bac, GCE, Concours) : {meth.get('reussite_examens', '')}"
            )
            chunks.append({
                "chunk_id": f"{ENRICH_PREFIX}GUIDE-METHODE-001",
                "doc_type": "school_orientation_guide",
                "title": "Méthode d'orientation scolaire et stratégies de réussite aux examens (BEPC, Probatoire, Bac, GCE, Concours)",
                "text": m_text,
                "metadata": {"source": g_source, "category": "methode_reussite", "langues": ["français", "anglais"], "pages": []},
            })

    return chunks


def sync_chunks_jsonl(enriched_chunks: list[dict[str, Any]]) -> tuple[int, int]:
    base_chunks: list[dict[str, Any]] = []
    with Config.CHUNKS_PATH.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            obj = json.loads(line)
            if not str(obj.get("chunk_id", "")).startswith(ENRICH_PREFIX):
                base_chunks.append(obj)

    all_chunks = base_chunks + enriched_chunks
    with Config.CHUNKS_PATH.open("w", encoding="utf-8") as f:
        for ch in all_chunks:
            f.write(json.dumps(ch, ensure_ascii=False) + "\n")

    return len(base_chunks), len(all_chunks)


def main() -> int:
    market_data = json.loads(MARKET_PATH.read_text(encoding="utf-8"))
    tuition_data = json.loads(TUITION_PATH.read_text(encoding="utf-8"))
    universities_data = (
        json.loads(UNIVERSITIES_PATH.read_text(encoding="utf-8"))
        if UNIVERSITIES_PATH.exists()
        else None
    )
    school_guide_data = (
        json.loads(SCHOOL_GUIDE_PATH.read_text(encoding="utf-8"))
        if SCHOOL_GUIDE_PATH.exists()
        else None
    )

    ipes_updated = enrich_ipes_structured(tuition_data)
    enriched_chunks = build_enriched_chunks(market_data, tuition_data, universities_data, school_guide_data)
    base_n, total_n = sync_chunks_jsonl(enriched_chunks)

    print(
        f"[sync_enriched_rag] IPES enrichis : {ipes_updated} | "
        f"Chunks de base : {base_n} | Chunks ajoutés : {len(enriched_chunks)} | Total : {total_n}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

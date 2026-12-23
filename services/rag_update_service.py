"""Service d'enrichissement Web, mise à jour de la base RAG et indexation en arrière-plan (Admin)."""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import threading
import uuid
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from config import Config
from services.retriever_service import normalize_region, normalize_text
from services.web_search_service import CameroonWebSearchService

logger = logging.getLogger(__name__)

UNIVERSITIES_PATH = Config.RAG_DATA_DIR / "universites_publiques_et_privees_cm.json"
JOBS_LOG_PATH = Config.RAG_DATA_DIR / "admin_rag_jobs.json"
VALID_CATEGORIES = ("public", "private", "ipes")

REGION_CODES: dict[str, str] = {
    "adamaoua": "ADM",
    "centre": "CEN",
    "est": "EST",
    "extreme nord": "EXN",
    "littoral": "LIT",
    "nord": "NRD",
    "nord ouest": "NWO",
    "ouest": "OUE",
    "sud": "SUD",
    "sud ouest": "SWO",
}

DIPLOMA_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"\bbts\b", "BTS"),
    (r"\bhnd\b", "HND"),
    (r"\bdut\b", "DUT"),
    (r"\blicence\s+pro(?:fessionnelle)?\b", "Licence Professionnelle"),
    (r"\blicence\b|\bbachelor\b|\bbsc\b|\bbeng\b", "Licence / Bachelor"),
    (r"\bmaster\s+pro(?:fessionnel)?\b", "Master Professionnel"),
    (r"\bmaster\b|\bmba\b|\bmsc\b", "Master"),
    (r"\bing[eé]nieur\b|\bengineering\b", "Ingénieur"),
    (r"\bdoctorat\b|\bphd\b", "Doctorat / PhD"),
    (r"\bcpge\b|\bclasses?\s+pr[eé]paratoires?\b", "CPGE"),
)


def _now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def _sanitize_http_url(url: str) -> str:
    clean = (url or "").strip()
    if not clean:
        return ""
    parsed = urlparse(clean)
    if parsed.scheme in ("http", "https") and parsed.netloc:
        return clean
    return ""


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _atomic_write_json(path: Path, data: Any) -> None:
    _atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=2))


def _slugify_id(value: str) -> str:
    clean = normalize_text(value)
    clean = re.sub(r"[^a-z0-9]+", "-", clean).strip("-")
    return (clean or "etab")[:60].upper()


def _split_csv_list(val: Any) -> list[str]:
    if isinstance(val, list):
        raw = [str(x).strip() for x in val if str(x).strip()]
    elif isinstance(val, str):
        raw = [x.strip() for x in re.split(r"[,;\n|]+", val) if x.strip()]
    else:
        raw = []
    seen: set[str] = set()
    out: list[str] = []
    for item in raw:
        key = normalize_text(item)
        if key and key not in seen:
            seen.add(key)
            out.append(item)
    return out


def _merge_unique(existing: list[str] | None, additions: list[str] | None) -> list[str]:
    return _split_csv_list([*(existing or []), *(additions or [])])


def _flatten_chroma_meta(chunk: dict[str, Any]) -> dict[str, Any]:
    meta = chunk.get("metadata", {})
    out: dict[str, Any] = {
        "doc_type": str(chunk.get("doc_type", "")),
        "title": str(chunk.get("title", ""))[:300],
    }
    region = meta.get("region")
    if region:
        out["region_norm"] = normalize_region(str(region))
    for k, v in meta.items():
        if isinstance(v, list):
            out[k] = ", ".join(str(x) for x in v)
        elif isinstance(v, (str, int, float, bool)):
            out[k] = v
    return out


def _rebuild_ipes_indexes(ipes_list: list[dict[str, Any]]) -> None:
    """Reconstruit tous les index JSON de rag_data/indexes/ à partir d'ipes_structured.json."""
    by_region_city: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
    by_diploma: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_domain: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_specialty: dict[str, list[dict[str, Any]]] = defaultdict(list)

    region_counts: Counter[str] = Counter()
    city_counts: Counter[str] = Counter()
    diploma_counts: Counter[str] = Counter()
    domain_counts: Counter[str] = Counter()
    lang_counts: Counter[str] = Counter()
    total_formations = 0
    total_filieres = 0
    total_specialites = 0

    for ip in ipes_list:
        reg = str(ip.get("region") or "Centre").strip()
        ville = str(ip.get("ville") or reg).strip()
        summary = {
            "id": ip["id"],
            "denomination": ip.get("denomination", ""),
            "sigle": ip.get("sigle", ""),
            "region": reg,
            "ville": ville,
            "diplomes": ip.get("diplomes_offerts", []),
            "langues": ip.get("langues", []),
        }
        by_region_city[reg][ville].append(summary)
        region_counts[reg] += 1
        city_counts[ville] += 1

        for d in ip.get("diplomes_offerts", []):
            by_diploma[d].append(summary)
            diploma_counts[d] += 1
        for dom in ip.get("domaines", []):
            by_domain[dom].append(summary)
            domain_counts[dom] += 1
        for lang in ip.get("langues", []):
            lang_counts[lang] += 1
        langs_norm = {normalize_text(x) for x in ip.get("langues", []) if x}
        if "francais" in langs_norm and "anglais" in langs_norm:
            lang_counts["français/anglais"] += 1

        for form in ip.get("formations", []):
            total_formations += 1
            for fl in form.get("filieres", []):
                total_filieres += 1
                for sp in fl.get("specialites", []):
                    total_specialites += 1
                    sp_name = str(sp.get("nom") or "").strip()
                    if sp_name:
                        by_specialty[sp_name].append(
                            {
                                "ipes_id": ip["id"],
                                "denomination": ip.get("denomination", ""),
                                "region": reg,
                                "ville": ville,
                                "diplomes": form.get("diplomes", []),
                                "filiere": fl.get("filiere", ""),
                            }
                        )

    prev_stats: dict[str, Any] = {}
    stats_path = Config.INDEXES_DIR / "summary_stats.json"
    if stats_path.exists():
        with contextlib.suppress(Exception):
            prev_stats = json.loads(stats_path.read_text(encoding="utf-8"))

    Config.INDEXES_DIR.mkdir(parents=True, exist_ok=True)
    _atomic_write_json(
        Config.INDEXES_DIR / "by_region_and_city.json",
        {r: dict(sorted(cities.items())) for r, cities in sorted(by_region_city.items())},
    )
    _atomic_write_json(Config.INDEXES_DIR / "by_diploma.json", dict(sorted(by_diploma.items())))
    _atomic_write_json(Config.INDEXES_DIR / "by_domain.json", dict(sorted(by_domain.items())))
    _atomic_write_json(Config.INDEXES_DIR / "by_specialty.json", dict(sorted(by_specialty.items())))
    _atomic_write_json(
        stats_path,
        {
            "source_document": prev_stats.get(
                "source_document",
                "Répertoire des Institutions Privées d'Enseignement Supérieur (IPES) — MINESUP Cameroun",
            ),
            "total_ipes": len(ipes_list),
            "total_formation_blocks": total_formations,
            "total_formations": total_formations,
            "total_filieres": total_filieres,
            "total_specialites_occurrences": total_specialites,
            "unique_specialites_indexed": len(by_specialty),
            "total_legal_documents": prev_stats.get("total_legal_documents", 11),
            "total_rag_chunks": prev_stats.get("total_rag_chunks", 1711),
            "chunks_by_type": prev_stats.get("chunks_by_type", {}),
            "ipes_by_region": dict(region_counts.most_common()),
            "ipes_by_city_top20": dict(city_counts.most_common(20)),
            "ipes_by_city": dict(city_counts.most_common()),
            "ipes_by_diploma": dict(diploma_counts.most_common()),
            "ipes_by_domain": dict(domain_counts.most_common()),
            "ipes_by_language": {
                "français/anglais": lang_counts.get("français/anglais", 0),
                "français": lang_counts.get("français", 0),
                "anglais": lang_counts.get("anglais", 0),
            },
        },
    )


def _upsert_chunks_jsonl(new_chunks: list[dict[str, Any]]) -> int:
    """Met à jour ou insère des chunks dans rag_chunks.jsonl de manière atomique et idempotente."""
    existing: list[dict[str, Any]] = []
    if Config.CHUNKS_PATH.exists():
        with Config.CHUNKS_PATH.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    existing.append(json.loads(line))

    by_id = {c["chunk_id"]: idx for idx, c in enumerate(existing) if "chunk_id" in c}
    for ch in new_chunks:
        cid = ch["chunk_id"]
        if cid in by_id:
            existing[by_id[cid]] = ch
        else:
            by_id[cid] = len(existing)
            existing.append(ch)

    lines = "\n".join(json.dumps(c, ensure_ascii=False) for c in existing) + "\n"
    _atomic_write_text(Config.CHUNKS_PATH, lines)
    return len(existing)


class RagUpdateService:
    """Orchestre l'enrichissement Web, la mise à jour des fichiers RAG et la réindexation en arrière-plan."""

    def __init__(self) -> None:
        self._state_lock = threading.RLock()
        self._write_lock = threading.Lock()
        self._jobs: list[dict[str, Any]] = self._load_jobs_history()

    def _load_jobs_history(self) -> list[dict[str, Any]]:
        if not JOBS_LOG_PATH.exists():
            return []
        try:
            raw = json.loads(JOBS_LOG_PATH.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                # Marque d'éventuelles tâches interrompues avant redémarrage
                for j in raw:
                    if j.get("status") in ("queued", "running"):
                        j["status"] = "failed"
                        j["error"] = "Interrompu par un redémarrage du serveur."
                        j["finished_at"] = j.get("finished_at") or _now_iso()
                return raw[:50]
        except Exception:
            return []
        return []

    def _save_jobs_history(self) -> None:
        with self._state_lock:
            trimmed = self._jobs[:50]
            self._jobs = trimmed
            with contextlib.suppress(Exception):
                _atomic_write_json(JOBS_LOG_PATH, trimmed)

    def _update_job(
        self,
        job_id: str,
        *,
        status: str | None = None,
        progress: int | None = None,
        step_label: str | None = None,
        log_msg: str | None = None,
        web_sources: list[dict[str, Any]] | None = None,
        result_summary: dict[str, Any] | None = None,
        error: str | None = None,
        started_at: str | None = None,
        finished_at: str | None = None,
    ) -> dict[str, Any] | None:
        with self._state_lock:
            target = next((j for j in self._jobs if j["id"] == job_id), None)
            if not target:
                return None
            if status is not None:
                target["status"] = status
            if progress is not None:
                target["progress"] = max(0, min(100, int(progress)))
            if step_label is not None:
                target["step_label"] = step_label
            if log_msg:
                target.setdefault("steps_log", []).append(
                    {"at": _now_iso(), "message": log_msg}
                )
            if web_sources is not None:
                target["web_sources"] = web_sources
            if result_summary is not None:
                target["result_summary"] = result_summary
            if error is not None:
                target["error"] = error
            if started_at is not None:
                target["started_at"] = started_at
            if finished_at is not None:
                target["finished_at"] = finished_at
            self._save_jobs_history()
            return dict(target)

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self._state_lock:
            j = next((x for x in self._jobs if x["id"] == job_id), None)
            return dict(j) if j else None

    def has_active_reindex(self) -> bool:
        with self._state_lock:
            return any(
                j.get("type") == "reindex" and j.get("status") in ("queued", "running")
                for j in self._jobs
            )

    def get_status_payload(self, *, page: int = 1, per_page: int = 8) -> dict[str, Any]:
        from scoguide.models import Concours
        from scoguide.runtime import runtime

        tools = runtime.rag_tools
        retriever = tools.retriever
        univ_data = {}
        if UNIVERSITIES_PATH.exists():
            with contextlib.suppress(Exception):
                univ_data = json.loads(UNIVERSITIES_PATH.read_text(encoding="utf-8"))

        with self._state_lock:
            all_jobs = [dict(j) for j in self._jobs]

        active_job = next((j for j in all_jobs if j.get("status") in ("queued", "running")), None)
        total_jobs = len(all_jobs)
        safe_per_page = max(1, min(30, int(per_page or 8)))
        total_pages = max(1, (total_jobs + safe_per_page - 1) // safe_per_page)
        safe_page = max(1, min(int(page or 1), total_pages))
        start = (safe_page - 1) * safe_per_page
        paged_jobs = all_jobs[start : start + safe_per_page]

        llm_provider = getattr(getattr(runtime, "rag_agent", None), "provider", "offline") or "offline"
        concours_count = 0
        with contextlib.suppress(Exception):
            concours_count = Concours.objects.count()

        return {
            "stats": {
                "total_chunks": len(retriever.chunks),
                "vector_count": int(retriever.vector_count),
                "embedding_backend": retriever.embedding_backend,
                "chromadb_enabled": bool(retriever.use_chromadb),
                "llm_provider": llm_provider,
                "web_search_enabled": bool(Config.ENABLE_WEB_SEARCH),
                "public_universities_count": len(univ_data.get("universites_etat", [])),
                "private_universities_count": len(univ_data.get("universites_privees_et_grands_ipes", [])),
                "ipes_count": len(tools.ipes_list),
                "concours_count": concours_count,
            },
            "active_job": active_job,
            "jobs": paged_jobs,
            "total_jobs": total_jobs,
            "page": safe_page,
            "per_page": safe_per_page,
            "total_pages": total_pages,
        }

    # ------------------------------------------------------------------
    # Enrichissement Web + Affinage Agent (LLM si actif, sinon extracteur)
    # ------------------------------------------------------------------
    def _web_enrich_establishment(
        self,
        payload: dict[str, Any],
        *,
        embed_fn=None,
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        """Interroge le web Cameroun et affine les données de l'établissement."""
        nom = str(payload.get("nom") or "").strip()
        sigle = str(payload.get("sigle") or "").strip()
        ville = str(payload.get("ville") or "").strip()
        category = str(payload.get("category") or "ipes").strip()

        web_service = CameroonWebSearchService(embed_fn=embed_fn, max_results=6)
        cat_hint = (
            "université d'État facultés grandes écoles"
            if category == "public"
            else ("université privée filières frais" if category == "private" else "IPES MINESUP filières BTS HND Licence frais")
        )
        q1 = f"{nom} {sigle} {ville} Cameroun {cat_hint}".strip()
        q2 = f"{nom} {ville} Cameroun site officiel admission frais scolarité contact".strip()

        hits: list[dict[str, Any]] = []
        seen_urls: set[str] = set()
        for q in (q1, q2):
            res = web_service.search_and_condense(q, top_k=4)
            for item in res.get("results", []):
                url = item.get("url") or ""
                if url and url not in seen_urls:
                    seen_urls.add(url)
                    hits.append(item)

        web_sources = [
            {
                "title": h.get("title", ""),
                "url": h.get("url", ""),
                "domain": h.get("domain", ""),
                "snippet": h.get("snippet", ""),
            }
            for h in hits[:6]
        ]

        if not web_sources:
            return {}, []

        # 1. Extraction déterministe fiable (fonctionne aussi sans clé LLM)
        combined_text = "\n".join(
            f"{s['title']} — {s['snippet']} ({s['url']})" for s in web_sources
        )
        extracted: dict[str, Any] = {
            "web_summary": " ".join(s["snippet"] for s in web_sources[:3] if s.get("snippet"))[:900],
            "site_web": "",
            "telephones": [],
            "diplomes": [],
            "frais_indicatifs": "",
            "filieres_web": [],
        }

        # Site officiel probable (priorité aux domaines non-annuaire)
        for s in web_sources:
            dom = str(s.get("domain") or "").lower()
            if dom and not any(
                agg in dom for agg in ("facebook.com", "linkedin.com", "youtube.com", "wikipedia.org")
            ):
                extracted["site_web"] = s["url"]
                break

        # Numéros camerounais (6XX XXX XXX / 2XX XXX XXX)
        phones = re.findall(r"(?:\+?237[\s.-]?)?(?:6|2)\d{2}[\s.-]?\d{2}[\s.-]?\d{2}[\s.-]?\d{2}", combined_text)
        extracted["telephones"] = _merge_unique([], [re.sub(r"\s+", " ", p).strip() for p in phones[:3]])

        # Diplômes mentionnés
        found_dips: list[str] = []
        for pat, label in DIPLOMA_PATTERNS:
            if re.search(pat, combined_text, flags=re.IGNORECASE):
                found_dips.append(label)
        extracted["diplomes"] = _merge_unique([], found_dips)

        # Frais indicatifs (FCFA)
        m_fee = re.search(
            r"(\d[\d\s.,]{2,12}\s*(?:à|-|–)\s*\d[\d\s.,]{2,12}\s*(?:FCFA|F\s*CFA|XAF)|\d[\d\s.,]{3,12}\s*(?:FCFA|F\s*CFA|XAF))",
            combined_text,
            flags=re.IGNORECASE,
        )
        if m_fee:
            extracted["frais_indicatifs"] = re.sub(r"\s+", " ", m_fee.group(1)).strip()

        # 2. Affinage optionnel par l'agent LLM (Gemini ou OpenAI) si configuré
        llm_refined = self._llm_refine_establishment(payload, web_sources)
        if llm_refined:
            for k, v in llm_refined.items():
                if v:
                    extracted[k] = v

        return extracted, web_sources

    @staticmethod
    def _llm_refine_establishment(
        payload: dict[str, Any],
        web_sources: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Utilise le LLM configuré (si disponible) pour structurer proprement les informations web."""
        sources_txt = "\n".join(
            f"- [{s['domain']}] {s['title']} : {s['snippet']} (URL: {s['url']})"
            for s in web_sources[:5]
        )
        prompt = (
            "Tu es un assistant de curation de la base de connaissances officielle MINESUP (Cameroun).\n"
            "À partir des informations fournies par l'administrateur et des extraits web ci-dessous, "
            "retourne STRICTEMENT un objet JSON valide (sans markdown) avec les clés :\n"
            '{"ville": "", "region": "", "site_web": "", "frais_indicatifs": "", '
            '"diplomes": [], "domaines": [], "filieres": [], "telephones": [], "web_summary": ""}\n'
            "Règles : ne fabrique aucune donnée absente ; complète uniquement ce qui est corroboré par les extraits ; "
            "web_summary doit faire 2 à 4 phrases factuelles en français.\n\n"
            f"Données admin : {json.dumps(payload, ensure_ascii=False)}\n\n"
            f"Extraits web :\n{sources_txt}"
        )

        raw_txt = ""
        if Config.GEMINI_API_KEY and Config.GEMINI_API_KEY != "your_gemini_api_key_here":
            with contextlib.suppress(Exception):
                from google import genai
                from google.genai import types

                client = genai.Client(api_key=Config.GEMINI_API_KEY)
                resp = client.models.generate_content(
                    model=Config.GEMINI_MODEL,
                    contents=prompt,
                    config=types.GenerateContentConfig(temperature=0.0, max_output_tokens=900),
                )
                raw_txt = (getattr(resp, "text", "") or "").strip()
        elif Config.OPENAI_API_KEY and Config.OPENAI_API_KEY != "your_openai_api_key_here":
            with contextlib.suppress(Exception):
                from openai import OpenAI

                client = OpenAI(api_key=Config.OPENAI_API_KEY, base_url=Config.OPENAI_BASE_URL)
                resp = client.chat.completions.create(
                    model=Config.OPENAI_MODEL,
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0.0,
                    max_tokens=900,
                )
                raw_txt = (resp.choices[0].message.content or "").strip()

        if not raw_txt:
            return {}
        m = re.search(r"\{[\s\S]*\}", raw_txt)
        if not m:
            return {}
        try:
            parsed = json.loads(m.group(0))
            return parsed if isinstance(parsed, dict) else {}
        except Exception:
            return {}

    # ------------------------------------------------------------------
    # Persistance par catégorie (Public / Privé / IPES) + Chunks RAG
    # ------------------------------------------------------------------
    def _persist_public_university(
        self,
        payload: dict[str, Any],
        web_data: dict[str, Any],
        web_sources: list[dict[str, Any]],
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        data = json.loads(UNIVERSITIES_PATH.read_text(encoding="utf-8"))
        univs: list[dict[str, Any]] = data.setdefault("universites_etat", [])

        nom = str(payload.get("nom") or "").strip()
        sigle = str(payload.get("sigle") or "").strip()
        nom_n = normalize_text(nom)
        sigle_n = normalize_text(sigle)

        existing = None
        for u in univs:
            if normalize_text(u.get("nom", "")) == nom_n or (
                sigle_n and normalize_text(u.get("sigle", "")) == sigle_n
            ):
                existing = u
                break

        facs_in = _split_csv_list(payload.get("filieres"))
        web_filieres = _split_csv_list(web_data.get("filieres"))
        domaines_in = _split_csv_list(payload.get("domaines"))
        ecoles_in = _split_csv_list(payload.get("grandes_ecoles"))
        ville = str(payload.get("ville") or web_data.get("ville") or (existing or {}).get("ville") or "Yaoundé").strip()
        region = str(payload.get("region") or web_data.get("region") or (existing or {}).get("region") or "Centre").strip()
        systeme = str(payload.get("systeme") or (existing or {}).get("systeme") or "Francophone / Bilingue").strip()
        site_web = _sanitize_http_url(
            str(payload.get("site_web") or web_data.get("site_web") or (existing or {}).get("site_web") or "")
        )
        frais = str(payload.get("frais_indicatifs") or web_data.get("frais_indicatifs") or "").strip()
        notes = str(payload.get("notes") or "").strip()
        web_summary = str(web_data.get("web_summary") or "").strip()

        acces_parts = [
            p
            for p in [
                (existing or {}).get("acces_et_frais", ""),
                f"Frais : {frais}" if frais else "",
                notes,
                f"Actualisation web : {web_summary}" if web_summary else "",
            ]
            if p
        ]
        acces_et_frais = " | ".join(dict.fromkeys(acces_parts))[:1800] or "Droits universitaires officiels : 50 000 FCFA/an."

        action = "updated" if existing else "created"
        if existing is None:
            new_id = f"UNIV-PUB-{len(univs) + 1:02d}"
            existing = {
                "id": new_id,
                "nom": nom,
                "sigle": sigle or _slugify_id(nom)[:6],
                "ville": ville,
                "region": region,
                "creation": str(payload.get("creation") or "Mise à jour Admin"),
                "systeme": systeme,
                "site_web": site_web,
                "facultes": _merge_unique(facs_in, [*domaines_in, *web_filieres]),
                "grandes_ecoles_instituts": ecoles_in,
                "acces_et_frais": acces_et_frais,
            }
            univs.append(existing)
        else:
            existing["nom"] = nom or existing["nom"]
            if sigle:
                existing["sigle"] = sigle
            existing["ville"] = ville
            existing["region"] = region
            existing["systeme"] = systeme
            if site_web:
                existing["site_web"] = site_web
            existing["facultes"] = _merge_unique(existing.get("facultes"), [*facs_in, *domaines_in, *web_filieres])
            if ecoles_in:
                existing["grandes_ecoles_instituts"] = _merge_unique(existing.get("grandes_ecoles_instituts"), ecoles_in)
            existing["acces_et_frais"] = acces_et_frais

        existing["derniere_mise_a_jour"] = _now_iso()
        if web_sources:
            existing["sources_web"] = [s["url"] for s in web_sources[:4]]
        data.setdefault("meta", {})["nombre_universites_etat"] = len(univs)
        data["meta"]["derniere_mise_a_jour"] = _now_iso()[:10]
        _atomic_write_json(UNIVERSITIES_PATH, data)

        chunk_text = (
            f"UNIVERSITÉ D'ÉTAT (PUBLIQUE) : {existing['nom']} ({existing.get('sigle', '')})\n"
            f"Ville : {existing['ville']} | Région : {existing['region']} | Système : {existing['systeme']}\n"
            f"Site officiel : {existing.get('site_web') or 'Non renseigné'}\n"
            f"Facultés : {', '.join(existing.get('facultes', [])) or 'Générales'}\n"
            f"Grandes Écoles & Instituts : {', '.join(existing.get('grandes_ecoles_instituts', [])) or 'Selon arrêtés MINESUP'}\n"
            f"Accès, frais & mise à jour : {existing['acces_et_frais']}\n"
            f"Sources web vérifiées : {', '.join(s['url'] for s in web_sources[:3]) or 'Saisie Administrateur'}"
        )
        chunk = {
            "chunk_id": f"ADMIN-PUB-{_slugify_id(existing['sigle'] or existing['nom'])}",
            "doc_type": "public_university",
            "title": f"Université d'État : {existing['nom']} ({existing['ville']}, {existing['region']})",
            "text": chunk_text,
            "metadata": {
                "doc_type": "public_university",
                "university_id": existing["id"],
                "denomination": existing["nom"],
                "sigle": existing.get("sigle", ""),
                "region": existing["region"],
                "ville": existing["ville"],
                "langues": ["anglais"] if "anglophone" in normalize_text(systeme) else ["français", "anglais"],
                "source": "Mise à jour Admin RAG",
            },
        }
        return {"action": action, "id": existing["id"], "nom": existing["nom"]}, [chunk]

    def _persist_private_university(
        self,
        payload: dict[str, Any],
        web_data: dict[str, Any],
        web_sources: list[dict[str, Any]],
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        data = json.loads(UNIVERSITIES_PATH.read_text(encoding="utf-8"))
        privs: list[dict[str, Any]] = data.setdefault("universites_privees_et_grands_ipes", [])

        nom = str(payload.get("nom") or "").strip()
        nom_n = normalize_text(nom)
        existing = next((p for p in privs if normalize_text(p.get("nom", "")) == nom_n), None)

        ville = str(payload.get("ville") or web_data.get("ville") or (existing or {}).get("ville") or "Yaoundé").strip()
        region = str(payload.get("region") or web_data.get("region") or (existing or {}).get("region") or "").strip()
        categorie = str(
            payload.get("categorie") or (existing or {}).get("categorie") or "Université privée agréée MINESUP"
        ).strip()
        site_web = _sanitize_http_url(
            str(payload.get("site_web") or web_data.get("site_web") or (existing or {}).get("site_web") or "")
        )
        frais = str(payload.get("frais_indicatifs") or web_data.get("frais_indicatifs") or (existing or {}).get("frais_indicatifs") or "").strip()
        notes = str(payload.get("notes") or "").strip()
        web_summary = str(web_data.get("web_summary") or "").strip()

        points_list = _merge_unique(
            _split_csv_list((existing or {}).get("points_cles")),
            [
                *_split_csv_list(payload.get("domaines")),
                *_split_csv_list(payload.get("filieres")),
                *_split_csv_list(payload.get("diplomes")),
                *_split_csv_list(web_data.get("domaines")),
                *_split_csv_list(web_data.get("filieres")),
                *_split_csv_list(web_data.get("diplomes")),
            ],
        )
        points_cles = ", ".join(points_list) if points_list else "Formations supérieures pluridisciplinaires"

        action = "updated" if existing else "created"
        if existing is None:
            existing = {
                "nom": nom,
                "ville": f"{ville} ({region})" if region and region.lower() not in ville.lower() else ville,
                "categorie": categorie,
                "points_cles": points_cles,
            }
            privs.append(existing)
        else:
            existing["nom"] = nom or existing["nom"]
            existing["ville"] = f"{ville} ({region})" if region and region.lower() not in ville.lower() else ville
            existing["categorie"] = categorie
            existing["points_cles"] = points_cles

        if site_web:
            existing["site_web"] = site_web
        if frais:
            existing["frais_indicatifs"] = frais
        if notes:
            existing["notes_admin"] = notes
        if web_summary:
            existing["synthese_web"] = web_summary
        if web_sources:
            existing["sources_web"] = [s["url"] for s in web_sources[:4]]
        existing["derniere_mise_a_jour"] = _now_iso()
        data.setdefault("meta", {})["derniere_mise_a_jour"] = _now_iso()[:10]
        _atomic_write_json(UNIVERSITIES_PATH, data)

        chunk_text = (
            f"UNIVERSITÉ PRIVÉE / GRAND INSTITUT : {existing['nom']}\n"
            f"Ville : {existing['ville']} | Catégorie : {existing['categorie']}\n"
            f"Filières & points clés : {existing['points_cles']}\n"
            f"Frais indicatifs : {frais or 'Selon filière et cycle'}\n"
            f"Site officiel : {site_web or 'Non renseigné'}\n"
            f"Notes & actualisation : {' | '.join(x for x in (notes, web_summary) if x) or 'Référentiel MINESUP'}\n"
            f"Sources web : {', '.join(s['url'] for s in web_sources[:3]) or 'Saisie Administrateur'}"
        )
        chunk = {
            "chunk_id": f"ADMIN-PRIV-{_slugify_id(existing['nom'])}",
            "doc_type": "private_university",
            "title": f"Université privée : {existing['nom']} ({existing['ville']})",
            "text": chunk_text,
            "metadata": {
                "doc_type": "private_university",
                "denomination": existing["nom"],
                "region": region or "Cameroun",
                "ville": ville,
                "langues": ["français", "anglais"],
                "source": "Mise à jour Admin RAG",
            },
        }
        return {"action": action, "id": chunk["chunk_id"], "nom": existing["nom"]}, [chunk]

    def _persist_ipes(
        self,
        payload: dict[str, Any],
        web_data: dict[str, Any],
        web_sources: list[dict[str, Any]],
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        ipes_list: list[dict[str, Any]] = json.loads(Config.IPES_PATH.read_text(encoding="utf-8"))

        nom = str(payload.get("nom") or "").strip()
        sigle = str(payload.get("sigle") or "").strip()
        nom_n = normalize_text(nom)
        sigle_n = normalize_text(sigle)

        existing = None
        for ip in ipes_list:
            if (
                normalize_text(ip.get("denomination", "")) == nom_n
                or (sigle_n and normalize_text(ip.get("sigle", "")) == sigle_n)
                or normalize_text(ip.get("id", "")) == nom_n
            ):
                existing = ip
                break

        region = str(payload.get("region") or web_data.get("region") or (existing or {}).get("region") or "Centre").strip()
        ville = str(payload.get("ville") or web_data.get("ville") or (existing or {}).get("ville") or "Yaoundé").strip()
        diplomes = _merge_unique(
            (existing or {}).get("diplomes_offerts"),
            [*_split_csv_list(payload.get("diplomes")), *_split_csv_list(web_data.get("diplomes"))],
        ) or ["BTS", "Licence Professionnelle"]
        domaines = _merge_unique(
            (existing or {}).get("domaines"),
            [*_split_csv_list(payload.get("domaines")), *_split_csv_list(web_data.get("domaines"))],
        ) or ["Formations Professionnelles & Technologiques"]
        filieres = _merge_unique(
            _split_csv_list(payload.get("filieres")),
            _split_csv_list(web_data.get("filieres")),
        )
        lang_raw = str(payload.get("systeme") or "").strip().lower()
        if "bilingue" in lang_raw:
            langues = ["français", "anglais"]
        elif "anglais" in lang_raw or "anglophone" in lang_raw:
            langues = ["anglais"]
        elif "français" in lang_raw or "francophone" in lang_raw:
            langues = ["français"]
        else:
            langues = (existing or {}).get("langues") or ["français"]

        phones = _merge_unique(
            (existing or {}).get("contacts", {}).get("telephones"),
            [*_split_csv_list(payload.get("telephones")), *_split_csv_list(web_data.get("telephones"))],
        )
        sites = _merge_unique(
            (existing or {}).get("contacts", {}).get("sites_web"),
            [
                s
                for s in (
                    _sanitize_http_url(x)
                    for x in [*_split_csv_list(payload.get("site_web")), *_split_csv_list(web_data.get("site_web"))]
                )
                if s
            ],
        )
        frais = str(
            payload.get("frais_indicatifs")
            or web_data.get("frais_indicatifs")
            or (existing or {}).get("frais_scolarite_indicatifs")
            or ""
        ).strip()
        notes = str(payload.get("notes") or "").strip()
        web_summary = str(web_data.get("web_summary") or "").strip()

        action = "updated" if existing else "created"
        if existing is None:
            reg_code = REGION_CODES.get(normalize_region(region), "CMR")
            same_reg = [ip for ip in ipes_list if str(ip.get("id", "")).startswith(f"IPES-{reg_code}-")]
            next_num = len(same_reg) + 1
            while any(ip.get("id") == f"IPES-{reg_code}-{next_num:03d}" for ip in ipes_list):
                next_num += 1
            new_id = f"IPES-{reg_code}-{next_num:03d}"
            existing = {
                "id": new_id,
                "numero_regional": next_num,
                "region": region,
                "ville": ville,
                "denomination": nom,
                "sigle": sigle or "N/A",
                "quartier_adresse": ville,
                "promoteur": "Déclaré via Administration ScoGuide",
                "contacts": {
                    "telephones": phones,
                    "emails": [],
                    "sites_web": sites,
                    "boite_postale": "",
                },
                "autorisations": {
                    "accord_creation": "Référencé / Mis à jour via Admin ScoGuide",
                    "autorisation_ouverture": "Référencé / Mis à jour via Admin ScoGuide",
                },
                "diplomes_offerts": diplomes,
                "domaines": domaines,
                "langues": langues,
                "tutelles_academiques": ["MINESUP"],
                "formations": [
                    {
                        "faculte_ou_ecole": "Formations répertoriées",
                        "diplomes": diplomes,
                        "tutelle": "MINESUP",
                        "filieres": [
                            {
                                "filiere": fl,
                                "specialites": [{"nom": fl, "options": []}],
                            }
                            for fl in (filieres or domaines[:3])
                        ],
                    }
                ],
                "pages_source": [],
            }
            ipes_list.append(existing)
        else:
            existing["region"] = region
            existing["ville"] = ville
            if sigle:
                existing["sigle"] = sigle
            existing["diplomes_offerts"] = diplomes
            existing["domaines"] = domaines
            existing["langues"] = _merge_unique(existing.get("langues"), langues)
            contacts = existing.setdefault("contacts", {})
            contacts["telephones"] = phones
            contacts["sites_web"] = sites
            if filieres:
                existing.setdefault("formations", []).append(
                    {
                        "faculte_ou_ecole": "Mise à jour Admin & Web",
                        "diplomes": diplomes,
                        "tutelle": "MINESUP",
                        "filieres": [
                            {"filiere": fl, "specialites": [{"nom": fl, "options": []}]}
                            for fl in filieres
                        ],
                    }
                )

        if frais:
            existing["frais_scolarite_indicatifs"] = frais
        if notes or web_summary:
            existing["notes_actualisation"] = " | ".join(x for x in (notes, web_summary) if x)[:1400]
        if web_sources:
            existing["sources_web"] = [s["url"] for s in web_sources[:4]]
        existing["mise_a_jour_enrichie"] = _now_iso()[:10]

        _atomic_write_json(Config.IPES_PATH, ipes_list)
        _rebuild_ipes_indexes(ipes_list)

        chunk_text = (
            f"FICHE IPES ACTUALISÉE : {existing['denomination']} ({existing.get('sigle', '')})\n"
            f"Identifiant : {existing['id']} | Région : {existing['region']} | Ville : {existing['ville']}\n"
            f"Contacts : Tél {', '.join(phones) or 'Non renseigné'} | Site(s) : {', '.join(sites) or 'Non renseigné'}\n"
            f"Langues : {', '.join(existing['langues'])} | Diplômes : {', '.join(existing['diplomes_offerts'])}\n"
            f"Domaines : {', '.join(existing['domaines'])}\n"
            f"Filières clés : {', '.join(filieres) or ', '.join(existing['domaines'])}\n"
            f"Frais indicatifs : {frais or 'Non renseignés'}\n"
            f"Synthèse & actualisation : {' | '.join(x for x in (notes, web_summary) if x) or 'IPES agréé MINESUP'}\n"
            f"Sources web : {', '.join(s['url'] for s in web_sources[:3]) or 'Saisie Administrateur'}"
        )
        chunk = {
            "chunk_id": f"{existing['id']}-ADMIN-UPDATE",
            "doc_type": "ipes_profile",
            "title": f"{existing['denomination']} ({existing['ville']}, {existing['region']}) — Mise à jour",
            "text": chunk_text,
            "metadata": {
                "doc_type": "ipes_profile",
                "ipes_id": existing["id"],
                "denomination": existing["denomination"],
                "sigle": existing.get("sigle", ""),
                "region": existing["region"],
                "ville": existing["ville"],
                "diplomes": existing["diplomes_offerts"],
                "domaines": existing["domaines"],
                "langues": existing["langues"],
                "source": "Mise à jour Admin RAG",
            },
        }
        return {"action": action, "id": existing["id"], "nom": existing["denomination"]}, [chunk]

    # ------------------------------------------------------------------
    # Indexation ChromaDB (incrémentale ou complète)
    # ------------------------------------------------------------------
    def _index_chunks_in_chroma(
        self,
        chunks: list[dict[str, Any]],
        *,
        full_rebuild: bool = False,
        progress_cb=None,
    ) -> tuple[bool, int, str]:
        if not Config.USE_CHROMADB:
            return False, 0, "ChromaDB désactivé (indexation BM25+ en mémoire active)."
        try:
            import chromadb

            from scripts.build_vector_index import embed_batch
        except Exception as exc:
            return False, 0, f"ChromaDB non disponible ({exc}) ; indexation BM25+ appliquée."

        try:
            client = chromadb.PersistentClient(path=Config.CHROMA_PERSIST_DIR)
            if full_rebuild:
                with contextlib.suppress(Exception):
                    client.delete_collection(name=Config.CHROMA_COLLECTION)
            collection = client.get_or_create_collection(
                name=Config.CHROMA_COLLECTION,
                metadata={"hnsw:space": "cosine"},
            )
            batch_size = 64
            total = len(chunks)
            for i in range(0, total, batch_size):
                batch = chunks[i : i + batch_size]
                texts = [f"{c.get('title', '')}\n{c['text']}" for c in batch]
                embeddings = embed_batch(texts, Config.EMBEDDING_PROVIDER)
                collection.upsert(
                    ids=[c["chunk_id"] for c in batch],
                    documents=[c["text"] for c in batch],
                    embeddings=embeddings,
                    metadatas=[_flatten_chroma_meta(c) for c in batch],
                )
                if progress_cb and total > 0:
                    pct = 35 + int(((min(i + batch_size, total)) / total) * 50)
                    progress_cb(pct, f"Indexation vectorielle ChromaDB : {min(i + batch_size, total)}/{total} chunks")
            return True, int(collection.count()), f"ChromaDB synchronisé ({collection.count()} vecteurs)."
        except Exception as exc:
            return False, 0, f"Repli BM25+ (ChromaDB : {exc})."

    # ------------------------------------------------------------------
    # Lancement asynchrone des tâches en arrière-plan
    # ------------------------------------------------------------------
    def start_upsert_job(
        self,
        payload: dict[str, Any],
        *,
        admin_email: str = "admin",
        run_sync: bool = False,
    ) -> dict[str, Any]:
        category = str(payload.get("category") or "").strip().lower()
        nom = str(payload.get("nom") or "").strip()
        if category not in VALID_CATEGORIES:
            raise ValueError("Catégorie invalide (public, private ou ipes requis).")
        if len(nom) < 2:
            raise ValueError("Le nom de l'établissement doit contenir au moins 2 caractères.")

        job_id = f"rag-{uuid.uuid4().hex[:10]}"
        job: dict[str, Any] = {
            "id": job_id,
            "type": "upsert",
            "category": category,
            "target_name": nom,
            "enrich_web": bool(payload.get("enrich_web", True)),
            "created_by": admin_email,
            "status": "queued",
            "progress": 5,
            "step_label": "En file d'attente…",
            "steps_log": [{"at": _now_iso(), "message": f"Tâche créée pour « {nom} » ({category})."}],
            "web_sources": [],
            "result_summary": None,
            "error": None,
            "created_at": _now_iso(),
            "started_at": None,
            "finished_at": None,
        }
        with self._state_lock:
            self._jobs.insert(0, job)
            self._save_jobs_history()

        if run_sync:
            self._execute_upsert_job(job_id, dict(payload))
            return self.get_job(job_id) or job

        worker = threading.Thread(
            target=self._execute_upsert_job,
            args=(job_id, dict(payload)),
            name=f"scoguide-{job_id}",
            daemon=True,
        )
        worker.start()
        return dict(job)

    def _execute_upsert_job(self, job_id: str, payload: dict[str, Any]) -> None:
        from scoguide.runtime import runtime

        category = str(payload.get("category") or "ipes").strip().lower()
        nom = str(payload.get("nom") or "").strip()
        enrich_web = bool(payload.get("enrich_web", True))

        self._update_job(
            job_id,
            status="running",
            progress=15,
            started_at=_now_iso(),
            step_label="Validation des informations saisies…",
            log_msg="Démarrage du traitement en arrière-plan.",
        )

        try:
            web_data: dict[str, Any] = {}
            web_sources: list[dict[str, Any]] = []
            if enrich_web:
                self._update_job(
                    job_id,
                    progress=30,
                    step_label="Recherche web & affinage par l'agent IA…",
                    log_msg=f"Recherche web temps réel en cours sur « {nom} » (Cameroun)…",
                )
                embed_fn = getattr(runtime.rag_tools.retriever, "embed_fn", None)
                web_data, web_sources = self._web_enrich_establishment(payload, embed_fn=embed_fn)
                self._update_job(
                    job_id,
                    progress=55,
                    web_sources=web_sources,
                    step_label="Enregistrement dans la base structurée…",
                    log_msg=(
                        f"{len(web_sources)} source(s) web exploitée(s) pour affiner la fiche."
                        if web_sources
                        else "Aucune source web complémentaire trouvée ; utilisation des données admin."
                    ),
                )

            with self._write_lock:
                self._update_job(
                    job_id,
                    progress=68,
                    step_label="Mise à jour des fichiers JSON & chunks RAG…",
                )
                if category == "public":
                    saved_meta, new_chunks = self._persist_public_university(payload, web_data, web_sources)
                elif category == "private":
                    saved_meta, new_chunks = self._persist_private_university(payload, web_data, web_sources)
                else:
                    saved_meta, new_chunks = self._persist_ipes(payload, web_data, web_sources)

                total_chunks = _upsert_chunks_jsonl(new_chunks)
                self._update_job(
                    job_id,
                    progress=80,
                    step_label="Indexation vectorielle & BM25+ en arrière-plan…",
                    log_msg=f"Fiche {saved_meta['action']} ({saved_meta['id']}) · {total_chunks} chunks dans rag_chunks.jsonl.",
                )

                chroma_ok, vector_count, chroma_msg = self._index_chunks_in_chroma(
                    new_chunks, full_rebuild=False
                )
                self._update_job(
                    job_id,
                    progress=92,
                    step_label="Rechargement à chaud du moteur RAG…",
                    log_msg=chroma_msg,
                )
                reloaded = runtime.reload_knowledge_base()

            summary = {
                "action": saved_meta["action"],
                "record_id": saved_meta["id"],
                "nom": saved_meta["nom"],
                "category": category,
                "web_sources_count": len(web_sources),
                "total_chunks": reloaded["total_chunks"],
                "ipes_count": reloaded["ipes_count"],
                "vector_count": vector_count if chroma_ok else reloaded["vector_count"],
                "embedding_backend": reloaded["embedding_backend"],
            }
            self._update_job(
                job_id,
                status="completed",
                progress=100,
                step_label="Base RAG mise à jour et indexée.",
                log_msg=f"Rechargement à chaud terminé ({reloaded['total_chunks']} chunks actifs).",
                result_summary=summary,
                finished_at=_now_iso(),
            )
        except Exception:
            logger.exception("Échec de la tâche RAG upsert %s", job_id)
            self._update_job(
                job_id,
                status="failed",
                progress=100,
                step_label="Échec de la mise à jour RAG.",
                log_msg="Une erreur interne est survenue pendant la mise à jour RAG.",
                error="Une erreur interne est survenue pendant l'indexation. Consultez les journaux serveur.",
                finished_at=_now_iso(),
            )

    def start_full_reindex_job(
        self,
        *,
        admin_email: str = "admin",
        run_sync: bool = False,
    ) -> dict[str, Any]:
        job_id = f"reindex-{uuid.uuid4().hex[:10]}"
        job: dict[str, Any] = {
            "id": job_id,
            "type": "reindex",
            "category": "all",
            "target_name": "Réindexation complète (Public, Privé & IPES)",
            "enrich_web": False,
            "created_by": admin_email,
            "status": "queued",
            "progress": 5,
            "step_label": "En file d'attente…",
            "steps_log": [{"at": _now_iso(), "message": "Réindexation complète demandée par l'administrateur."}],
            "web_sources": [],
            "result_summary": None,
            "error": None,
            "created_at": _now_iso(),
            "started_at": None,
            "finished_at": None,
        }
        with self._state_lock:
            self._jobs.insert(0, job)
            self._save_jobs_history()

        if run_sync:
            self._execute_full_reindex_job(job_id)
            return self.get_job(job_id) or job

        worker = threading.Thread(
            target=self._execute_full_reindex_job,
            args=(job_id,),
            name=f"scoguide-{job_id}",
            daemon=True,
        )
        worker.start()
        return dict(job)

    def _execute_full_reindex_job(self, job_id: str) -> None:
        from scoguide.runtime import runtime

        self._update_job(
            job_id,
            status="running",
            progress=15,
            started_at=_now_iso(),
            step_label="Reconstruction des index structurés (régions, diplômes, domaines)…",
            log_msg="Lecture de ipes_structured.json et reconstruction des index inversés.",
        )
        try:
            with self._write_lock:
                ipes_list = json.loads(Config.IPES_PATH.read_text(encoding="utf-8"))
                _rebuild_ipes_indexes(ipes_list)

                self._update_job(
                    job_id,
                    progress=35,
                    step_label="Chargement des chunks RAG pour réindexation…",
                    log_msg=f"Index structurés reconstruits ({len(ipes_list)} IPES).",
                )
                chunks = [
                    json.loads(line)
                    for line in Config.CHUNKS_PATH.open("r", encoding="utf-8")
                    if line.strip()
                ]

                def _on_progress(pct: int, lbl: str) -> None:
                    self._update_job(job_id, progress=pct, step_label=lbl)

                chroma_ok, vector_count, chroma_msg = self._index_chunks_in_chroma(
                    chunks, full_rebuild=True, progress_cb=_on_progress
                )
                self._update_job(
                    job_id,
                    progress=90,
                    step_label="Rechargement à chaud du moteur RAG & BM25+…",
                    log_msg=chroma_msg,
                )
                reloaded = runtime.reload_knowledge_base()

            summary = {
                "action": "reindexed",
                "total_chunks": reloaded["total_chunks"],
                "ipes_count": reloaded["ipes_count"],
                "vector_count": vector_count if chroma_ok else reloaded["vector_count"],
                "embedding_backend": reloaded["embedding_backend"],
            }
            self._update_job(
                job_id,
                status="completed",
                progress=100,
                step_label="Réindexation complète terminée.",
                log_msg=f"Moteur RAG rechargé ({reloaded['total_chunks']} chunks actifs).",
                result_summary=summary,
                finished_at=_now_iso(),
            )
        except Exception:
            logger.exception("Échec de la réindexation RAG complète %s", job_id)
            self._update_job(
                job_id,
                status="failed",
                progress=100,
                step_label="Échec de la réindexation.",
                log_msg="Une erreur interne est survenue pendant la réindexation complète.",
                error="Une erreur interne est survenue pendant la réindexation. Consultez les journaux serveur.",
                finished_at=_now_iso(),
            )


rag_update_service = RagUpdateService()

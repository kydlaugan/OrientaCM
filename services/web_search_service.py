"""Service de recherche web temps réel orienté Cameroun avec reranking sémantique et condensation."""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from typing import Any
from urllib.parse import urlparse

from config import Config
from services.retriever_service import normalize_text, tokenize

TRUSTED_CAMEROON_DOMAINS = (
    "minesup.gov.cm",
    "minesec.gov.cm",
    "minefop.gov.cm",
    "minsante.cm",
    "obc.cm",
    "camgceboard.com",
    "examensdauq.com",
    "uy1.uninet.cm",
    "univ-yaounde2.cm",
    "univ-douala.cm",
    "univ-dschang.org",
    "univ-ndere.cm",
    "ubuea.cm",
    "uniba.cm",
    "univ-maroua.cm",
    "univ-bertoua.cm",
    "univ-ebolowa.cm",
    "univ-garoua.cm",
    "enam.cm",
    "polytechnique.cm",
    "enstp.cm",
    "supptic.cm",
    "campusfrance.org",
    "myiuc.com",
    "univ-iug.com",
    "siantou-univ.com",
    "institutsaintjean.org",
    "saintjeaningenieur.org",
    "prepavogt.org",
    "ucac-icy.net",
    "ucac-icam.com",
    "iaicameroun.com",
    "pkfinstitute.com",
    "ictuniversity.org",
    "jfn-it.com",
    "supdecoyaounde.com",
    "biakahc.org",
    "catuc.org",
    "udesmontagnes.aed-cm.org",
    "infosconcourseducation.com",
    "cameroon-tribune.cm",
    "investiraucameroun.com",
    "stopblablacam.com",
    "ecomatin.net",
)


def _cosine_similarity(v1: list[float], v2: list[float]) -> float:
    if not v1 or not v2 or len(v1) != len(v2):
        return 0.0
    dot = sum(a * b for a, b in zip(v1, v2, strict=True))
    n1 = math.sqrt(sum(a * a for a in v1))
    n2 = math.sqrt(sum(b * b for b in v2))
    if n1 == 0.0 or n2 == 0.0:
        return 0.0
    return dot / (n1 * n2)


def _extract_domain(url: str) -> str:
    try:
        host = urlparse(url).netloc.lower()
        return host[4:] if host.startswith("www.") else host
    except Exception:
        return ""


def _clean_snippet(text: str, max_len: int = 280) -> str:
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[: max_len - 1].rsplit(" ", 1)[0].rstrip(" ,;:-") + "…"


class CameroonWebSearchService:
    """Effectue une recherche web ciblée Cameroun, filtre et condense les résultats par pertinence sémantique."""

    def __init__(
        self,
        embed_fn: Callable[[str], list[float]] | None = None,
        enabled: bool | None = None,
        timeout: float | None = None,
        max_results: int | None = None,
    ):
        self.embed_fn = embed_fn
        self.enabled = Config.ENABLE_WEB_SEARCH if enabled is None else enabled
        self.timeout = Config.WEB_SEARCH_TIMEOUT_SECONDS if timeout is None else timeout
        self.max_results = Config.WEB_SEARCH_MAX_RESULTS if max_results is None else max_results

    @staticmethod
    def _clean_for_web(query: str) -> str:
        """Nettoie la ponctuation/fautes courantes et normalise les campus camerounais pour maximiser le rappel web."""
        text = re.sub(r"[;?!\"'’`]+", " ", query or "")
        text = re.sub(r"\s+", " ", text).strip()
        replacements = (
            (r"\bngoa?\s*ekell?e\b", "Ngoa-Ekellé Université de Yaoundé I"),
            (r"\b(?:l\s+)?universites?\s+(?:de\s+)?yaounde\s*1\b", "Université de Yaoundé I"),
            (r"\byaounde\s*1\b", "Université de Yaoundé I"),
            (r"\b(?:l\s+)?universites?\s+(?:de\s+)?yaounde\s*2\b", "Université de Yaoundé II Soa"),
            (r"\byaounde\s*2\b", "Université de Yaoundé II Soa"),
            (r"\best\s+ce\s+qu\s*(?:il|l)\s*y\s*a\b", " "),
            (r"\best\s+ce\s+que\b", " "),
            (r"\b(?:je\s+veux|je\s+voudrais|j\s+aimerais|dis\s+moi|donne\s+moi|listes?\s+moi)\b", " "),
            (r"\b(?:quelles?\s+sont|quels?\s+sont|c\s+est\s+quoi|il\s+y\s+a)\b", " "),
            (r"\bcameourn\b", "Cameroun"),
            (r"\bpubic\b", "public"),
        )
        for pat, rep in replacements:
            text = re.sub(pat, rep, text, flags=re.IGNORECASE)
        # Déduplique les répétitions consécutives éventuelles ("Université de Yaoundé I ... Université de Yaoundé I")
        text = re.sub(r"\s+", " ", text).strip()
        for phrase in ("Université de Yaoundé I", "Université de Yaoundé II Soa"):
            parts = re.split(re.escape(phrase), text, flags=re.IGNORECASE)
            if len(parts) > 2:
                text = phrase + " " + " ".join(p.strip() for p in parts if p.strip())
        return re.sub(r"\s+", " ", text).strip()

    @staticmethod
    def build_cameroon_query(query: str, system_lang: str = "fr") -> str:
        clean = CameroonWebSearchService._clean_for_web(query)
        norm = normalize_text(clean)
        parts = [clean]
        if "cameroun" not in norm and "cameroon" not in norm:
            parts.append("Cameroon" if system_lang == "en" else "Cameroun")
        if not any(
            k in norm
            for k in (
                "ipes", "minesup", "minesec", "minefop", "obc", "bts", "hnd", "licence", "master",
                "universite", "ecole", "lycee", "college", "bepc", "probatoire", "bac", "gce",
                "concours", "bourse", "salaire", "emploi", "metier", "orientation", "campus france",
            )
        ):
            is_prebac = any(k in norm for k in ("seconde", "premiere", "3eme", "troisieme", "cap", "cqp", "dqp", "enieg"))
            if system_lang == "en":
                parts.append("school orientation education" if is_prebac else "education orientation")
            else:
                parts.append("orientation scolaire" if is_prebac else "orientation scolaire et universitaire")
        return " ".join(parts)[:220]

    @staticmethod
    def build_compact_fallback_query(query: str, system_lang: str = "fr") -> str:
        """Requête ultra-compacte (5-7 mots-clés) si la requête complète renvoie 0 résultat."""
        clean = CameroonWebSearchService._clean_for_web(query)
        kw = [t for t in tokenize(clean) if t not in {"faire", "avoir", "peut", "peux", "plus", "tres", "pour", "avec", "des", "les"}]
        core = " ".join(kw[:7]).strip()
        if not core:
            return ""
        country = "Cameroon" if system_lang == "en" else "Cameroun"
        if country.lower() not in core.lower():
            core = f"{core} {country}"
        return core[:160]

    def _raw_ddg_search(self, query: str, max_results: int) -> list[dict[str, str]]:
        try:
            from ddgs import DDGS
        except ImportError:
            try:
                from duckduckgo_search import DDGS  # type: ignore[no-redef]
            except ImportError:
                return []

        try:
            with DDGS(timeout=int(max(8, round(self.timeout)))) as ddgs:
                raw_hits = list(ddgs.text(query, region="wt-wt", max_results=max_results))
        except Exception:
            return []

        normalized: list[dict[str, str]] = []
        for item in raw_hits:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "").strip()
            href = str(item.get("href") or item.get("url") or "").strip()
            body = str(item.get("body") or item.get("snippet") or "").strip()
            if title and href and body:
                normalized.append({"title": title, "url": href, "snippet": body})
        return normalized

    def search_and_condense(
        self,
        query: str,
        *,
        system_lang: str = "fr",
        top_k: int = 4,
    ) -> dict[str, Any]:
        """Recherche sur le web, reclasse sémantiquement et condense les informations pertinentes."""
        if not self.enabled or not (query or "").strip():
            return {"used": False, "query": "", "results": [], "condensed_summary": ""}

        scoped_query = self.build_cameroon_query(query, system_lang=system_lang)
        raw_hits = self._raw_ddg_search(scoped_query, max_results=max(self.max_results, top_k + 2))
        if not raw_hits:
            fallback_query = self.build_compact_fallback_query(query, system_lang=system_lang)
            if fallback_query and fallback_query != scoped_query:
                scoped_query = fallback_query
                raw_hits = self._raw_ddg_search(scoped_query, max_results=max(self.max_results, top_k + 2))
        if not raw_hits:
            return {"used": False, "query": scoped_query, "results": [], "condensed_summary": ""}

        # Reranking sémantique (FastEmbed cosine si disponible) + lexical + bonus domaines camerounais fiables
        q_tokens = set(tokenize(scoped_query))
        q_emb: list[float] | None = None
        if self.embed_fn is not None:
            try:
                q_emb = self.embed_fn(scoped_query)
            except Exception:
                q_emb = None

        scored: list[tuple[float, dict[str, Any]]] = []
        seen_urls: set[str] = set()
        for item in raw_hits:
            url = item["url"]
            if url in seen_urls:
                continue
            seen_urls.add(url)

            domain = _extract_domain(url)
            text_blob = f"{item['title']} {item['snippet']}"
            norm_blob = normalize_text(text_blob)

            # Score lexical
            lex_score = (
                sum(1 for t in q_tokens if t in norm_blob) / max(1, len(q_tokens))
                if q_tokens
                else 0.0
            )

            # Score sémantique (embeddings locaux FastEmbed)
            sem_score = 0.0
            if q_emb is not None and self.embed_fn is not None:
                try:
                    doc_emb = self.embed_fn(text_blob[:500])
                    sem_score = max(0.0, _cosine_similarity(q_emb, doc_emb))
                except Exception:
                    sem_score = 0.0

            # Bonus contexte Cameroun & domaines éducatifs fiables
            cm_signals = (
                "cameroun", "cameroon", "yaounde", "douala", "buea", "bamenda", "dschang",
                "maroua", "garoua", "ngaoundere", "bertoua", "ebolowa", "ngoa", "uy1", "uy2",
                "minesup", "minesec", "minefop", "obc", "ipes", "enspy", "fmsb", "enam",
            )
            cm_bonus = 0.14 if (domain.endswith(".cm") or any(s in norm_blob for s in cm_signals)) else 0.0
            trust_bonus = 0.18 if any(domain == td or domain.endswith("." + td) for td in TRUSTED_CAMEROON_DOMAINS) else 0.0

            total_score = (0.55 * sem_score + 0.45 * lex_score) if q_emb is not None else lex_score
            total_score += cm_bonus + trust_bonus

            scored.append((
                round(total_score, 4),
                cm_bonus > 0 or trust_bonus > 0,
                {
                    "title": item["title"],
                    "url": url,
                    "domain": domain,
                    "snippet": _clean_snippet(item["snippet"]),
                    "score": round(total_score, 4),
                },
            ))

        scored.sort(key=lambda kv: -kv[0])
        top_results = [
            entry
            for sc, is_cm_relevant, entry in scored
            if sc >= 0.30 and (is_cm_relevant or sc >= 0.48)
        ][:top_k]

        summary_lines = [
            f"- [{r['title']}] ({r['domain']}) : {r['snippet']}"
            for r in top_results
        ]
        return {
            "used": len(top_results) > 0,
            "query": scoped_query,
            "results": top_results,
            "condensed_summary": "\n".join(summary_lines),
        }

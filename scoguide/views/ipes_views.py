"""Vues IPES & Système Django — Santé, métadonnées, recherche multicritères et fiches IPES."""

from __future__ import annotations

from django.conf import settings
from django.http import HttpRequest, HttpResponse

from config import Config
from scoguide.auth_utils import api_endpoint, get_current_user, json_response
from scoguide.models import ScoGuideUser
from scoguide.runtime import runtime


@api_endpoint(["GET"])
def health(request: HttpRequest) -> HttpResponse:
    user = get_current_user(request)
    is_privileged = bool(settings.DEBUG) or (user is not None and user.role == "admin")
    if not is_privileged:
        return json_response({"status": "ok", "framework": "django"})

    tools = runtime.rag_tools
    agent = runtime.rag_agent
    return json_response(
        {
            "status": "ok",
            "framework": "django",
            "orchestrator": "langgraph" if agent.langgraph_enabled else "standard",
            "web_search_enabled": Config.ENABLE_WEB_SEARCH,
            "llm_provider": agent.provider,
            "llm_model": agent.model_name,
            "chromadb_active": bool(tools.retriever.chroma_collection),
            "vector_count": tools.retriever.vector_count,
            "embedding_backend": tools.retriever.embedding_backend,
            "total_ipes": len(tools.ipes_list),
            "total_chunks": len(tools.retriever.chunks),
            "total_users": ScoGuideUser.objects.count(),
        }
    )


@api_endpoint(["GET"])
def metadata(request: HttpRequest) -> HttpResponse:
    tools = runtime.rag_tools
    agent = runtime.rag_agent
    stats = tools.summary_stats
    return json_response(
        {
            "llm_provider": agent.provider,
            "llm_model": agent.model_name,
            "chromadb_active": bool(tools.retriever.chroma_collection),
            "total_ipes": stats["total_ipes"],
            "total_filieres": stats["total_filieres"],
            "total_specialites_uniques": stats["unique_specialites_indexed"],
            "regions": sorted(tools.by_region_city.keys()),
            "villes_par_region": {
                reg: sorted(cities.keys()) for reg, cities in tools.by_region_city.items()
            },
            "villes_principales": list(stats["ipes_by_city_top20"].keys()),
            "diplomes": list(stats["ipes_by_diploma"].keys()),
            "domaines": list(stats["ipes_by_domain"].keys()),
            "langues": ["français", "anglais", "bilingue"],
        }
    )


@api_endpoint(["GET"])
def search(request: HttpRequest) -> HttpResponse:
    tools = runtime.rag_tools
    q = (request.GET.get("q") or "").strip()
    region = (request.GET.get("region") or "").strip()
    ville = (request.GET.get("ville") or "").strip()
    diplome = (request.GET.get("diplome") or "").strip()
    domaine = (request.GET.get("domaine") or "").strip()
    langue = (request.GET.get("langue") or "").strip()
    limit = request.GET.get("limit", "15")

    try:
        limit_int = max(1, min(int(limit), 50))
    except ValueError:
        limit_int = 15

    structured = tools.search_ipes(
        mot_cle=q,
        region=region,
        ville=ville,
        diplome=diplome,
        domaine=domaine,
        langue=langue,
        limit=limit_int,
    )
    rag_hits = (
        tools.search_knowledge_base(
            query=q,
            region=region,
            ville=ville,
            diplome=diplome,
            top_k=5,
        )
        if q
        else {"nb_resultats": 0, "passages": []}
    )
    return json_response({"ipes": structured, "passages_rag": rag_hits})


@api_endpoint(["GET"])
def get_ipes(request: HttpRequest, ipes_id: str) -> HttpResponse:
    details = runtime.rag_tools.get_ipes_details(ipes_id)
    if "erreur" in details:
        return json_response(details, status=404)
    return json_response(details)

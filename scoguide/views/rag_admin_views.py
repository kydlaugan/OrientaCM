"""Vues API Admin RAG — Mise à jour, enrichissement Web IA et indexation en arrière-plan."""

from __future__ import annotations

from urllib.parse import urlparse

from django.http import HttpRequest, HttpResponse

from scoguide.auth_utils import api_endpoint, json_response, parse_json_body, require_admin
from scoguide.rate_limit import check_cooldown, check_rate_limit
from services.rag_update_service import VALID_CATEGORIES, rag_update_service


def _validate_optional_http_url(raw: str) -> tuple[str, str | None]:
    clean = (raw or "").strip()[:240]
    if not clean:
        return "", None
    parsed = urlparse(clean)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return "", "Le champ 'site_web' doit être une URL http:// ou https:// valide."
    return clean, None


@api_endpoint(["GET"])
def rag_status(request: HttpRequest) -> HttpResponse:
    """Retourne les métriques de la base RAG, la tâche active et l'historique paginé."""
    _, err = require_admin(request)
    if err:
        return err

    try:
        page = max(1, int(request.GET.get("page") or 1))
    except (TypeError, ValueError):
        page = 1
    try:
        per_page = max(1, min(30, int(request.GET.get("per_page") or 8)))
    except (TypeError, ValueError):
        per_page = 8

    return json_response(rag_update_service.get_status_payload(page=page, per_page=per_page))


@api_endpoint(["POST"])
def rag_upsert(request: HttpRequest) -> HttpResponse:
    """Lance en arrière-plan l'ajout/mise à jour d'un établissement (Public, Privé ou IPES) + enrichissement web + indexation RAG."""
    acting_admin, err = require_admin(request)
    if err or not acting_admin:
        return err  # type: ignore[return-value]

    rl_err = check_rate_limit(
        request,
        scope="admin_rag_upsert",
        limit=15,
        window_seconds=60,
        identifier=str(acting_admin.id),
    )
    if rl_err:
        return rl_err

    payload, body_err = parse_json_body(request)
    if body_err or payload is None:
        return body_err  # type: ignore[return-value]

    category = str(payload.get("category") or "").strip().lower()
    nom = str(payload.get("nom") or "").strip()
    if category not in VALID_CATEGORIES:
        return json_response(
            {"error": "La catégorie doit être 'public' (Université d'État), 'private' (Université privée) ou 'ipes'."},
            status=400,
        )
    if len(nom) < 2 or len(nom) > 220:
        return json_response(
            {"error": "Le nom de l'établissement doit contenir entre 2 et 220 caractères."},
            status=400,
        )

    safe_site_web, url_err = _validate_optional_http_url(str(payload.get("site_web") or ""))
    if url_err:
        return json_response({"error": url_err}, status=400)

    clean_payload = {
        "category": category,
        "nom": nom,
        "sigle": str(payload.get("sigle") or "").strip()[:30],
        "ville": str(payload.get("ville") or "").strip()[:100],
        "region": str(payload.get("region") or "").strip()[:60],
        "systeme": str(payload.get("systeme") or "").strip()[:60],
        "categorie": str(payload.get("categorie") or "").strip()[:120],
        "diplomes": payload.get("diplomes", ""),
        "domaines": payload.get("domaines", ""),
        "filieres": payload.get("filieres", ""),
        "grandes_ecoles": payload.get("grandes_ecoles", ""),
        "frais_indicatifs": str(payload.get("frais_indicatifs") or "").strip()[:180],
        "site_web": safe_site_web,
        "telephones": payload.get("telephones", ""),
        "notes": str(payload.get("notes") or "").strip()[:2000],
        "enrich_web": bool(payload.get("enrich_web", True)),
    }

    try:
        job = rag_update_service.start_upsert_job(
            clean_payload,
            admin_email=acting_admin.email,
        )
    except ValueError as exc:
        return json_response({"error": str(exc)}, status=400)

    return json_response({"ok": True, "job": job}, status=202)


@api_endpoint(["POST"])
def rag_reindex(request: HttpRequest) -> HttpResponse:
    """Lance une réindexation complète de la base RAG en arrière-plan."""
    acting_admin, err = require_admin(request)
    if err or not acting_admin:
        return err  # type: ignore[return-value]

    if rag_update_service.has_active_reindex():
        return json_response(
            {"error": "Une réindexation complète est déjà en cours en arrière-plan."},
            status=409,
        )

    allowed, retry_after = check_cooldown("admin_rag_reindex", cooldown_seconds=30)
    if not allowed:
        return json_response(
            {
                "error": "Réindexation déjà lancée récemment. Merci de patienter quelques secondes.",
                "retry_after": retry_after,
            },
            status=429,
            headers={"Retry-After": str(retry_after)},
        )

    job = rag_update_service.start_full_reindex_job(admin_email=acting_admin.email)
    return json_response({"ok": True, "job": job}, status=202)


@api_endpoint(["GET"])
def rag_job_detail(request: HttpRequest, job_id: str) -> HttpResponse:
    """Consulte l'avancement temps réel d'une tâche d'indexation RAG en arrière-plan."""
    _, err = require_admin(request)
    if err:
        return err

    job = rag_update_service.get_job((job_id or "").strip())
    if not job:
        return json_response({"error": "Tâche d'indexation introuvable."}, status=404)
    return json_response({"job": job})

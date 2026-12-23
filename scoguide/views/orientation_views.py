"""Vues Orientation Django durcies — Validation binaire des bulletins, admin sync & rate limit."""

from __future__ import annotations

import base64

from django.http import HttpRequest, HttpResponse

from scoguide.auth_utils import api_endpoint, get_current_user, json_response, parse_json_body, require_admin
from scoguide.models import StudentOrientationProfile
from scoguide.rate_limit import check_cooldown, check_rate_limit
from scoguide.runtime import runtime
from services.concours_sync_service import query_concours, sync_concours_from_web

MAX_BULLETIN_BYTES = 5 * 1024 * 1024  # 5 Mo max
ALLOWED_TEXT_EXTENSIONS = (".txt", ".csv", ".tsv")


def _detect_image_mime(raw: bytes) -> str | None:
    """Vérifie les signatures binaires (magic bytes) réelles pour PNG, JPEG et WEBP."""
    if not raw or len(raw) < 12:
        return None
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    return None


@api_endpoint(["GET"])
def presets(request: HttpRequest) -> HttpResponse:
    return json_response(runtime.recommendation_engine.get_presets_payload())


@api_endpoint(["GET"])
def profile(request: HttpRequest) -> HttpResponse:
    user = get_current_user(request)
    if not user:
        return json_response({"saved": False, "profile": None, "analysis": None})
    try:
        record = StudentOrientationProfile.objects.get(user=user)
    except StudentOrientationProfile.DoesNotExist:
        return json_response({"saved": False, "profile": None, "analysis": None})
    return json_response({"saved": True, **record.serialize()})


@api_endpoint(["POST"])
def analyze(request: HttpRequest) -> HttpResponse:
    user = get_current_user(request)
    if not user:
        return json_response(
            {
                "error": "Un compte ScoGuide est requis pour générer vos recommandations personnalisées.",
                "auth_required": True,
            },
            status=401,
        )

    rl_err = check_rate_limit(
        request,
        scope="orientation_analyze",
        limit=20,
        window_seconds=60,
        identifier=str(user.id),
    )
    if rl_err:
        return rl_err

    payload, err = parse_json_body(request)
    if err or payload is None:
        return json_response({"error": "Corps JSON invalide pour l'analyse d'orientation."}, status=400)

    analysis = runtime.recommendation_engine.analyze(payload)

    StudentOrientationProfile.objects.update_or_create(
        user=user,
        defaults={
            "profile_data": payload,
            "analysis_data": analysis,
        },
    )

    series = str(payload.get("series") or "").strip()
    if series and series != (user.bac_series or ""):
        user.bac_series = series[:40]
        user.save(update_fields=["bac_series", "updated_at"])

    return json_response({"saved": True, "profile": payload, "analysis": analysis})


@api_endpoint(["POST"])
def parse_bulletin(request: HttpRequest) -> HttpResponse:
    user = get_current_user(request)
    if not user:
        return json_response(
            {
                "ok": False,
                "error": "Connectez-vous ou créez un compte pour importer et analyser votre bulletin.",
                "auth_required": True,
            },
            status=401,
        )

    rl_err = check_rate_limit(
        request,
        scope="parse_bulletin",
        limit=10,
        window_seconds=60,
        identifier=str(user.id),
    )
    if rl_err:
        return rl_err

    engine = runtime.recommendation_engine

    if request.content_type and "multipart/form-data" in request.content_type:
        uploaded = request.FILES.get("file")
        if not uploaded or not uploaded.name:
            return json_response({"ok": False, "error": "Aucun fichier reçu."}, status=400)
        raw = uploaded.read(MAX_BULLETIN_BYTES + 1)
        if len(raw) > MAX_BULLETIN_BYTES:
            return json_response(
                {"ok": False, "error": "Fichier trop volumineux (5 Mo maximum)."},
                status=400,
            )

        detected_img = _detect_image_mime(raw)
        fname_lower = uploaded.name.lower()
        claimed_mime = (uploaded.content_type or "").lower()

        if detected_img:
            result = engine.parse_bulletin(
                filename=uploaded.name,
                mime_type=detected_img,
                raw_bytes=raw,
            )
            return json_response(result, status=(200 if result.get("ok") else 422))

        if claimed_mime.startswith("image/"):
            return json_response(
                {"ok": False, "error": "Format d'image invalide (PNG, JPEG ou WEBP uniquement)."},
                status=400,
            )

        if not fname_lower.endswith(ALLOWED_TEXT_EXTENSIONS):
            return json_response(
                {"ok": False, "error": "Format de fichier non pris en charge (PNG, JPEG, WEBP, CSV ou TXT)."},
                status=400,
            )

        result = engine.parse_bulletin(
            filename=uploaded.name,
            mime_type="text/plain",
            raw_bytes=raw,
        )
        return json_response(result, status=(200 if result.get("ok") else 422))

    payload, err = parse_json_body(request)
    if err or payload is None:
        return json_response(
            {"ok": False, "error": "Envoyez un fichier (multipart) ou un JSON."},
            status=400,
        )

    text_content = str(payload.get("text") or "")[:20000]
    b64_data = str(payload.get("image_base64") or "")
    verified_mime = ""
    raw_bytes = b""
    if b64_data:
        try:
            if "," in b64_data:
                _, b64_data = b64_data.split(",", 1)
            raw_bytes = base64.b64decode(b64_data, validate=True)
            if len(raw_bytes) > MAX_BULLETIN_BYTES:
                return json_response(
                    {"ok": False, "error": "Image trop volumineuse (5 Mo maximum)."},
                    status=400,
                )
        except Exception:
            return json_response({"ok": False, "error": "Image base64 invalide."}, status=400)

        detected_img = _detect_image_mime(raw_bytes)
        if not detected_img:
            return json_response(
                {"ok": False, "error": "Signature binaire d'image invalide (PNG, JPEG ou WEBP requis)."},
                status=400,
            )
        verified_mime = detected_img

    result = engine.parse_bulletin(
        filename=str(payload.get("filename") or "")[:120],
        mime_type=verified_mime,
        raw_bytes=raw_bytes,
        text_content=text_content,
    )
    return json_response(result, status=(200 if result.get("ok") else 422))


@api_endpoint(["GET"])
def concours(request: HttpRequest) -> HttpResponse:
    niveau = (request.GET.get("niveau") or "").strip()
    query = (request.GET.get("q") or "").strip()
    return json_response(query_concours(niveau=niveau, query=query))


@api_endpoint(["POST"])
def concours_sync(request: HttpRequest) -> HttpResponse:
    _, err = require_admin(request)
    if err:
        return err

    allowed, retry_after = check_cooldown("concours_sync", cooldown_seconds=600)
    if not allowed:
        return json_response(
            {
                "ok": False,
                "error": "Synchronisation web déjà effectuée récemment. Réessayez plus tard.",
                "retry_after": retry_after,
            },
            status=429,
            headers={"Retry-After": str(retry_after)},
        )

    stats = sync_concours_from_web()
    return json_response({"ok": True, **stats})


@api_endpoint(["GET"])
def universities(request: HttpRequest) -> HttpResponse:
    region = (request.GET.get("region") or "").strip()
    category = (request.GET.get("category") or "").strip()
    query = (request.GET.get("q") or "").strip()
    domaine = (request.GET.get("domaine") or "").strip()
    diplome = (request.GET.get("diplome") or "").strip()
    langue = (request.GET.get("langue") or "").strip()
    systeme = (request.GET.get("systeme") or "").strip()
    private_type = (request.GET.get("private_type") or "").strip()
    raw_page = request.GET.get("page", "1")
    raw_per_page = request.GET.get("per_page", "6")
    raw_limit = request.GET.get("limit")
    try:
        page = max(1, int(raw_page))
    except ValueError:
        page = 1
    try:
        per_page = max(1, min(int(raw_per_page), 60))
    except ValueError:
        per_page = 6
    limit: int | None = None
    if raw_limit is not None:
        try:
            limit = max(1, min(int(raw_limit), 120))
        except ValueError:
            limit = None
    return json_response(
        runtime.recommendation_engine.get_universities_payload(
            region=region,
            category=category,
            query=query,
            domaine=domaine,
            diplome=diplome,
            langue=langue,
            systeme=systeme,
            private_type=private_type,
            page=page,
            per_page=per_page,
            limit=limit,
        )
    )

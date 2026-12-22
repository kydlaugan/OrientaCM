"""Vues Orientation Django — Moteur neuro-symbolique XAI, bulletins, concours et universités."""

from __future__ import annotations

import base64

from django.http import HttpRequest, HttpResponse

from scoguide.auth_utils import api_endpoint, get_current_user, json_response, parse_json_body
from scoguide.models import StudentOrientationProfile
from scoguide.runtime import runtime

MAX_BULLETIN_BYTES = 5 * 1024 * 1024  # 5 Mo max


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
                "error": "Un compte ScoGuide est requis pour générer vos recommandations personnalisées et KPIs.",
                "auth_required": True,
            },
            status=401,
        )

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
        result = engine.parse_bulletin(
            filename=uploaded.name,
            mime_type=uploaded.content_type or "",
            raw_bytes=raw,
        )
        return json_response(result, status=(200 if result.get("ok") else 422))

    payload, err = parse_json_body(request)
    if err or payload is None:
        return json_response(
            {"ok": False, "error": "Envoyez un fichier (multipart) ou un JSON."},
            status=400,
        )

    text_content = str(payload.get("text") or "")
    b64_data = str(payload.get("image_base64") or "")
    mime_type = str(payload.get("mime_type") or "")
    raw_bytes = b""
    if b64_data:
        try:
            if "," in b64_data:
                header, b64_data = b64_data.split(",", 1)
                if not mime_type and "data:" in header and ";" in header:
                    mime_type = header.split("data:", 1)[1].split(";", 1)[0]
            raw_bytes = base64.b64decode(b64_data)
            if len(raw_bytes) > MAX_BULLETIN_BYTES:
                return json_response(
                    {"ok": False, "error": "Image trop volumineuse (5 Mo maximum)."},
                    status=400,
                )
        except Exception:
            return json_response({"ok": False, "error": "Image base64 invalide."}, status=400)

    result = engine.parse_bulletin(
        filename=str(payload.get("filename") or ""),
        mime_type=mime_type,
        raw_bytes=raw_bytes,
        text_content=text_content,
    )
    return json_response(result, status=(200 if result.get("ok") else 422))


@api_endpoint(["GET"])
def concours(request: HttpRequest) -> HttpResponse:
    niveau = (request.GET.get("niveau") or "").strip()
    return json_response(runtime.recommendation_engine.get_concours_payload(niveau=niveau))


@api_endpoint(["GET"])
def universities(request: HttpRequest) -> HttpResponse:
    region = (request.GET.get("region") or "").strip()
    category = (request.GET.get("category") or "").strip()
    return json_response(
        runtime.recommendation_engine.get_universities_payload(region=region, category=category)
    )

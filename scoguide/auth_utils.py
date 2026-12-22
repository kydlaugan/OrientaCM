"""Helpers d'authentification (Session Django + Bearer Token signé) et réponses JSON UTF-8."""

from __future__ import annotations

import functools
import json
import uuid
from typing import Any, Callable

from django.core.signing import BadSignature, SignatureExpired, TimestampSigner
from django.http import HttpRequest, JsonResponse
from django.views.decorators.csrf import csrf_exempt

from config import Config
from scoguide.models import ScoGuideUser


def api_endpoint(methods: list[str] | tuple[str, ...]) -> Callable:
    """Décorateur pour endpoints API JSON : csrf_exempt + gestion propre HTTP 405 en JSON."""
    allowed = {m.upper() for m in methods}

    def decorator(view_func: Callable) -> Callable:
        @csrf_exempt
        @functools.wraps(view_func)
        def wrapped(request: HttpRequest, *args: Any, **kwargs: Any):
            if request.method.upper() not in allowed:
                return json_response(
                    {"error": "Méthode HTTP non autorisée pour cet endpoint."},
                    status=405,
                    headers={"Allow": ", ".join(sorted(allowed))},
                )
            return view_func(request, *args, **kwargs)

        return wrapped

    return decorator


def json_response(payload: Any, status: int = 200, headers: dict[str, str] | None = None) -> JsonResponse:
    """Retourne un JsonResponse UTF-8 strict (accents français non échappés)."""
    resp = JsonResponse(
        payload,
        status=status,
        safe=isinstance(payload, dict),
        json_dumps_params={"ensure_ascii": False},
    )
    if headers:
        for k, v in headers.items():
            resp[k] = v
    return resp


def parse_json_body(request: HttpRequest) -> tuple[dict[str, Any] | None, JsonResponse | None]:
    """Décode un corps JSON objet ; retourne une erreur HTTP 400 propre si invalide."""
    if not request.body:
        return None, json_response({"error": "Le corps de la requête doit être un objet JSON valide."}, status=400)
    try:
        data = json.loads(request.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None, json_response({"error": "Le corps de la requête doit être un objet JSON valide."}, status=400)
    if not isinstance(data, dict):
        return None, json_response({"error": "Le corps de la requête doit être un objet JSON valide."}, status=400)
    return data, None


def _get_signer() -> TimestampSigner:
    return TimestampSigner(salt="scoguide-auth-v1")


def issue_token(user_id: str) -> str:
    return _get_signer().sign(str(user_id))


def verify_token(token: str) -> str | None:
    try:
        uid = _get_signer().unsign(token, max_age=Config.TOKEN_MAX_AGE_SECONDS)
        return uid if isinstance(uid, str) and uid else None
    except (BadSignature, SignatureExpired):
        return None


def parse_uuid(value: str | None) -> uuid.UUID | None:
    if not value or not isinstance(value, str):
        return None
    try:
        return uuid.UUID(value.strip())
    except (ValueError, AttributeError):
        return None


def get_current_user(request: HttpRequest) -> ScoGuideUser | None:
    """Résout l'utilisateur connecté via Bearer Token signé, session ou auth Django."""
    user_id: str | None = None

    auth_header = request.META.get("HTTP_AUTHORIZATION", "")
    if auth_header.startswith("Bearer "):
        token = auth_header[7:].strip()
        if token:
            user_id = verify_token(token)

    if not user_id:
        sess_uid = request.session.get("user_id")
        if isinstance(sess_uid, str) and sess_uid:
            user_id = sess_uid

    if not user_id and getattr(request, "user", None) and request.user.is_authenticated:
        if isinstance(request.user, ScoGuideUser) and request.user.is_active:
            return request.user

    uid = parse_uuid(user_id)
    if not uid:
        return None

    try:
        user = ScoGuideUser.objects.get(id=uid)
    except ScoGuideUser.DoesNotExist:
        request.session.pop("user_id", None)
        return None

    if not user.is_active:
        request.session.pop("user_id", None)
        return None

    return user


def require_auth(request: HttpRequest) -> tuple[ScoGuideUser | None, JsonResponse | None]:
    user = get_current_user(request)
    if not user:
        return None, json_response({"error": "Authentification requise."}, status=401)
    return user, None


def require_admin(request: HttpRequest) -> tuple[ScoGuideUser | None, JsonResponse | None]:
    user, err = require_auth(request)
    if err or not user:
        return None, err
    if user.role != "admin":
        return None, json_response({"error": "Accès réservé aux administrateurs."}, status=403)
    return user, None

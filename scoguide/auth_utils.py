"""Helpers d'authentification sécurisée (Session Django + Bearer révocable + CSRF intelligent)."""

from __future__ import annotations

import functools
import json
import uuid
from collections.abc import Callable
from typing import Any

from django.core.signing import BadSignature, SignatureExpired, TimestampSigner
from django.http import HttpRequest, JsonResponse
from django.middleware.csrf import CsrfViewMiddleware
from django.views.decorators.csrf import csrf_exempt

from config import Config
from scoguide.models import ScoGuideUser

SAFE_HTTP_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})


def _check_csrf_if_cookie_auth(request: HttpRequest) -> JsonResponse | None:
    """Impose CSRF sur toute requête mutative qui n'utilise pas exclusivement un Bearer token."""
    if request.method.upper() in SAFE_HTTP_METHODS:
        return None
    auth_header = request.META.get("HTTP_AUTHORIZATION", "")
    if auth_header.startswith("Bearer ") and auth_header[7:].strip():
        # Les appels API par en-tête Authorization: Bearer ne sont pas vulnérables au CSRF navigateur
        return None
    if getattr(request, "_dont_enforce_csrf_checks", False):
        return None

    # Vérification CSRF Django native pour toute requête cookie/navigateur
    reason = CsrfViewMiddleware(lambda req: None).process_view(request, lambda req: None, (), {})
    if reason is not None:
        return json_response(
            {"error": "Jeton de sécurité CSRF manquant ou invalide. Rechargez la page et réessayez."},
            status=403,
        )
    return None


def api_endpoint(methods: list[str] | tuple[str, ...]) -> Callable:
    """Décorateur API JSON : vérification HTTP 405 + protection CSRF pour les sessions navigateur."""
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
            csrf_err = _check_csrf_if_cookie_auth(request)
            if csrf_err is not None:
                return csrf_err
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
    return TimestampSigner(salt="scoguide-auth-v2")


def issue_token(user_id: str, token_version: int = 1) -> str:
    """Émet un jeton signé incluant la version de révocation de l'utilisateur."""
    return _get_signer().sign(f"{user_id}:{int(token_version)}")


def verify_token(token: str) -> tuple[str, int] | None:
    """Vérifie la signature, l'expiration et extrait (user_id, token_version)."""
    try:
        raw = _get_signer().unsign(token, max_age=Config.TOKEN_MAX_AGE_SECONDS)
        if not isinstance(raw, str) or ":" not in raw:
            return None
        uid_str, ver_str = raw.rsplit(":", 1)
        return uid_str, int(ver_str)
    except (BadSignature, SignatureExpired, ValueError):
        return None


def parse_uuid(value: str | None) -> uuid.UUID | None:
    if not value or not isinstance(value, str):
        return None
    try:
        return uuid.UUID(value.strip())
    except (ValueError, AttributeError):
        return None


def get_current_user(request: HttpRequest) -> ScoGuideUser | None:
    """Résout l'utilisateur connecté via Bearer Token révocable, session ou auth Django."""
    auth_header = request.META.get("HTTP_AUTHORIZATION", "")
    if auth_header.startswith("Bearer "):
        token = auth_header[7:].strip()
        if not token:
            return None
        verified = verify_token(token)
        if not verified:
            return None
        uid_str, token_ver = verified
        uid = parse_uuid(uid_str)
        if not uid:
            return None
        try:
            user = ScoGuideUser.objects.get(id=uid)
        except ScoGuideUser.DoesNotExist:
            return None
        if not user.is_active or int(user.token_version) != token_ver:
            return None
        return user

    sess_uid = request.session.get("user_id")
    if isinstance(sess_uid, str) and sess_uid:
        uid = parse_uuid(sess_uid)
        if uid:
            try:
                user = ScoGuideUser.objects.get(id=uid)
                if user.is_active:
                    return user
            except ScoGuideUser.DoesNotExist:
                pass
        request.session.pop("user_id", None)
        return None

    if (
        getattr(request, "user", None)
        and request.user.is_authenticated
        and isinstance(request.user, ScoGuideUser)
        and request.user.is_active
    ):
        return request.user

    return None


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

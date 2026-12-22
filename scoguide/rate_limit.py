"""Rate-limiter léger thread-safe basé sur le cache Django (anti brute-force et anti-abus API)."""

from __future__ import annotations

import threading
import time
from typing import Any

from django.conf import settings
from django.core.cache import cache
from django.http import HttpRequest, JsonResponse

_LOCK = threading.RLock()


def get_client_ip(request: HttpRequest) -> str:
    """Extrait l'IP cliente (respecte X-Forwarded-For uniquement si proxy de confiance configuré)."""
    if getattr(settings, "TRUST_PROXY_HEADERS", False):
        xff = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if xff:
            return xff.split(",")[0].strip()[:64]
    return str(request.META.get("REMOTE_ADDR") or "unknown")[:64]


def check_rate_limit(
    request: HttpRequest,
    *,
    scope: str,
    limit: int,
    window_seconds: int,
    identifier: str | None = None,
) -> JsonResponse | None:
    """Vérifie le quota sur fenêtre glissante ; retourne HTTP 429 JSON en cas de dépassement."""
    if not getattr(settings, "RATELIMIT_ENABLED", True):
        return None

    actor = identifier or get_client_ip(request)
    cache_key = f"rl:{scope}:{actor}"
    now = time.monotonic()
    cutoff = now - float(window_seconds)

    with _LOCK:
        timestamps: list[float] = cache.get(cache_key) or []
        timestamps = [ts for ts in timestamps if ts > cutoff]
        if len(timestamps) >= limit:
            retry_after = max(1, int(window_seconds - (now - timestamps[0])))
            resp = JsonResponse(
                {
                    "error": "Trop de requêtes effectuées. Merci de patienter quelques instants.",
                    "retry_after": retry_after,
                },
                status=429,
                json_dumps_params={"ensure_ascii": False},
            )
            resp["Retry-After"] = str(retry_after)
            return resp
        timestamps.append(now)
        cache.set(cache_key, timestamps, timeout=window_seconds + 5)

    return None


def clear_rate_limits() -> None:
    """Vide les compteurs de rate-limit (utile en tests)."""
    with _LOCK:
        cache.clear()


def check_cooldown(scope: str, cooldown_seconds: int) -> tuple[bool, int]:
    """Vérifie un verrou temporel global (ex. synchronisation web des concours)."""
    key = f"cooldown:{scope}"
    now = time.monotonic()
    with _LOCK:
        last_ts: Any = cache.get(key)
        if isinstance(last_ts, (int, float)):
            elapsed = now - last_ts
            if elapsed < cooldown_seconds:
                return False, max(1, int(cooldown_seconds - elapsed))
        cache.set(key, now, timeout=cooldown_seconds + 5)
    return True, 0

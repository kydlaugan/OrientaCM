"""Context processor Django injectant l'état live-reload dans les templates."""

from django.conf import settings
from django.http import HttpRequest


def view_helpers(request: HttpRequest) -> dict[str, object]:
    return {
        "live_reload_enabled": bool(getattr(settings, "LIVE_RELOAD", False)),
    }

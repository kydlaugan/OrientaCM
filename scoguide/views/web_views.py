"""Vues Web Django — Pages HTML, Swagger UI, OpenAPI JSON, Live-Reload et erreurs JSON."""

from __future__ import annotations

from pathlib import Path

from django.conf import settings
from django.http import HttpRequest, HttpResponse, HttpResponseNotFound
from django.shortcuts import redirect, render

from scoguide.auth_utils import api_endpoint, json_response
from scoguide.runtime import runtime
from services.openapi_service import build_openapi_spec


def _latest_mtime_ms(root: Path, suffixes: tuple[str, ...]) -> int:
    latest = 0
    if not root.exists():
        return latest
    for path in root.rglob("*"):
        if path.is_file() and path.suffix in suffixes:
            try:
                mtime = path.stat().st_mtime_ns // 1_000_000
                if mtime > latest:
                    latest = mtime
            except OSError:
                continue
    return latest


def index(request: HttpRequest) -> HttpResponse:
    return render(request, "index.html")


def swagger_ui(request: HttpRequest) -> HttpResponse:
    return render(request, "swagger.html")


def swagger_redirect(request: HttpRequest) -> HttpResponse:
    return redirect("/api/docs", permanent=False)


@api_endpoint(["GET"])
def openapi_json(request: HttpRequest) -> HttpResponse:
    server_url = request.build_absolute_uri("/").rstrip("/")
    return json_response(build_openapi_spec(server_url=server_url))


@api_endpoint(["GET"])
def dev_version(request: HttpRequest) -> HttpResponse:
    if not getattr(settings, "LIVE_RELOAD", False):
        return json_response({"error": "Endpoint API introuvable."}, status=404)

    static_dir = Path(settings.BASE_DIR) / "scoguide" / "static"
    template_dir = Path(settings.BASE_DIR) / "scoguide" / "templates"
    css_mtime = _latest_mtime_ms(static_dir, (".css",))
    assets_mtime = max(
        _latest_mtime_ms(static_dir, (".js",)),
        _latest_mtime_ms(template_dir, (".html", ".jinja", ".jinja2")),
    )
    return json_response(
        {
            "css": css_mtime,
            "assets": assets_mtime,
            "server_boot": runtime.server_boot_ms,
        },
        headers={"Cache-Control": "no-store"},
    )


def custom_404(request: HttpRequest, exception=None) -> HttpResponse:
    if request.path.startswith("/api/"):
        return json_response({"error": "Endpoint API introuvable."}, status=404)
    return HttpResponseNotFound("Page introuvable.")


def custom_500(request: HttpRequest) -> HttpResponse:
    if request.path.startswith("/api/"):
        return json_response({"error": "Erreur interne du serveur."}, status=500)
    return HttpResponse("Erreur interne du serveur.", status=500)

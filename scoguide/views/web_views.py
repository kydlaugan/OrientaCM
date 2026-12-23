"""Vues Web Django — Pages HTML (routes propres), Swagger UI, OpenAPI JSON et Live-Reload."""

from __future__ import annotations

from pathlib import Path

from django.conf import settings
from django.http import HttpRequest, HttpResponse, HttpResponseForbidden, HttpResponseNotFound
from django.shortcuts import redirect, render
from django.views.decorators.csrf import ensure_csrf_cookie

from scoguide.auth_utils import api_endpoint, get_current_user, json_response
from scoguide.runtime import runtime
from services.openapi_service import build_openapi_spec

ROUTE_TITLES: dict[str, str] = {
    "landing": "ScoGuide — Orientation Scolaire & Post-Bac au Cameroun",
    "dashboard": "Mon Tableau de Bord — ScoGuide",
    "onboarding": "Mon Bilan d'Orientation — ScoGuide",
    "chat": "Assistant d'Orientation — ScoGuide",
    "explorer": "Universités d'État — ScoGuide",
    "universites-etat": "Universités d'État — ScoGuide",
    "universites-privees": "Universités privées — ScoGuide",
    "ipes": "IPES agréés MINESUP — ScoGuide",
    "concours": "Grands Concours Nationaux — ScoGuide",
    "profile": "Mon Profil & Compte — ScoGuide",
    "admin": "Tableau de bord Administrateur — ScoGuide",
    "admin-rag": "Base de connaissances & Indexation — ScoGuide",
}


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


@ensure_csrf_cookie
def _render_shell(request: HttpRequest, route: str) -> HttpResponse:
    return render(
        request,
        "index.html",
        {
            "initial_route": route,
            "page_title": ROUTE_TITLES.get(route, ROUTE_TITLES["landing"]),
        },
    )


def index(request: HttpRequest) -> HttpResponse:
    return _render_shell(request, "landing")


def dashboard_page(request: HttpRequest) -> HttpResponse:
    return _render_shell(request, "dashboard")


def onboarding_page(request: HttpRequest) -> HttpResponse:
    return _render_shell(request, "onboarding")


def chat_page(request: HttpRequest) -> HttpResponse:
    return _render_shell(request, "chat")


def explorer_page(request: HttpRequest) -> HttpResponse:
    return _render_shell(request, "universites-etat")


def universites_etat_page(request: HttpRequest) -> HttpResponse:
    return _render_shell(request, "universites-etat")


def universites_privees_page(request: HttpRequest) -> HttpResponse:
    return _render_shell(request, "universites-privees")


def ipes_page(request: HttpRequest) -> HttpResponse:
    return _render_shell(request, "ipes")


def concours_page(request: HttpRequest) -> HttpResponse:
    return _render_shell(request, "concours")


def profile_page(request: HttpRequest) -> HttpResponse:
    return _render_shell(request, "profile")


def admin_dashboard_page(request: HttpRequest) -> HttpResponse:
    return _render_shell(request, "admin")


def admin_rag_page(request: HttpRequest) -> HttpResponse:
    return _render_shell(request, "admin-rag")


def _can_view_api_docs(request: HttpRequest) -> bool:
    if settings.DEBUG:
        return True
    user = get_current_user(request)
    return user is not None and user.role == "admin"


def swagger_ui(request: HttpRequest) -> HttpResponse:
    if not _can_view_api_docs(request):
        return HttpResponseForbidden("Accès réservé aux administrateurs.")
    return render(request, "swagger.html")


def swagger_redirect(request: HttpRequest) -> HttpResponse:
    if not _can_view_api_docs(request):
        return HttpResponseForbidden("Accès réservé aux administrateurs.")
    return redirect("scoguide_web:swagger_ui", permanent=False)


@api_endpoint(["GET"])
def openapi_json(request: HttpRequest) -> HttpResponse:
    if not _can_view_api_docs(request):
        return json_response({"error": "Accès réservé aux administrateurs."}, status=403)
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

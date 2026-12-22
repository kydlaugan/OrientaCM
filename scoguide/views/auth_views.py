"""Vues d'Authentification Django — Inscription, connexion, déconnexion et profil."""

from __future__ import annotations

from django.contrib.auth import login as auth_login
from django.contrib.auth import logout as auth_logout
from django.db import transaction
from django.http import HttpRequest, HttpResponse
from django.utils import timezone

from scoguide.auth_utils import api_endpoint, issue_token, json_response, parse_json_body, require_auth
from scoguide.models import EMAIL_REGEX, ScoGuideUser, normalize_email


@api_endpoint(["POST"])
def register(request: HttpRequest) -> HttpResponse:
    payload, err = parse_json_body(request)
    if err or payload is None:
        return err  # type: ignore[return-value]

    full_name = payload.get("full_name")
    email = payload.get("email")
    password = payload.get("password")
    bac_series = payload.get("bac_series", "")

    if not isinstance(full_name, str) or not isinstance(email, str) or not isinstance(password, str):
        return json_response(
            {"error": "Les champs 'full_name', 'email' et 'password' sont obligatoires."},
            status=400,
        )
    if not isinstance(bac_series, str):
        bac_series = ""

    clean_name = full_name.strip()
    clean_email = normalize_email(email)
    clean_bac = bac_series.strip()[:40]

    if len(clean_name) < 2 or len(clean_name) > 100:
        return json_response(
            {"error": "Le nom complet doit contenir entre 2 et 100 caractères."},
            status=400,
        )
    if not EMAIL_REGEX.match(clean_email) or len(clean_email) > 160:
        return json_response({"error": "Adresse e-mail invalide."}, status=400)
    if len(password) < 6 or len(password) > 128:
        return json_response(
            {"error": "Le mot de passe doit contenir au moins 6 caractères."},
            status=400,
        )

    with transaction.atomic():
        if ScoGuideUser.objects.filter(email=clean_email).exists():
            return json_response(
                {"error": "Un compte existe déjà avec cette adresse e-mail."},
                status=409,
            )
        is_first_user = ScoGuideUser.objects.count() == 0
        role = "admin" if is_first_user else "user"
        user = ScoGuideUser.objects.create_user(
            email=clean_email,
            full_name=clean_name,
            password=password,
            role=role,
            bac_series=clean_bac,
            is_active=True,
        )

    auth_login(request, user)
    request.session["user_id"] = str(user.id)
    return json_response(
        {"user": user.serialize(conversation_count=0), "token": issue_token(str(user.id))},
        status=201,
    )


@api_endpoint(["POST"])
def login(request: HttpRequest) -> HttpResponse:
    payload, err = parse_json_body(request)
    if err or payload is None:
        return err  # type: ignore[return-value]

    email = payload.get("email")
    password = payload.get("password")
    if not isinstance(email, str) or not isinstance(password, str):
        return json_response(
            {"error": "Les champs 'email' et 'password' sont obligatoires."},
            status=400,
        )

    clean_email = normalize_email(email)
    if not clean_email or not password:
        return json_response(
            {"error": "Adresse e-mail et mot de passe obligatoires."},
            status=401,
        )

    try:
        user = ScoGuideUser.objects.get(email=clean_email)
    except ScoGuideUser.DoesNotExist:
        return json_response({"error": "Identifiants invalides."}, status=401)

    if not user.check_password(password):
        return json_response({"error": "Identifiants invalides."}, status=401)

    if not user.is_active:
        return json_response(
            {"error": "Ce compte a été désactivé par un administrateur."},
            status=403,
        )

    now = timezone.now()
    user.last_login_at = now
    user.last_login = now
    user.save(update_fields=["last_login_at", "last_login", "updated_at"])

    auth_login(request, user)
    request.session["user_id"] = str(user.id)
    return json_response({"user": user.serialize(), "token": issue_token(str(user.id))})


@api_endpoint(["POST"])
def logout(request: HttpRequest) -> HttpResponse:
    request.session.pop("user_id", None)
    auth_logout(request)
    return json_response({"status": "logged_out"})


@api_endpoint(["GET", "PATCH"])
def me(request: HttpRequest) -> HttpResponse:
    user, err = require_auth(request)
    if err or not user:
        return err  # type: ignore[return-value]

    if request.method == "GET":
        return json_response({"user": user.serialize()})

    payload, body_err = parse_json_body(request)
    if body_err or payload is None:
        return body_err  # type: ignore[return-value]

    full_name = payload.get("full_name") if isinstance(payload.get("full_name"), str) else None
    bac_series = payload.get("bac_series") if isinstance(payload.get("bac_series"), str) else None
    new_password = payload.get("new_password") if isinstance(payload.get("new_password"), str) else None
    current_password = (
        payload.get("current_password") if isinstance(payload.get("current_password"), str) else None
    )

    update_fields: list[str] = []

    if full_name is not None:
        clean_name = full_name.strip()
        if len(clean_name) < 2 or len(clean_name) > 100:
            return json_response(
                {"error": "Le nom complet doit contenir entre 2 et 100 caractères."},
                status=400,
            )
        user.full_name = clean_name
        update_fields.append("full_name")

    if bac_series is not None:
        user.bac_series = bac_series.strip()[:40]
        update_fields.append("bac_series")

    if new_password is not None and new_password != "":
        if not current_password or not user.check_password(current_password):
            return json_response({"error": "Le mot de passe actuel est incorrect."}, status=400)
        if len(new_password) < 6 or len(new_password) > 128:
            return json_response(
                {"error": "Le nouveau mot de passe doit contenir au moins 6 caractères."},
                status=400,
            )
        user.set_password(new_password)
        update_fields.append("password")

    if update_fields:
        update_fields.append("updated_at")
        user.save(update_fields=update_fields)

    return json_response({"user": user.serialize()})

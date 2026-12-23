"""Vues Utilisateurs Django — Administration CRUD des comptes (réservé aux admins)."""

from __future__ import annotations

from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpRequest, HttpResponse

from scoguide.auth_utils import api_endpoint, json_response, parse_json_body, parse_uuid, require_admin
from scoguide.models import VALID_ROLES, Conversation, ScoGuideUser, is_valid_email, normalize_email


@api_endpoint(["GET", "POST"])
def users_collection(request: HttpRequest) -> HttpResponse:
    _, err = require_admin(request)
    if err:
        return err

    if request.method == "GET":
        q = (request.GET.get("q") or "").strip()
        role = (request.GET.get("role") or "").strip().lower()
        qs = ScoGuideUser.objects.annotate(conversation_count=Count("conversations")).order_by("-created_at")
        if q:
            qs = qs.filter(
                Q(full_name__icontains=q) | Q(email__icontains=q) | Q(bac_series__icontains=q)
            )
        if role in VALID_ROLES:
            qs = qs.filter(role=role)
        users = [u.serialize(conversation_count=int(u.conversation_count or 0)) for u in qs]
        return json_response({"users": users, "total": len(users)})

    payload, body_err = parse_json_body(request)
    if body_err or payload is None:
        return body_err  # type: ignore[return-value]

    full_name = payload.get("full_name")
    email = payload.get("email")
    password = payload.get("password")
    role = payload.get("role", "user")
    bac_series = payload.get("bac_series", "")
    is_active = payload.get("is_active", True)

    if not isinstance(full_name, str) or not isinstance(email, str) or not isinstance(password, str):
        return json_response(
            {"error": "Les champs 'full_name', 'email' et 'password' sont obligatoires."},
            status=400,
        )
    if not isinstance(role, str) or role not in VALID_ROLES:
        return json_response(
            {"error": "Le champ 'role' doit valoir 'user' ou 'admin'."},
            status=400,
        )
    if not isinstance(bac_series, str):
        bac_series = ""

    clean_name = full_name.strip()
    clean_email = normalize_email(email)
    if len(clean_name) < 2 or len(clean_name) > 100:
        return json_response(
            {"error": "Le nom complet doit contenir entre 2 et 100 caractères."},
            status=400,
        )
    if not is_valid_email(clean_email):
        return json_response(
            {"error": "Veuillez saisir une adresse e-mail valide (ex. nom@domaine.com)."},
            status=400,
        )
    if len(password) < 6 or len(password) > 128:
        return json_response(
            {"error": "Le mot de passe doit contenir au moins 6 caractères."},
            status=400,
        )

    if ScoGuideUser.objects.filter(email=clean_email).exists():
        return json_response(
            {"error": "Un compte existe déjà avec cette adresse e-mail."},
            status=409,
        )

    user = ScoGuideUser.objects.create_user(
        email=clean_email,
        full_name=clean_name,
        password=password,
        role=role,
        bac_series=bac_series.strip()[:40],
        is_active=bool(is_active),
    )
    return json_response({"user": user.serialize(conversation_count=0)}, status=201)


@api_endpoint(["GET", "PATCH", "DELETE"])
def user_detail(request: HttpRequest, user_id: str) -> HttpResponse:
    acting_admin, err = require_admin(request)
    if err or not acting_admin:
        return err  # type: ignore[return-value]

    uid = parse_uuid(user_id)
    if not uid:
        return json_response({"error": "Utilisateur introuvable."}, status=404)

    target = ScoGuideUser.objects.filter(id=uid).first()
    if not target:
        return json_response({"error": "Utilisateur introuvable."}, status=404)

    if request.method == "GET":
        convs = [
            c.serialize(include_messages=False)
            for c in Conversation.objects.filter(user=target).order_by("-updated_at")[:50]
        ]
        return json_response({"user": target.serialize(), "conversations": convs})

    if request.method == "DELETE":
        if str(target.id) == str(acting_admin.id):
            return json_response(
                {"error": "Vous ne pouvez pas supprimer votre propre compte administrateur."},
                status=400,
            )
        if target.role == "admin" and target.is_active:
            active_admins = ScoGuideUser.objects.filter(role="admin", is_active=True).count()
            if active_admins <= 1:
                return json_response(
                    {"error": "Impossible de supprimer le dernier administrateur actif."},
                    status=400,
                )
        tid = str(target.id)
        target.delete()
        return json_response({"status": "deleted", "id": tid})

    payload, body_err = parse_json_body(request)
    if body_err or payload is None:
        return body_err  # type: ignore[return-value]

    full_name = payload.get("full_name") if isinstance(payload.get("full_name"), str) else None
    email = payload.get("email") if isinstance(payload.get("email"), str) else None
    role = payload.get("role") if isinstance(payload.get("role"), str) else None
    bac_series = payload.get("bac_series") if isinstance(payload.get("bac_series"), str) else None
    password = payload.get("password") if isinstance(payload.get("password"), str) else None
    is_active = payload.get("is_active") if isinstance(payload.get("is_active"), bool) else None

    with transaction.atomic():
        update_fields: list[str] = []

        if full_name is not None:
            clean_name = full_name.strip()
            if len(clean_name) < 2 or len(clean_name) > 100:
                return json_response(
                    {"error": "Le nom complet doit contenir entre 2 et 100 caractères."},
                    status=400,
                )
            target.full_name = clean_name
            update_fields.append("full_name")

        if email is not None:
            clean_email = normalize_email(email)
            if not is_valid_email(clean_email):
                return json_response(
                    {"error": "Veuillez saisir une adresse e-mail valide (ex. nom@domaine.com)."},
                    status=400,
                )
            if ScoGuideUser.objects.filter(email=clean_email).exclude(id=target.id).exists():
                return json_response({"error": "Cette adresse e-mail est déjà utilisée."}, status=409)
            target.email = clean_email
            update_fields.append("email")

        if bac_series is not None:
            target.bac_series = bac_series.strip()[:40]
            update_fields.append("bac_series")

        new_role = target.role
        new_active = bool(target.is_active)

        if role is not None:
            if role not in VALID_ROLES:
                return json_response(
                    {"error": "Rôle invalide (valeurs acceptées : 'user', 'admin')."},
                    status=400,
                )
            new_role = role

        if is_active is not None:
            new_active = bool(is_active)

        was_active_admin = target.role == "admin" and target.is_active
        remains_active_admin = new_role == "admin" and new_active
        if was_active_admin and not remains_active_admin:
            active_admins = ScoGuideUser.objects.filter(role="admin", is_active=True).count()
            if active_admins <= 1:
                return json_response(
                    {"error": "Impossible de désactiver ou rétrograder le dernier administrateur actif."},
                    status=400,
                )

        if role is not None:
            target.role = new_role
            target.is_staff = new_role == "admin"
            target.is_superuser = new_role == "admin"
            target.token_version = int(target.token_version) + 1
            update_fields.extend(["role", "is_staff", "is_superuser", "token_version"])

        if is_active is not None:
            target.is_active = new_active
            if not new_active:
                target.token_version = int(target.token_version) + 1
                update_fields.append("token_version")
            update_fields.append("is_active")

        if password is not None and password != "":
            if len(password) < 6 or len(password) > 128:
                return json_response(
                    {"error": "Le nouveau mot de passe doit contenir au moins 6 caractères."},
                    status=400,
                )
            target.set_password(password)
            target.token_version = int(target.token_version) + 1
            update_fields.extend(["password", "token_version"])

        if update_fields:
            update_fields.append("updated_at")
            target.save(update_fields=list(dict.fromkeys(update_fields)))

    return json_response({"user": target.serialize()})

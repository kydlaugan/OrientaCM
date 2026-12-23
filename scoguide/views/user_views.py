"""Vues Utilisateurs Django — Administration CRUD des comptes (réservé aux admins)."""

from __future__ import annotations

import math
from collections import Counter
from datetime import timedelta
from typing import Any

from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpRequest, HttpResponse
from django.utils import timezone

from scoguide.auth_utils import api_endpoint, json_response, parse_json_body, parse_uuid, require_admin
from scoguide.models import (
    VALID_ROLES,
    ChatMessage,
    Concours,
    Conversation,
    ScoGuideUser,
    StudentOrientationProfile,
    is_valid_email,
    normalize_email,
)
from scoguide.runtime import runtime


def _serialize_admin_user(
    user: ScoGuideUser,
    *,
    conversation_count: int,
    message_count: int,
    orientation: StudentOrientationProfile | None,
) -> dict[str, Any]:
    base = user.serialize(conversation_count=conversation_count)
    profile_data = orientation.profile_data if orientation and isinstance(orientation.profile_data, dict) else {}
    analysis_data = orientation.analysis_data if orientation and isinstance(orientation.analysis_data, dict) else {}
    kpis = analysis_data.get("kpis") if isinstance(analysis_data.get("kpis"), dict) else {}
    bilan_completed = bool(orientation and kpis)

    base.update(
        {
            "is_staff": bool(user.is_staff),
            "message_count": int(message_count or 0),
            "bilan_completed": bilan_completed,
            "bilan_updated_at": (
                orientation.updated_at.replace(microsecond=0).isoformat()
                if orientation and orientation.updated_at
                else None
            ),
            "bilan_series": str(profile_data.get("series") or user.bac_series or ""),
            "bilan_level": str(profile_data.get("level") or ""),
            "bilan_ville": str(profile_data.get("ville") or kpis.get("ville_cible") or ""),
            "bilan_budget_fcfa": kpis.get("budget_max_fcfa"),
            "bilan_avg": kpis.get("effective_avg"),
            "bilan_top_cursus": str(kpis.get("top_cursus_name") or ""),
            "bilan_top_score": kpis.get("top_match_score"),
        }
    )
    return base


@api_endpoint(["GET"])
def admin_overview(request: HttpRequest) -> HttpResponse:
    """Tableau de bord global réservé aux administrateurs : KPIs plateforme + état de chaque utilisateur."""
    _, err = require_admin(request)
    if err:
        return err

    q = (request.GET.get("q") or "").strip()
    role = (request.GET.get("role") or "").strip().lower()
    status_filter = (request.GET.get("status") or "").strip().lower()  # active | inactive
    bilan_filter = (request.GET.get("bilan") or "").strip().lower()  # done | pending
    try:
        page = max(1, int(request.GET.get("page") or 1))
    except (TypeError, ValueError):
        page = 1
    try:
        per_page = max(1, min(50, int(request.GET.get("per_page") or 10)))
    except (TypeError, ValueError):
        per_page = 10

    now = timezone.now()
    seven_days_ago = now - timedelta(days=7)

    # KPIs globaux (indépendants des filtres de recherche)
    total_users = ScoGuideUser.objects.count()
    active_users = ScoGuideUser.objects.filter(is_active=True).count()
    inactive_users = total_users - active_users
    admin_count = ScoGuideUser.objects.filter(role="admin").count()
    simple_user_count = total_users - admin_count
    new_users_7d = ScoGuideUser.objects.filter(created_at__gte=seven_days_ago).count()
    active_last_7d = ScoGuideUser.objects.filter(last_login_at__gte=seven_days_ago).count()
    total_conversations = Conversation.objects.count()
    total_messages = ChatMessage.objects.count()
    total_concours = Concours.objects.count()
    web_concours = Concours.objects.filter(is_web_discovered=True).count()

    profiles_by_uid: dict[str, StudentOrientationProfile] = {
        str(p.user_id): p for p in StudentOrientationProfile.objects.all()
    }
    completed_bilans = 0
    top_cursus_counter: Counter[str] = Counter()
    for p in profiles_by_uid.values():
        if isinstance(p.analysis_data, dict) and isinstance(p.analysis_data.get("kpis"), dict):
            completed_bilans += 1
            cname = str(p.analysis_data["kpis"].get("top_cursus_name") or "").strip()
            if cname:
                top_cursus_counter[cname] += 1

    # On calcule le taux de complétion sur les comptes simples utilisateurs (les admins ne font pas de bilan)
    bilan_base = simple_user_count if simple_user_count > 0 else total_users
    pending_bilans = max(0, bilan_base - completed_bilans)
    bilan_rate = round((completed_bilans / bilan_base) * 100.0, 1) if bilan_base > 0 else 0.0

    top_domains = [
        {
            "label": name,
            "count": cnt,
            "pct": round((cnt / completed_bilans) * 100.0, 1) if completed_bilans > 0 else 0.0,
        }
        for name, cnt in top_cursus_counter.most_common(5)
    ]

    total_ipes = len(getattr(runtime.tools, "ipes_list", [])) if getattr(runtime, "tools", None) else 413
    llm_provider = getattr(getattr(runtime, "rag_agent", None), "provider", "offline") or "offline"

    # Liste filtrée & enrichie des utilisateurs
    qs = ScoGuideUser.objects.annotate(
        conversation_count=Count("conversations", distinct=True),
        message_count=Count("conversations__messages", distinct=True),
    ).order_by("-created_at")

    if q:
        qs = qs.filter(
            Q(full_name__icontains=q) | Q(email__icontains=q) | Q(bac_series__icontains=q)
        )
    if role in VALID_ROLES:
        qs = qs.filter(role=role)
    if status_filter == "active":
        qs = qs.filter(is_active=True)
    elif status_filter == "inactive":
        qs = qs.filter(is_active=False)

    users_list: list[dict[str, Any]] = []
    for u in qs:
        row = _serialize_admin_user(
            u,
            conversation_count=int(getattr(u, "conversation_count", 0) or 0),
            message_count=int(getattr(u, "message_count", 0) or 0),
            orientation=profiles_by_uid.get(str(u.id)),
        )
        if bilan_filter == "done" and not row["bilan_completed"]:
            continue
        if bilan_filter == "pending" and row["bilan_completed"]:
            continue
        users_list.append(row)

    total_filtered = len(users_list)
    total_pages = max(1, math.ceil(total_filtered / per_page))
    page = min(page, total_pages)
    start_idx = (page - 1) * per_page
    paged_users = users_list[start_idx : start_idx + per_page]

    return json_response(
        {
            "stats": {
                "total_users": total_users,
                "active_users": active_users,
                "inactive_users": inactive_users,
                "admin_count": admin_count,
                "simple_user_count": simple_user_count,
                "completed_bilans": completed_bilans,
                "pending_bilans": pending_bilans,
                "bilan_completion_rate": bilan_rate,
                "total_conversations": total_conversations,
                "total_messages": total_messages,
                "total_concours": total_concours,
                "web_concours": web_concours,
                "total_ipes": total_ipes,
                "total_public_universities": 11,
                "llm_provider": llm_provider,
                "new_users_7d": new_users_7d,
                "active_last_7d": active_last_7d,
            },
            "top_domains": top_domains,
            "users": paged_users,
            "total": total_filtered,
            "page": page,
            "per_page": per_page,
            "total_pages": total_pages,
        }
    )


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
        convs_qs = (
            Conversation.objects.filter(user=target)
            .annotate(annotated_msg_count=Count("messages", distinct=True))
            .order_by("-updated_at")[:50]
        )
        convs = [
            c.serialize(include_messages=False, message_count=int(getattr(c, "annotated_msg_count", 0) or 0))
            for c in convs_qs
        ]
        orientation = StudentOrientationProfile.objects.filter(user=target).first()
        total_msgs = ChatMessage.objects.filter(conversation__user=target).count()
        enriched_user = _serialize_admin_user(
            target,
            conversation_count=Conversation.objects.filter(user=target).count(),
            message_count=total_msgs,
            orientation=orientation,
        )
        return json_response(
            {
                "user": enriched_user,
                "orientation_profile": orientation.serialize() if orientation else None,
                "conversations": convs,
            }
        )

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

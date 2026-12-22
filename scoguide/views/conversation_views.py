"""Vues Conversations Django — Historique persistant des discussions utilisateur."""

from __future__ import annotations

from django.db.models import Count, OuterRef, Q, Subquery
from django.http import HttpRequest, HttpResponse

from scoguide.auth_utils import api_endpoint, json_response, parse_json_body, parse_uuid, require_auth
from scoguide.models import ChatMessage, Conversation
from scoguide.runtime import runtime


@api_endpoint(["GET", "POST"])
def conversations_collection(request: HttpRequest) -> HttpResponse:
    user, err = require_auth(request)
    if err or not user:
        return err  # type: ignore[return-value]

    if request.method == "GET":
        q = (request.GET.get("q") or "").strip()
        raw_limit = request.GET.get("limit", "50")
        try:
            limit = max(1, min(int(raw_limit), 200))
        except ValueError:
            limit = 50

        latest_msg_subquery = (
            ChatMessage.objects.filter(conversation=OuterRef("pk"))
            .order_by("-created_at", "-id")
            .values("content")[:1]
        )
        qs = (
            Conversation.objects.filter(user=user)
            .annotate(
                annotated_message_count=Count("messages", distinct=True),
                annotated_last_preview=Subquery(latest_msg_subquery),
            )
            .order_by("-updated_at", "-id")
        )
        if q:
            qs = qs.filter(Q(title__icontains=q) | Q(messages__content__icontains=q)).distinct()

        items = [
            c.serialize(
                include_messages=False,
                message_count=int(c.annotated_message_count or 0),
                last_message_preview=(c.annotated_last_preview or "")[:120],
            )
            for c in qs[:limit]
        ]
        return json_response({"conversations": items, "total": len(items)})

    payload, _ = parse_json_body(request)
    if not isinstance(payload, dict):
        payload = {}
    title = payload.get("title")
    if not isinstance(title, str) or not title.strip():
        title = "Nouvelle discussion"
    clean_title = title.strip()[:120] or "Nouvelle discussion"

    conv = Conversation.objects.create(user=user, title=clean_title)
    return json_response(
        {"conversation": conv.serialize(message_count=0, last_message_preview="")},
        status=201,
    )


@api_endpoint(["GET", "PATCH", "DELETE"])
def conversation_detail(request: HttpRequest, conv_id: str) -> HttpResponse:
    user, err = require_auth(request)
    if err or not user:
        return err  # type: ignore[return-value]

    conv_uuid = parse_uuid(conv_id)
    if not conv_uuid:
        return json_response({"error": "Conversation introuvable."}, status=404)

    qs = Conversation.objects.filter(id=conv_uuid)
    if user.role != "admin":
        qs = qs.filter(user=user)
    conv = qs.first()
    if not conv:
        return json_response({"error": "Conversation introuvable."}, status=404)

    if request.method == "GET":
        return json_response({"conversation": conv.serialize(include_messages=True)})

    if request.method == "PATCH":
        payload, body_err = parse_json_body(request)
        if body_err or payload is None or not isinstance(payload.get("title"), str):
            return json_response(
                {"error": "Le champ 'title' (chaîne non vide) est obligatoire."},
                status=400,
            )
        clean_title = payload["title"].strip()[:120]
        if not clean_title:
            return json_response(
                {"error": "Le titre de la conversation ne peut pas être vide."},
                status=400,
            )
        conv.title = clean_title
        conv.save(update_fields=["title", "updated_at"])
        return json_response({"conversation": conv.serialize(include_messages=False)})

    conv_id_str = str(conv.id)
    conv.delete()
    runtime.rag_agent.sessions.reset(conv_id_str)
    return json_response({"status": "deleted", "id": conv_id_str})

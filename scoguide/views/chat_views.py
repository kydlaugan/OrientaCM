"""Vues Chat Django — Orchestration JSON & Streaming SSE avec l'agent LangGraph RAG."""

from __future__ import annotations

import json
import logging
from typing import Any

from django.db import transaction
from django.http import HttpRequest, HttpResponse, StreamingHttpResponse

from scoguide.auth_utils import api_endpoint, get_current_user, json_response, parse_json_body, parse_uuid
from scoguide.models import (
    ChatMessage,
    Conversation,
    ScoGuideUser,
    StudentOrientationProfile,
    derive_conversation_title,
)
from scoguide.rate_limit import check_rate_limit
from scoguide.runtime import runtime

logger = logging.getLogger(__name__)


def _append_exchange(
    conv: Conversation,
    *,
    user_content: str,
    assistant_content: str,
    sources: list[dict[str, Any]] | None = None,
    provider: str = "",
) -> Conversation:
    with transaction.atomic():
        msg_count = conv.messages.count()
        ChatMessage.objects.create(
            conversation=conv,
            role="user",
            content=user_content,
            sources=[],
            provider="",
        )
        ChatMessage.objects.create(
            conversation=conv,
            role="assistant",
            content=assistant_content,
            sources=sources or [],
            provider=provider or "",
        )
        if msg_count == 0 and (not conv.title or conv.title == "Nouvelle discussion"):
            conv.title = derive_conversation_title(user_content)
        conv.save(update_fields=["title", "updated_at"])
    return conv


def _build_user_chat_context(user: ScoGuideUser | None) -> tuple[str, dict[str, Any] | None]:
    if not user:
        return "", None
    user_dict = user.serialize()
    user_bac_series = user.bac_series or ""
    try:
        profile_rec = StudentOrientationProfile.objects.get(user=user)
        if isinstance(profile_rec.analysis_data, dict):
            summary = str(profile_rec.analysis_data.get("profile_summary_for_chat") or "")
            if summary:
                user_dict["student_orientation_summary"] = summary
        if not user_bac_series and isinstance(profile_rec.profile_data, dict):
            user_bac_series = str(profile_rec.profile_data.get("series") or "")
    except StudentOrientationProfile.DoesNotExist:
        pass
    return user_bac_series, user_dict


def _parse_and_prepare_chat_request(request: HttpRequest):
    payload, err = parse_json_body(request)
    if err or payload is None:
        return None, err

    raw_attachment = payload.get("attachment")
    attachment = None
    if raw_attachment is not None:
        if not isinstance(raw_attachment, dict):
            return None, json_response({"error": "Le champ 'attachment' doit être un objet JSON."}, status=400)
        att_name = str(raw_attachment.get("name") or "document.txt").strip()[:120]
        att_content = raw_attachment.get("content")
        if not isinstance(att_content, str) or not att_content.strip():
            return None, json_response({"error": "Le contenu de la pièce jointe ne peut pas être vide."}, status=400)
        attachment = {
            "name": att_name or "document.txt",
            "content": att_content.strip()[:4000],
        }

    raw_message = payload.get("message")
    if (raw_message is None or (isinstance(raw_message, str) and not raw_message.strip())) and attachment:
        message = f"Analyse cette pièce jointe ({attachment['name']}) pour m'aider dans mon orientation."
    else:
        if not isinstance(raw_message, str) or not raw_message.strip():
            return None, json_response(
                {"error": "Le champ 'message' (chaîne non vide) est obligatoire."},
                status=400,
            )
        message = raw_message.strip()
    if len(message) > 2000:
        return None, json_response(
            {"error": "Le message ne doit pas dépasser 2000 caractères."},
            status=400,
        )

    raw_options = payload.get("options")
    options = {"web_search": True, "deep_analysis": True}
    if raw_options is not None:
        if not isinstance(raw_options, dict):
            return None, json_response({"error": "Le champ 'options' doit être un objet JSON."}, status=400)
        options = {
            "web_search": bool(raw_options.get("web_search", True)),
            "deep_analysis": bool(raw_options.get("deep_analysis", True)),
        }

    session_id = payload.get("session_id")
    if session_id is not None:
        if not isinstance(session_id, str) or len(session_id.strip()) > 128:
            return None, json_response(
                {"error": "Le champ 'session_id' doit être une chaîne de 128 caractères max."},
                status=400,
            )
        session_id = session_id.strip() or None

    conversation_id = payload.get("conversation_id")
    if conversation_id is not None:
        if not isinstance(conversation_id, str) or len(conversation_id.strip()) > 128:
            return None, json_response(
                {"error": "Le champ 'conversation_id' doit être une chaîne de 128 caractères max."},
                status=400,
            )
        conversation_id = conversation_id.strip() or None

    raw_filters = payload.get("filters")
    filters = None
    if raw_filters is not None:
        if not isinstance(raw_filters, dict):
            return None, json_response({"error": "Le champ 'filters' doit être un objet JSON."}, status=400)
        filters = {
            str(k): str(v).strip()
            for k, v in raw_filters.items()
            if isinstance(k, str) and v is not None and str(v).strip()
        }

    agent = runtime.rag_agent
    current_user = get_current_user(request)
    rl_err = check_rate_limit(
        request,
        scope="chat_user" if current_user else "chat_guest",
        limit=45 if current_user else 20,
        window_seconds=60,
        identifier=str(current_user.id) if current_user else None,
    )
    if rl_err:
        return None, rl_err

    active_conv: Conversation | None = None

    if current_user:
        if conversation_id:
            conv_uuid = parse_uuid(conversation_id)
            if not conv_uuid:
                return None, json_response({"error": "Conversation introuvable."}, status=404)
            qs = Conversation.objects.filter(id=conv_uuid)
            if current_user.role != "admin":
                qs = qs.filter(user=current_user)
            active_conv = qs.first()
            if not active_conv:
                return None, json_response({"error": "Conversation introuvable."}, status=404)
            existing_msgs = [m.serialize() for m in active_conv.messages.order_by("created_at", "id")]
            if existing_msgs:
                agent.sessions.set_history(str(active_conv.id), existing_msgs)
        else:
            active_conv = Conversation.objects.create(user=current_user)
        effective_session_id = str(active_conv.id)
    else:
        effective_session_id = session_id

    return {
        "message": message,
        "filters": filters,
        "options": options,
        "attachment": attachment,
        "effective_session_id": effective_session_id,
        "current_user": current_user,
        "active_conv": active_conv,
    }, None


def _sse_format(event_name: str, data: dict[str, Any]) -> str:
    return f"event: {event_name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@api_endpoint(["POST"])
def send_message(request: HttpRequest) -> HttpResponse:
    ctx, err = _parse_and_prepare_chat_request(request)
    if err or not ctx:
        return err  # type: ignore[return-value]

    agent = runtime.rag_agent
    user_bac_series, effective_user_info = _build_user_chat_context(ctx["current_user"])

    try:
        result = agent.chat(
            message=ctx["message"],
            session_id=ctx["effective_session_id"],
            filters=ctx["filters"],
            user_bac_series=user_bac_series,
            user_info=effective_user_info,
            options=ctx["options"],
            attachment=ctx["attachment"],
        )
    except Exception:
        logger.exception("Erreur lors du traitement /api/chat")
        return json_response(
            {"error": "Une erreur interne est survenue lors du traitement de votre demande."},
            status=500,
        )

    if ctx["current_user"] and ctx["active_conv"]:
        stored_user_content = (
            f"[Pièce jointe : {ctx['attachment']['name']}]\n{ctx['message']}"
            if ctx["attachment"]
            else ctx["message"]
        )
        updated_conv = _append_exchange(
            ctx["active_conv"],
            user_content=stored_user_content,
            assistant_content=result.get("reply", ""),
            sources=result.get("sources", []),
            provider=result.get("provider", ""),
        )
        result["conversation_id"] = str(updated_conv.id)
        result["conversation_title"] = updated_conv.title

    return json_response(result)


@api_endpoint(["POST"])
def stream_message(request: HttpRequest) -> HttpResponse:
    ctx, err = _parse_and_prepare_chat_request(request)
    if err or not ctx:
        return err  # type: ignore[return-value]

    agent = runtime.rag_agent
    user_bac_series, effective_user_info = _build_user_chat_context(ctx["current_user"])

    def generate():
        try:
            for ev in agent.chat_stream(
                message=ctx["message"],
                session_id=ctx["effective_session_id"],
                filters=ctx["filters"],
                user_bac_series=user_bac_series,
                user_info=effective_user_info,
                options=ctx["options"],
                attachment=ctx["attachment"],
            ):
                ev_type = ev.get("type", "chunk")
                if ev_type == "status":
                    yield _sse_format("status", {"message": ev.get("message", "")})
                elif ev_type == "reset":
                    yield _sse_format("reset", {"reason": "fallback"})
                elif ev_type == "chunk":
                    yield _sse_format("chunk", {"delta": ev.get("delta", "")})
                elif ev_type == "done":
                    done_payload = {
                        "session_id": ev.get("session_id"),
                        "provider": ev.get("provider"),
                        "reply": ev.get("reply", ""),
                        "tools_used": ev.get("tools_used", []),
                        "sources": ev.get("sources", []),
                        "graph_steps": ev.get("graph_steps", []),
                        "best_option": ev.get("best_option"),
                    }
                    if ctx["current_user"] and ctx["active_conv"]:
                        stored_user_content = (
                            f"[Pièce jointe : {ctx['attachment']['name']}]\n{ctx['message']}"
                            if ctx["attachment"]
                            else ctx["message"]
                        )
                        updated_conv = _append_exchange(
                            ctx["active_conv"],
                            user_content=stored_user_content,
                            assistant_content=done_payload["reply"],
                            sources=done_payload["sources"],
                            provider=done_payload.get("provider") or "",
                        )
                        done_payload["conversation_id"] = str(updated_conv.id)
                        done_payload["conversation_title"] = updated_conv.title
                    yield _sse_format("done", done_payload)
        except Exception:
            logger.exception("Erreur lors du streaming /api/chat/stream")
            yield _sse_format(
                "error",
                {"error": "Une erreur interne est survenue lors du traitement de votre demande."},
            )

    resp = StreamingHttpResponse(generate(), content_type="text/event-stream; charset=utf-8")
    resp["Cache-Control"] = "no-cache"
    resp["X-Accel-Buffering"] = "no"
    return resp


@api_endpoint(["POST"])
def reset_session(request: HttpRequest) -> HttpResponse:
    rl_err = check_rate_limit(request, scope="chat_reset", limit=30, window_seconds=60)
    if rl_err:
        return rl_err

    payload, _ = parse_json_body(request)
    if not isinstance(payload, dict):
        payload = {}
    session_id = payload.get("session_id")
    if isinstance(session_id, str) and session_id.strip():
        clean_sid = session_id.strip()[:128]
        # Protection IDOR : si l'identifiant correspond à une conversation persistée, vérifie le propriétaire
        conv_uuid = parse_uuid(clean_sid)
        if conv_uuid is not None:
            conv = Conversation.objects.filter(id=conv_uuid).first()
            if conv is not None:
                user = get_current_user(request)
                if not user or (user.role != "admin" and str(conv.user_id) != str(user.id)):
                    return json_response({"error": "Accès refusé pour cette session."}, status=403)
        runtime.rag_agent.sessions.reset(clean_sid)
        return json_response({"status": "reset_ok", "session_id": clean_sid})
    return json_response({"status": "reset_ok", "session_id": None})

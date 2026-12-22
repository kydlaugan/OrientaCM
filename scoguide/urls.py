"""Table de routage URL complète pour l'application ScoGuide (Web + API REST)."""

from django.urls import path

from scoguide.views import (
    auth_views,
    chat_views,
    conversation_views,
    ipes_views,
    orientation_views,
    user_views,
    web_views,
)

urlpatterns = [
    # Pages Web & Documentation API
    path("", web_views.index, name="index"),
    path("api/docs", web_views.swagger_ui, name="swagger_ui"),
    path("swagger", web_views.swagger_redirect, name="swagger_redirect"),
    path("api/openapi.json", web_views.openapi_json, name="openapi_json"),
    path("api/dev/version", web_views.dev_version, name="dev_version"),

    # Santé, Métadonnées, Recherche & IPES
    path("api/health", ipes_views.health, name="api_health"),
    path("api/metadata", ipes_views.metadata, name="api_metadata"),
    path("api/search", ipes_views.search, name="api_search"),
    path("api/ipes/<str:ipes_id>", ipes_views.get_ipes, name="api_ipes_detail"),

    # Authentification
    path("api/auth/register", auth_views.register, name="api_auth_register"),
    path("api/auth/login", auth_views.login, name="api_auth_login"),
    path("api/auth/logout", auth_views.logout, name="api_auth_logout"),
    path("api/auth/me", auth_views.me, name="api_auth_me"),

    # Chat & Streaming SSE
    path("api/chat", chat_views.send_message, name="api_chat"),
    path("api/chat/stream", chat_views.stream_message, name="api_chat_stream"),
    path("api/chat/reset", chat_views.reset_session, name="api_chat_reset"),

    # Conversations persistantes
    path("api/conversations", conversation_views.conversations_collection, name="api_conversations"),
    path("api/conversations/<str:conv_id>", conversation_views.conversation_detail, name="api_conversation_detail"),

    # Orientation XAI, Bulletins, Concours & Universités
    path("api/orientation/presets", orientation_views.presets, name="api_orientation_presets"),
    path("api/orientation/profile", orientation_views.profile, name="api_orientation_profile"),
    path("api/orientation/analyze", orientation_views.analyze, name="api_orientation_analyze"),
    path("api/orientation/parse-bulletin", orientation_views.parse_bulletin, name="api_orientation_parse_bulletin"),
    path("api/orientation/concours", orientation_views.concours, name="api_orientation_concours"),
    path("api/orientation/universities", orientation_views.universities, name="api_orientation_universities"),

    # Administration Utilisateurs (CRUD Admin)
    path("api/users", user_views.users_collection, name="api_users"),
    path("api/users/<str:user_id>", user_views.user_detail, name="api_user_detail"),
]

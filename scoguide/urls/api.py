"""Routes API REST Django regroupées par domaine métier (préfixées par /api/)."""

from django.urls import include, path

from scoguide.views import (
    auth_views,
    chat_views,
    conversation_views,
    ipes_views,
    orientation_views,
    rag_admin_views,
    user_views,
    web_views,
)

app_name = "scoguide_api"

auth_patterns = [
    path("register", auth_views.register, name="auth_register"),
    path("login", auth_views.login, name="auth_login"),
    path("logout", auth_views.logout, name="auth_logout"),
    path("me", auth_views.me, name="auth_me"),
]

orientation_patterns = [
    path("presets", orientation_views.presets, name="orientation_presets"),
    path("profile", orientation_views.profile, name="orientation_profile"),
    path("analyze", orientation_views.analyze, name="orientation_analyze"),
    path("parse-bulletin", orientation_views.parse_bulletin, name="orientation_parse_bulletin"),
    path("concours", orientation_views.concours, name="orientation_concours"),
    path("concours/sync", orientation_views.concours_sync, name="orientation_concours_sync"),
    path("universities", orientation_views.universities, name="orientation_universities"),
]

chat_patterns = [
    path("chat", chat_views.send_message, name="chat_send"),
    path("chat/stream", chat_views.stream_message, name="chat_stream"),
    path("chat/reset", chat_views.reset_session, name="chat_reset"),
]

conversation_patterns = [
    path("conversations", conversation_views.conversations_collection, name="conversations_list"),
    path("conversations/<str:conv_id>", conversation_views.conversation_detail, name="conversation_detail"),
]

user_patterns = [
    path("admin/overview", user_views.admin_overview, name="admin_overview"),
    path("admin/rag/status", rag_admin_views.rag_status, name="admin_rag_status"),
    path("admin/rag/upsert", rag_admin_views.rag_upsert, name="admin_rag_upsert"),
    path("admin/rag/reindex", rag_admin_views.rag_reindex, name="admin_rag_reindex"),
    path("admin/rag/jobs/<str:job_id>", rag_admin_views.rag_job_detail, name="admin_rag_job_detail"),
    path("users", user_views.users_collection, name="users_list"),
    path("users/<str:user_id>", user_views.user_detail, name="user_detail"),
]

urlpatterns = [
    # Documentation & outillage dev
    path("openapi.json", web_views.openapi_json, name="openapi_json"),
    path("dev/version", web_views.dev_version, name="dev_version"),

    # Santé, métadonnées & recherche IPES
    path("health", ipes_views.health, name="health"),
    path("metadata", ipes_views.metadata, name="metadata"),
    path("search", ipes_views.search, name="search"),
    path("ipes/<str:ipes_id>", ipes_views.get_ipes, name="ipes_detail"),

    # Groupes fonctionnels modulaires
    path("auth/", include(auth_patterns)),
    path("orientation/", include(orientation_patterns)),
    *chat_patterns,
    *conversation_patterns,
    *user_patterns,
]

"""Routes Web Django (pages HTML avec héritage de templates et URLs propres)."""

from django.urls import path

from scoguide.views import web_views

app_name = "scoguide_web"

urlpatterns = [
    path("", web_views.index, name="index"),
    path("dashboard/", web_views.dashboard_page, name="dashboard"),
    path("dashboard", web_views.dashboard_page),
    path("onboarding/", web_views.onboarding_page, name="onboarding"),
    path("onboarding", web_views.onboarding_page),
    path("chat/", web_views.chat_page, name="chat"),
    path("chat", web_views.chat_page),
    path("universites/", web_views.explorer_page, name="explorer"),
    path("universites", web_views.explorer_page),
    path("universites-etat/", web_views.universites_etat_page, name="universites_etat"),
    path("universites-etat", web_views.universites_etat_page),
    path("universites-privees/", web_views.universites_privees_page, name="universites_privees"),
    path("universites-privees", web_views.universites_privees_page),
    path("ipes/", web_views.ipes_page, name="ipes"),
    path("ipes", web_views.ipes_page),
    path("concours/", web_views.concours_page, name="concours"),
    path("concours", web_views.concours_page),
    path("profil/", web_views.profile_page, name="profile"),
    path("profil", web_views.profile_page),
    path("administration/", web_views.admin_dashboard_page, name="admin_dashboard"),
    path("administration", web_views.admin_dashboard_page),
    path("administration/rag/", web_views.admin_rag_page, name="admin_rag"),
    path("administration/rag", web_views.admin_rag_page),
    path("api/docs", web_views.swagger_ui, name="swagger_ui"),
    path("swagger", web_views.swagger_redirect, name="swagger_redirect"),
]

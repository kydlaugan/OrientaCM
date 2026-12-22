"""Routage racine du projet Django ScoGuide (Admin + Pages Web + API REST)."""

from django.contrib import admin
from django.urls import include, path

admin.site.site_header = "ScoGuide — Administration"
admin.site.site_title = "ScoGuide Admin"
admin.site.index_title = "Pilotage de la plateforme ScoGuide"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("scoguide.urls.api")),
    path("", include("scoguide.urls.web")),
]

handler404 = "scoguide.views.web_views.custom_404"
handler500 = "scoguide.views.web_views.custom_500"

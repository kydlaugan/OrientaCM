"""Configuration de l'application Django ScoGuide."""

from django.apps import AppConfig


class ScoGuideConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "scoguide"
    verbose_name = "ScoGuide — Orientation Scolaire & Post-Bac"

"""Commande manage.py sync_concours — Peuple et synchronise les concours camerounais depuis le web."""

from __future__ import annotations

from django.core.management.base import BaseCommand

from services.concours_sync_service import seed_official_concours, sync_concours_from_web


class Command(BaseCommand):
    help = "Charge le référentiel des concours camerounais et synchronise les annonces récentes depuis le web."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--offline",
            action="store_true",
            help="Peuple uniquement le référentiel officiel vérifié sans effectuer de recherche web.",
        )

    def handle(self, *args, **options) -> None:
        if options.get("offline"):
            count = seed_official_concours()
            self.stdout.write(self.style.SUCCESS(f"Référentiel officiel synchronisé : {count} concours en base."))
            return

        stats = sync_concours_from_web()
        self.stdout.write(
            self.style.SUCCESS(
                f"Synchronisation terminée : {stats['seeded']} officiels + {stats['web_upserted']} veille web "
                f"(Total en base : {stats['total_db']})."
            )
        )

"""Modèles Django ORM pour ScoGuide (Utilisateurs, Profils d'orientation XAI, Conversations, Messages)."""

from __future__ import annotations

import re
import uuid
from typing import Any

from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models

VALID_ROLES = ("user", "admin")
EMAIL_REGEX = re.compile(
    r"^[a-zA-Z0-9](?:[a-zA-Z0-9._%+-]{0,62}[a-zA-Z0-9])?@"
    r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?"
    r"(?:\.[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)*\.[a-zA-Z]{2,}$"
)


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def is_valid_email(email: str) -> bool:
    clean = normalize_email(email)
    if not clean or len(clean) > 160 or ".." in clean:
        return False
    local, _, domain = clean.partition("@")
    if not local or not domain or len(local) > 64:
        return False
    # Autorise aussi les parties locales d'un seul caractère (ex: x@y.cm)
    if len(local) == 1:
        return bool(re.match(r"^[a-zA-Z0-9]$", local)) and bool(
            re.match(
                r"^[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?"
                r"(?:\.[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)*\.[a-zA-Z]{2,}$",
                domain,
            )
        )
    return bool(EMAIL_REGEX.match(clean))


def derive_conversation_title(first_message: str) -> str:
    cleaned = re.sub(r"\s+", " ", (first_message or "").strip())
    if not cleaned:
        return "Nouvelle discussion"
    if len(cleaned) <= 58:
        return cleaned
    return cleaned[:55].rstrip(" ,;:-") + "…"


class ScoGuideUserManager(BaseUserManager["ScoGuideUser"]):
    """Gestionnaire personnalisé avec e-mail comme identifiant unique."""

    def create_user(
        self,
        email: str,
        full_name: str,
        password: str | None = None,
        *,
        role: str = "user",
        bac_series: str = "",
        is_active: bool = True,
        **extra_fields: Any,
    ) -> ScoGuideUser:
        clean_email = normalize_email(email)
        clean_name = (full_name or "").strip()
        if not is_valid_email(clean_email):
            raise ValueError("Adresse e-mail invalide.")
        if len(clean_name) < 2 or len(clean_name) > 100:
            raise ValueError("Le nom complet doit contenir entre 2 et 100 caractères.")

        resolved_role = role if role in VALID_ROLES else "user"
        is_staff = extra_fields.pop("is_staff", resolved_role == "admin")
        is_superuser = extra_fields.pop("is_superuser", resolved_role == "admin")

        user = self.model(
            email=clean_email,
            full_name=clean_name,
            role=resolved_role,
            bac_series=(bac_series or "").strip()[:40],
            is_active=bool(is_active),
            is_staff=bool(is_staff),
            is_superuser=bool(is_superuser),
            **extra_fields,
        )
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_superuser(
        self,
        email: str,
        full_name: str = "Administrateur ScoGuide",
        password: str | None = None,
        **extra_fields: Any,
    ) -> ScoGuideUser:
        extra_fields["is_staff"] = True
        extra_fields["is_superuser"] = True
        return self.create_user(
            email=email,
            full_name=full_name,
            password=password,
            role="admin",
            is_active=True,
            **extra_fields,
        )


class ScoGuideUser(AbstractBaseUser, PermissionsMixin):
    """Compte élève, parent ou administrateur ScoGuide."""

    ROLE_CHOICES = [
        ("user", "Utilisateur"),
        ("admin", "Administrateur"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    full_name = models.CharField("Nom complet", max_length=100)
    email = models.EmailField("Adresse e-mail", unique=True, max_length=160)
    role = models.CharField("Rôle", max_length=16, choices=ROLE_CHOICES, default="user")
    bac_series = models.CharField("Série / Niveau", max_length=40, blank=True, default="")
    is_active = models.BooleanField("Compte actif", default=True)
    is_staff = models.BooleanField("Accès admin Django", default=False)
    token_version = models.PositiveIntegerField("Version des jetons", default=1)
    created_at = models.DateTimeField("Créé le", auto_now_add=True)
    updated_at = models.DateTimeField("Mis à jour le", auto_now=True)
    last_login_at = models.DateTimeField("Dernière connexion", null=True, blank=True)

    objects = ScoGuideUserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["full_name"]

    class Meta:
        db_table = "scoguide_users"
        ordering = ["-created_at"]
        verbose_name = "Utilisateur"
        verbose_name_plural = "Utilisateurs"

    def __str__(self) -> str:
        return f"{self.full_name} <{self.email}>"

    def serialize(self, conversation_count: int | None = None) -> dict[str, Any]:
        count = (
            int(conversation_count)
            if conversation_count is not None
            else int(getattr(self, "conversation_count", self.conversations.count()))
        )
        return {
            "id": str(self.id),
            "full_name": self.full_name,
            "email": self.email,
            "role": self.role,
            "is_active": bool(self.is_active),
            "bac_series": self.bac_series or "",
            "created_at": self.created_at.replace(microsecond=0).isoformat() if self.created_at else "",
            "updated_at": self.updated_at.replace(microsecond=0).isoformat() if self.updated_at else "",
            "last_login_at": (
                self.last_login_at.replace(microsecond=0).isoformat() if self.last_login_at else None
            ),
            "conversation_count": count,
        }


class Conversation(models.Model):
    """Session de discussion persistante d'un utilisateur avec l'Assistant IA."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        ScoGuideUser,
        on_delete=models.CASCADE,
        related_name="conversations",
        verbose_name="Utilisateur",
    )
    title = models.CharField("Titre", max_length=120, default="Nouvelle discussion")
    created_at = models.DateTimeField("Créée le", auto_now_add=True)
    updated_at = models.DateTimeField("Mise à jour le", auto_now=True)

    class Meta:
        db_table = "scoguide_conversations"
        ordering = ["-updated_at"]
        indexes = [
            models.Index(fields=["user", "-updated_at"], name="idx_sg_conv_user_upd"),
        ]
        verbose_name = "Conversation"
        verbose_name_plural = "Conversations"

    def __str__(self) -> str:
        return f"{self.title} ({self.user.email})"

    def serialize(
        self,
        *,
        include_messages: bool = False,
        message_count: int | None = None,
        last_message_preview: str | None = None,
    ) -> dict[str, Any]:
        if message_count is None:
            message_count = int(getattr(self, "annotated_message_count", self.messages.count()))
        if last_message_preview is None:
            preview = getattr(self, "annotated_last_preview", None)
            if preview is None:
                last_msg = self.messages.order_by("-created_at", "-id").first()
                preview = (last_msg.content[:120] if last_msg else "")
            last_message_preview = preview or ""

        data: dict[str, Any] = {
            "id": str(self.id),
            "user_id": str(self.user_id),
            "title": self.title,
            "created_at": self.created_at.replace(microsecond=0).isoformat() if self.created_at else "",
            "updated_at": self.updated_at.replace(microsecond=0).isoformat() if self.updated_at else "",
            "message_count": message_count,
            "last_message_preview": last_message_preview,
        }
        if include_messages:
            data["messages"] = [m.serialize() for m in self.messages.order_by("created_at", "id")]
        return data


class ChatMessage(models.Model):
    """Message individuel (utilisateur ou assistant) au sein d'une conversation."""

    ROLE_CHOICES = [
        ("user", "Utilisateur"),
        ("assistant", "Assistant"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    conversation = models.ForeignKey(
        Conversation,
        on_delete=models.CASCADE,
        related_name="messages",
        verbose_name="Conversation",
    )
    role = models.CharField("Auteur", max_length=16, choices=ROLE_CHOICES)
    content = models.TextField("Contenu")
    sources = models.JSONField("Sources RAG / Web", default=list, blank=True)
    provider = models.CharField("Fournisseur LLM", max_length=64, blank=True, default="")
    created_at = models.DateTimeField("Créé le", auto_now_add=True)

    class Meta:
        db_table = "scoguide_messages"
        ordering = ["created_at"]
        indexes = [
            models.Index(fields=["conversation", "created_at"], name="idx_sg_msg_conv_crt"),
        ]
        verbose_name = "Message"
        verbose_name_plural = "Messages"

    def __str__(self) -> str:
        return f"[{self.role}] {self.content[:50]}"

    def serialize(self) -> dict[str, Any]:
        return {
            "id": str(self.id),
            "conversation_id": str(self.conversation_id),
            "role": self.role,
            "content": self.content,
            "sources": self.sources if isinstance(self.sources, list) else [],
            "provider": self.provider or "",
            "created_at": self.created_at.replace(microsecond=0).isoformat() if self.created_at else "",
        }


class StudentOrientationProfile(models.Model):
    """Dossier scolaire flexible + dernière analyse neuro-symbolique XAI de l'élève."""

    user = models.OneToOneField(
        ScoGuideUser,
        on_delete=models.CASCADE,
        primary_key=True,
        related_name="orientation_profile",
        verbose_name="Utilisateur",
    )
    profile_data = models.JSONField("Données scolaires & préférences", default=dict, blank=True)
    analysis_data = models.JSONField("Analyse XAI & Recommandations", default=dict, blank=True)
    updated_at = models.DateTimeField("Mis à jour le", auto_now=True)

    class Meta:
        db_table = "scoguide_student_profiles"
        verbose_name = "Profil d'orientation"
        verbose_name_plural = "Profils d'orientation"

    def __str__(self) -> str:
        return f"Profil XAI — {self.user.full_name}"

    def serialize(self) -> dict[str, Any]:
        return {
            "user_id": str(self.user_id),
            "profile": self.profile_data if isinstance(self.profile_data, dict) else {},
            "analysis": self.analysis_data if isinstance(self.analysis_data, dict) else {},
            "updated_at": self.updated_at.replace(microsecond=0).isoformat() if self.updated_at else "",
        }


class Concours(models.Model):
    """Concours nationaux camerounais stockés en base (référentiel officiel + veille web)."""

    NIVEAU_CHOICES = [
        ("bepc", "BEPC / CAP / GCE O-Level"),
        ("bac", "Bac / GCE A-Level"),
        ("licence", "Licence / Master"),
        ("autre", "Autre niveau"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    slug = models.SlugField("Identifiant unique", max_length=120, unique=True)
    nom = models.CharField("Nom du concours", max_length=220)
    niveau = models.CharField("Niveau", max_length=24, choices=NIVEAU_CHOICES, default="bac")
    niveau_label = models.CharField("Libellé niveau", max_length=100, default="Bac / GCE A-Level")
    series = models.CharField("Séries / diplômes requis", max_length=220, blank=True, default="")
    ville = models.CharField("Ville / Centres", max_length=160, blank=True, default="Cameroun")
    domaine = models.CharField("Domaines", max_length=260, blank=True, default="")
    periode_habituelle = models.CharField("Période / Session", max_length=140, blank=True, default="Selon arrêté annuel")
    frais_dossier = models.CharField("Frais de dossier", max_length=120, blank=True, default="Selon arrêté officiel")
    tutelle = models.CharField("Tutelle / Organisme", max_length=180, blank=True, default="MINESUP / Cameroun")
    pieces_cles = models.TextField("Pièces clés / Résumé", blank=True, default="")
    source_url = models.URLField("Lien source officiel", max_length=500, blank=True, default="")
    is_web_discovered = models.BooleanField("Découvert par veille web", default=False)
    last_synced_at = models.DateTimeField("Dernière synchronisation", null=True, blank=True)
    created_at = models.DateTimeField("Créé le", auto_now_add=True)
    updated_at = models.DateTimeField("Mis à jour le", auto_now=True)

    class Meta:
        db_table = "scoguide_concours"
        ordering = ["is_web_discovered", "nom"]
        indexes = [
            models.Index(fields=["niveau"], name="idx_sg_conc_niveau"),
            models.Index(fields=["is_web_discovered", "-updated_at"], name="idx_sg_conc_web_upd"),
        ]
        verbose_name = "Concours national"
        verbose_name_plural = "Concours nationaux"

    def __str__(self) -> str:
        return self.nom

    def serialize(self) -> dict[str, Any]:
        return {
            "id": self.slug,
            "uuid": str(self.id),
            "nom": self.nom,
            "niveau": self.niveau,
            "niveau_label": self.niveau_label,
            "series": self.series,
            "ville": self.ville,
            "domaine": self.domaine,
            "periode_habituelle": self.periode_habituelle,
            "frais_dossier": self.frais_dossier,
            "tutelle": self.tutelle,
            "pieces_cles": self.pieces_cles,
            "source_url": self.source_url,
            "is_web_discovered": bool(self.is_web_discovered),
            "last_synced_at": (
                self.last_synced_at.replace(microsecond=0).isoformat() if self.last_synced_at else None
            ),
        }

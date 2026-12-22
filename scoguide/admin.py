"""Interface d'administration Django pour ScoGuide."""

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from scoguide.models import ChatMessage, Conversation, ScoGuideUser, StudentOrientationProfile


@admin.register(ScoGuideUser)
class ScoGuideUserAdmin(UserAdmin):
    list_display = ("email", "full_name", "role", "bac_series", "is_active", "created_at", "last_login_at")
    list_filter = ("role", "is_active", "bac_series")
    search_fields = ("email", "full_name", "bac_series")
    ordering = ("-created_at",)
    readonly_fields = ("id", "created_at", "updated_at", "last_login_at", "last_login")

    fieldsets = (
        ("Identité", {"fields": ("id", "email", "full_name", "bac_series", "password")}),
        ("Permissions", {"fields": ("role", "is_active", "is_staff", "is_superuser", "groups", "user_permissions")}),
        ("Dates", {"fields": ("created_at", "updated_at", "last_login_at", "last_login")}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("email", "full_name", "role", "bac_series", "password1", "password2", "is_active"),
            },
        ),
    )


class ChatMessageInline(admin.TabularInline):
    model = ChatMessage
    extra = 0
    readonly_fields = ("role", "content", "provider", "created_at")
    can_delete = True


@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    list_display = ("title", "user", "created_at", "updated_at")
    list_filter = ("created_at",)
    search_fields = ("title", "user__email", "user__full_name")
    readonly_fields = ("id", "created_at", "updated_at")
    inlines = [ChatMessageInline]


@admin.register(ChatMessage)
class ChatMessageAdmin(admin.ModelAdmin):
    list_display = ("conversation", "role", "provider", "created_at")
    list_filter = ("role", "provider")
    search_fields = ("content", "conversation__title")
    readonly_fields = ("id", "created_at")


@admin.register(StudentOrientationProfile)
class StudentOrientationProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "updated_at")
    search_fields = ("user__email", "user__full_name")
    readonly_fields = ("updated_at",)

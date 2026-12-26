from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from unfold.admin import ModelAdmin
from unfold.forms import (
    AdminPasswordChangeForm,
    UserChangeForm,
    UserCreationForm,
)

from .models import ChatSession, Connection, CustomUser, Result, SchemaProject, TokenUsage


class CustomUserCreationForm(UserCreationForm):
    class Meta(UserCreationForm.Meta):
        model = CustomUser
        fields = ("email", "first_name", "last_name")


class CustomUserChangeForm(UserChangeForm):
    class Meta(UserChangeForm.Meta):
        model = CustomUser


@admin.register(CustomUser)
class CustomUserAdmin(BaseUserAdmin, ModelAdmin):
    model = CustomUser
    add_form = CustomUserCreationForm
    form = CustomUserChangeForm
    change_password_form = AdminPasswordChangeForm

    # Fields to show in the table view
    list_display = (
        "email",
        "first_name",
        "last_name",
        "get_full_name",
        "is_staff",
        "email_verified",
    )
    list_filter = ("is_staff", "is_active", "email_verified")
    ordering = ("email",)

    # Fields for editing an existing user
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Personal Info", {"fields": ("first_name", "last_name", "get_full_name")}),
        ("Status", {"fields": ("email_verified", "is_active", "is_staff", "is_superuser")}),
        ("Important dates", {"fields": ("last_login", "date_joined")}),
        ("Permissions", {"fields": ("groups", "user_permissions")}),
    )

    # Fields for creating a new user — MUST include password1/password2
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": (
                    "email",
                    "first_name",
                    "last_name",
                    "password1",
                    "password2",
                    "is_active",
                    "is_staff",
                ),
            },
        ),
    )

    search_fields = ("email", "first_name", "last_name")
    readonly_fields = ("get_full_name",)

    @admin.display(description="Full Name", ordering="first_name")
    def get_full_name(self, obj):
        return obj.full_name


@admin.register(ChatSession)
class ChatSessionAdmin(ModelAdmin):
    pass


@admin.register(Connection)
class ConnectionAdmin(ModelAdmin):
    list_display = ("id", "name", "type", "database", "user", "is_sample", "created_at")
    list_display_links = ("id", "name")
    # The DSN holds a database password: it is not searchable (it is stored
    # encrypted) and is shown masked and read-only.
    search_fields = ("id", "name", "database", "user__email")
    list_filter = ("type", "is_sample", "created_at")
    exclude = ("dsn",)
    readonly_fields = ("id", "masked_dsn", "created_at")

    @admin.display(description="DSN")
    def masked_dsn(self, obj):
        from core.services.connection import mask_dsn

        return mask_dsn(obj.dsn)

    ordering = ("-created_at",)


@admin.register(Result)
class ResultAdmin(ModelAdmin):
    pass


@admin.register(TokenUsage)
class TokenUsageAdmin(ModelAdmin):
    pass


@admin.register(SchemaProject)
class SchemaProjectAdmin(ModelAdmin):
    pass

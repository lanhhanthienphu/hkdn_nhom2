from django.contrib import admin
from accounts.admin import AccountAdminPermissionMixin
from .models import Article


@admin.register(Article)
class ArticleAdmin(AccountAdminPermissionMixin, admin.ModelAdmin):
    list_display = (
        "title",
        "is_published",
        "created_at",
        "updated_at",
    )
    search_fields = ("title", "content", "keywords")
    list_filter = ("is_published", "created_at")
    readonly_fields = ("created_at", "updated_at")
    fieldsets = (
        (
            "Thông tin bài viết",
            {
                "fields": ("title", "content", "keywords", "is_published"),
            },
        ),
        (
            "Thời gian",
            {
                "fields": ("created_at", "updated_at"),
            },
        ),
    )

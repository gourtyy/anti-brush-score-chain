from django.contrib import admin

from apps.core.models import AttackRun, AnchorVerifyLog, AttemptLog, Book, Identity, ScoreRecord


@admin.register(Book)
class BookAdmin(admin.ModelAdmin):
    list_display = ("title", "author", "category", "is_active", "score_count", "updated_at")
    list_filter = ("is_active", "category")
    search_fields = ("title", "author")

    @admin.display(description="评分数")
    def score_count(self, obj):
        return obj.scorerecord_set.count()


@admin.register(Identity)
class IdentityAdmin(admin.ModelAdmin):
    list_display = ("nickname", "address", "is_anchored", "is_active", "provider", "created_at")
    search_fields = ("nickname", "net_id", "anchor_hash", "address")
    list_filter = ("is_anchored", "is_active", "provider")


@admin.register(ScoreRecord)
class ScoreRecordAdmin(admin.ModelAdmin):
    list_display = ("identity", "book", "score", "block_number", "created_at")
    list_filter = ("book",)
    search_fields = ("nullifier", "tx_hash")


@admin.register(AnchorVerifyLog)
class AnchorVerifyLogAdmin(admin.ModelAdmin):
    list_display = ("provider", "net_id", "anchor_hash", "result", "created_at")
    list_filter = ("provider", "result")


@admin.register(AttemptLog)
class AttemptLogAdmin(admin.ModelAdmin):
    list_display = ("kind", "identity", "book", "reason", "created_at")
    list_filter = ("kind",)


@admin.register(AttackRun)
class AttackRunAdmin(admin.ModelAdmin):
    list_display = ("mode", "book", "attempts", "succeeded", "blocked", "created_at")
    list_filter = ("mode",)

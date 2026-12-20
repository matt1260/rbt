from django.contrib import admin

from .models import AccountSnapshot, Candidate, OutreachSettings, ScanRun, WatchQuery


@admin.register(Candidate)
class CandidateAdmin(admin.ModelAdmin):
    list_display = ('author_handle', 'status', 'score', 'author_followers', 'like_count', 'reply_likes', 'found_at')
    list_filter = ('status', 'source', 'query')
    search_fields = ('text', 'author_handle', 'draft_text', 'x_id')
    readonly_fields = ('found_at',)


@admin.register(WatchQuery)
class WatchQueryAdmin(admin.ModelAdmin):
    list_display = ('label', 'active', 'total_found', 'last_scanned_at')


@admin.register(ScanRun)
class ScanRunAdmin(admin.ModelAdmin):
    list_display = ('started_at', 'trigger', 'ok', 'posts_read', 'new_candidates', 'drafted', 'x_cost_usd', 'llm_cost_usd')
    list_filter = ('ok', 'trigger')


admin.site.register(OutreachSettings)
admin.site.register(AccountSnapshot)

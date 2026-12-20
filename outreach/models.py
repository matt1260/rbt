"""X (Twitter) reply desk: posts about the Bible found on X, the replies Claude drafts for them,
and what came of the ones Matt posted.

Nothing here posts to X. The scanner (outreach_tick, a Northflank cron job) reads X through the
official API and drafts replies; Matt reads each draft on /translate/outreach/ and posts it himself
through X's own compose screen. Keyword-triggered *automated* replies are against X's automation
rules, so the posting step stays a person's.
"""
from decimal import Decimal

from django.db import models
from django.utils import timezone


class OutreachSettings(models.Model):
    """One row (pk=1): switches, limits, prices and the house voice."""

    EFFORTS = [(e, e) for e in ('low', 'medium', 'high', 'xhigh')]

    scanning_enabled = models.BooleanField(default=False, help_text='Let the cron job search X and draft replies.')
    x_handle = models.CharField(max_length=50, blank=True, default='',
                                help_text='Your X username without @ (to track your replies and followers).')
    x_user_id = models.CharField(max_length=30, blank=True, default='')

    daily_draft_cap = models.PositiveIntegerField(default=25, help_text='Most drafts made per day.')
    daily_reply_goal = models.PositiveIntegerField(default=15)
    author_cooldown_days = models.PositiveIntegerField(default=7, help_text='Days before drafting for the same person again.')
    min_author_followers = models.PositiveIntegerField(default=200)
    max_post_age_hours = models.PositiveIntegerField(default=12)
    queries_per_tick = models.PositiveIntegerField(default=3, help_text='Searches per cron run (oldest-scanned first).')
    posts_per_query = models.PositiveIntegerField(default=10, help_text='10-100 posts asked for per search.')

    monthly_x_budget_usd = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal('60'))
    x_post_read_price = models.DecimalField(max_digits=8, decimal_places=4, default=Decimal('0.005'),
                                            help_text='USD per post read (check the X Developer Console).')
    x_user_read_price = models.DecimalField(max_digits=8, decimal_places=4, default=Decimal('0.010'),
                                            help_text='USD per user lookup.')

    model = models.CharField(max_length=40, default='claude-opus-5-5')
    effort = models.CharField(max_length=10, choices=EFFORTS, default='medium')
    max_reply_chars = models.PositiveIntegerField(default=280, help_text='280, or more with X Premium.')
    voice_notes = models.TextField(blank=True, default='', help_text='Extra guidance for the drafter: your voice, things to avoid.')

    # Tracking state for the cron job.
    own_since_id = models.CharField(max_length=30, blank=True, default='')
    last_account_check = models.DateTimeField(null=True, blank=True)
    last_metrics_refresh = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'outreach_settings'
        verbose_name_plural = 'outreach settings'

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def __str__(self):
        return 'Outreach settings'


class WatchQuery(models.Model):
    """An X search the scanner runs, with a briefing for the drafter on what RBT has to say."""

    label = models.CharField(max_length=80)
    query = models.CharField(max_length=512, help_text='X search syntax, e.g. ("John 1:1" OR "the Word was God") lang:en')
    briefing = models.TextField(blank=True, default='',
                                help_text="RBT's points on this topic and articles to mention; given to the drafter.")
    active = models.BooleanField(default=True)
    since_id = models.CharField(max_length=30, blank=True, default='')
    last_scanned_at = models.DateTimeField(null=True, blank=True)
    total_found = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'outreach_queries'
        ordering = ['label']

    def __str__(self):
        return self.label


class Candidate(models.Model):
    """A post on X that might deserve a reply, with its draft and, once posted, its outcome."""

    STATUS_CHOICES = [
        ('new', 'Found'),
        ('drafting', 'Drafting'),
        ('drafted', 'Draft ready'),
        ('approved', 'Approved'),
        ('opened', 'Sent to X compose'),
        ('replied', 'Replied'),
        ('skipped', 'Skipped'),
        ('expired', 'Expired'),
        ('failed', 'Draft failed'),
    ]
    WAITING = ('new', 'drafting', 'drafted', 'approved', 'opened', 'failed')

    x_id = models.CharField(max_length=30, unique=True)
    conversation_id = models.CharField(max_length=30, blank=True, default='')
    author_id = models.CharField(max_length=30, blank=True, default='')
    author_handle = models.CharField(max_length=50, blank=True, default='')
    author_name = models.CharField(max_length=100, blank=True, default='')
    author_followers = models.PositiveIntegerField(default=0)
    author_verified = models.BooleanField(default=False)
    text = models.TextField()
    lang = models.CharField(max_length=10, blank=True, default='')
    posted_at = models.DateTimeField(null=True, blank=True)
    like_count = models.PositiveIntegerField(default=0)
    reply_count = models.PositiveIntegerField(default=0)
    repost_count = models.PositiveIntegerField(default=0)
    quote_count = models.PositiveIntegerField(default=0)

    query = models.ForeignKey(WatchQuery, null=True, blank=True, on_delete=models.SET_NULL, related_name='candidates')
    source = models.CharField(max_length=10, default='scan', help_text="'scan' or 'manual' (pasted link).")
    found_at = models.DateTimeField(auto_now_add=True)
    score = models.FloatField(default=0)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='new')
    skip_reason = models.CharField(max_length=300, blank=True, default='')

    draft_text = models.TextField(blank=True, default='')
    draft_angle = models.CharField(max_length=300, blank=True, default='', help_text='What the post gets wrong.')
    draft_hook = models.CharField(max_length=300, blank=True, default='')
    draft_refs = models.JSONField(default=list, blank=True, help_text='[{"ref": "John 1:1", "url": "…"}]')
    draft_model = models.CharField(max_length=40, blank=True, default='')
    draft_cost_usd = models.DecimalField(max_digits=8, decimal_places=4, default=Decimal('0'))
    draft_error = models.TextField(blank=True, default='')
    drafted_at = models.DateTimeField(null=True, blank=True)
    redraft_note = models.CharField(max_length=500, blank=True, default='')

    approved_at = models.DateTimeField(null=True, blank=True)
    opened_at = models.DateTimeField(null=True, blank=True)
    replied_at = models.DateTimeField(null=True, blank=True)
    my_reply_id = models.CharField(max_length=30, blank=True, default='')
    my_reply_text = models.TextField(blank=True, default='')
    reply_likes = models.PositiveIntegerField(default=0)
    reply_replies = models.PositiveIntegerField(default=0)
    reply_reposts = models.PositiveIntegerField(default=0)
    reply_impressions = models.PositiveIntegerField(default=0)
    metrics_updated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'outreach_candidates'
        ordering = ['-score']
        indexes = [
            models.Index(fields=['status', '-score'], name='outreach_cand_status_idx'),
            models.Index(fields=['author_id'], name='outreach_cand_author_idx'),
            models.Index(fields=['replied_at'], name='outreach_cand_replied_idx'),
        ]

    def __str__(self):
        return f'@{self.author_handle} {self.x_id} ({self.status})'

    @property
    def post_url(self):
        return f'https://x.com/{self.author_handle or "i"}/status/{self.x_id}'

    @property
    def my_reply_url(self):
        return f'https://x.com/i/status/{self.my_reply_id}' if self.my_reply_id else ''

    @property
    def age_hours(self):
        if not self.posted_at:
            return None
        return (timezone.now() - self.posted_at).total_seconds() / 3600


class ScanRun(models.Model):
    """One run of the cron job (or of "Scan now"): what it read, found, drafted and spent."""

    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    trigger = models.CharField(max_length=10, default='cron')
    posts_read = models.PositiveIntegerField(default=0)
    users_read = models.PositiveIntegerField(default=0)
    new_candidates = models.PositiveIntegerField(default=0)
    drafted = models.PositiveIntegerField(default=0)
    replies_matched = models.PositiveIntegerField(default=0)
    x_cost_usd = models.DecimalField(max_digits=8, decimal_places=4, default=Decimal('0'))
    llm_cost_usd = models.DecimalField(max_digits=8, decimal_places=4, default=Decimal('0'))
    ok = models.BooleanField(default=True)
    log = models.TextField(blank=True, default='')

    class Meta:
        db_table = 'outreach_runs'
        ordering = ['-started_at']

    def __str__(self):
        return f'{self.started_at:%Y-%m-%d %H:%M} {self.trigger}'

    def note(self, line):
        self.log = (self.log + line + '\n')[-20000:]


def _today():
    return timezone.now().date()


class AccountSnapshot(models.Model):
    """Your account's counts, one row per day (the last reading of the day wins)."""

    date = models.DateField(unique=True, default=_today)
    followers = models.PositiveIntegerField(default=0)
    following = models.PositiveIntegerField(default=0)
    post_count = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'outreach_account_snapshots'
        ordering = ['-date']

    def __str__(self):
        return f'{self.date}: {self.followers} followers'

import uuid

from django.db import models

# Django genesis database 
class Genesis(models.Model):
    
    id = models.AutoField(primary_key=True)
    chapter = models.IntegerField()
    verse = models.IntegerField()
    html = models.TextField()
    text = models.TextField()
    hebrew = models.TextField()
    rbt_reader = models.TextField()
    
    class Meta:
        db_table = 'genesis'

    def __str__(self):
        return f"Chapter {self.chapter}, Verse {self.verse}"
    
class EngLXX(models.Model):
    
    verseID = models.CharField(max_length=50, primary_key=True)
    canon_order = models.TextField()
    book = models.TextField()
    chapter = models.TextField()
    startVerse = models.TextField()
    endVerse = models.TextField()
    verseText = models.TextField()

    class Meta:
        db_table = 'englxxup'

    def __str__(self):
        return f"Book {self.book}, Chapter {self.chapter}, Verse {self.startVerse}"

class LITV(models.Model):
    
    id = models.AutoField(primary_key=True)
    book = models.TextField()
    chapter = models.TextField()
    verse = models.TextField()
    text = models.TextField()

    class Meta:
        db_table = 'litv'

    def __str__(self):
        return f"Book {self.book}, Chapter {self.chapter}, Verse {self.verse}"
    
# Django genesis footnotes database 
class GenesisFootnotes(models.Model):
    
    id = models.AutoField(primary_key=True)
    footnote_id = models.TextField()
    footnote_html = models.TextField()
    original_footnotes_html = models.TextField()
    
    class Meta:
        db_table = 'genesis_footnotes'

    def __str__(self):
        return f"Footnote ID {self.footnote_id}, Footnote {self.footnote_html}"
    

class TranslationUpdates(models.Model):
    date = models.DateTimeField(primary_key=True)
    version = models.TextField()
    reference = models.TextField()
    update_text = models.TextField()

    class Meta:
        db_table = 'translation_updates'

    def __str__(self):
        return f"Date {self.date}, Reference {self.reference}, Update {self.update_text}"


class VerseTranslation(models.Model):
    """Multi-lingual translations for verses and footnotes"""
    
    STATUS_CHOICES = [
        ('ai_generated', 'AI Generated'),
        ('human_reviewed', 'Human Reviewed'),
        ('published', 'Published'),
    ]
    
    book = models.CharField(max_length=50)
    chapter = models.IntegerField()
    verse = models.IntegerField()
    language_code = models.CharField(max_length=10, db_index=True)
    verse_text = models.TextField(blank=True, null=True)
    source_hash = models.CharField(max_length=64, blank=True, null=True, db_index=True)
    footnote_id = models.CharField(max_length=50, blank=True, null=True)
    footnote_text = models.TextField(blank=True, null=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='ai_generated')
    generated_by = models.CharField(max_length=50, default='gemini-3.8-flash')
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        db_table = 'verse_translations'
        indexes = [
            models.Index(fields=['book', 'chapter', 'verse', 'language_code'], name='idx_verse_lang'),
        ]
    
    def __str__(self):
        return f"{self.book} {self.chapter}:{self.verse} ({self.language_code})"


class TranslationJob(models.Model):
    """Background translation job tracking"""
    
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('processing', 'Processing'),
        ('completed', 'Completed'),
        ('failed', 'Failed'),
    ]
    
    job_id = models.CharField(max_length=36, primary_key=True)  # UUID
    book = models.CharField(max_length=50)
    chapter = models.IntegerField()
    language_code = models.CharField(max_length=10)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    
    # Progress tracking
    total_verses = models.IntegerField(default=0)
    translated_verses = models.IntegerField(default=0)
    total_footnotes = models.IntegerField(default=0)
    translated_footnotes = models.IntegerField(default=0)
    
    # Metadata
    error_message = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(blank=True, null=True)
    completed_at = models.DateTimeField(blank=True, null=True)
    
    class Meta:
        db_table = 'translation_jobs'
        indexes = [
            models.Index(fields=['status', 'created_at'], name='idx_job_status'),
        ]
    
    def __str__(self):
        return f"Job {self.job_id}: {self.book} {self.chapter} ({self.language_code}) - {self.status}"
    
    @property
    def progress_percent(self):
        total = self.total_verses + self.total_footnotes
        done = self.translated_verses + self.translated_footnotes
        if total == 0:
            return 0
        return int((done / total) * 100)


class InterlinearConfig(models.Model):
    """Singleton-like model to store interlinear English replacements as JSON."""

    id = models.AutoField(primary_key=True)
    mapping = models.JSONField(default=dict)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.CharField(max_length=100, blank=True, null=True)

    class Meta:
        db_table = 'interlinear_config'

    def __str__(self):
        return f"InterlinearConfig (updated: {self.updated_at})"


class InterlinearApplyLog(models.Model):
    """Audit log for interlinear apply operations."""

    id = models.AutoField(primary_key=True)
    applied_at = models.DateTimeField(auto_now_add=True)
    user = models.CharField(max_length=150, blank=True, null=True)
    committed = models.BooleanField(default=False)
    total_candidates = models.IntegerField(default=0)
    applied_count = models.IntegerField(default=0)
    sample = models.TextField(blank=True, null=True)
    backup_file = models.TextField(blank=True, null=True)

    class Meta:
        db_table = 'interlinear_apply_log'
        ordering = ['-applied_at']

    def __str__(self):
        return f"InterlinearApplyLog {self.applied_at} user={self.user} applied={self.applied_count}"
class VisitorLocation(models.Model):
    """Tracks visitor locations for the heatmap analytics."""
    
    ip_address = models.GenericIPAddressField(db_index=True, blank=True, null=True) # Hashed IP or null
    user_agent = models.TextField(blank=True, null=True)
    path = models.CharField(max_length=255)
    country = models.CharField(max_length=100, blank=True, null=True)
    city = models.CharField(max_length=100, blank=True, null=True)
    latitude = models.FloatField(blank=True, null=True)
    longitude = models.FloatField(blank=True, null=True)
    timestamp = models.DateTimeField(auto_now_add=True, db_index=True)
    is_bot = models.BooleanField(default=False, db_index=True)

    class Meta:
        db_table = 'visitor_locations'
        indexes = [
            models.Index(fields=['timestamp', 'is_bot']),
        ]

    def __str__(self):
        return f"{self.country} - {self.city} ({self.timestamp})"


class AeonCorpusSource(models.Model):
    """Tracks source documents ingested into Aeon Bot corpus."""

    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('processing', 'Processing'),
        ('ready', 'Ready'),
        ('failed', 'Failed'),
    ]

    source_type = models.CharField(max_length=32, default='conversation', db_index=True)
    source_identifier = models.CharField(max_length=128, db_index=True)
    title = models.CharField(max_length=255, db_index=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending', db_index=True)
    metadata = models.JSONField(default=dict, blank=True)
    error_message = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    last_ingested_at = models.DateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'aeon_corpus_sources'
        unique_together = [('source_type', 'source_identifier')]
        indexes = [
            models.Index(fields=['source_type', 'title'], name='idx_aeon_source_type_title'),
            models.Index(fields=['status', 'updated_at'], name='idx_aeon_source_status'),
        ]

    def __str__(self):
        return f"{self.source_type}:{self.source_identifier} ({self.status})"


class AeonChunk(models.Model):
    """Stores chunked text and vector embeddings for retrieval."""

    source = models.ForeignKey(AeonCorpusSource, on_delete=models.CASCADE, related_name='chunks')
    chunk_index = models.IntegerField()
    role_mix = models.CharField(max_length=50, blank=True, null=True)
    start_turn = models.IntegerField(default=0)
    end_turn = models.IntegerField(default=0)
    text = models.TextField()
    text_hash = models.CharField(max_length=64, db_index=True)
    embedding = models.JSONField(blank=True, null=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'aeon_chunks'
        unique_together = [('source', 'chunk_index')]
        indexes = [
            models.Index(fields=['source', 'chunk_index'], name='idx_aeon_chunk_source_idx'),
            models.Index(fields=['text_hash'], name='idx_aeon_chunk_text_hash'),
        ]

    def __str__(self):
        return f"{self.source_id}#{self.chunk_index}"

class GeminiUsageLog(models.Model):
    timestamp = models.DateTimeField(auto_now_add=True, db_index=True)
    api_key_abbrev = models.CharField(max_length=20)
    request_type = models.CharField(max_length=50) # e.g. 'chapter', 'book_name', 'fallback'
    language_code = models.CharField(max_length=10)
    book = models.CharField(max_length=50, blank=True, null=True)
    chapter = models.IntegerField(blank=True, null=True)
    status_code = models.IntegerField(default=200) # 200 for success, 429 for rate limit, 500 for error
    error_message = models.TextField(blank=True, null=True)

    class Meta:
        db_table = 'gemini_usage_logs'



# ── Editable translation prompt configuration ───────────────────────────────
# The Gemini prompt used to be hard-coded in search/translation_utils.py, so every
# new nuance (a term whose technical sense a general translator gets wrong, a rule
# about preserving reflexive emphasis) needed a code change and a deploy. These
# models surface the whole scheme so it can be edited from the dashboard.
#
# The code constants remain as the seed and as a fallback: if these tables are
# empty or unreadable, prompt building falls back to them, so a bad edit or a
# missing migration can never leave the translator with no instructions at all.

class PromptRule(models.Model):
    """One numbered instruction in the translation prompt."""

    SCOPE_CHOICES = [
        ('chapter', 'Chapter prompt only'),
        ('footnote', 'Footnote prompt only'),
        ('both', 'Both prompts'),
    ]

    scope = models.CharField(max_length=10, choices=SCOPE_CHOICES, default='chapter')
    order = models.IntegerField(default=0, help_text='Sort order within its prompt.')
    text = models.TextField(help_text='The instruction as sent, without its number.')
    active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'prompt_rules'
        ordering = ['scope', 'order', 'id']

    def __str__(self):
        return f'[{self.scope}] {self.text[:60]}'


class PromptGlossaryTerm(models.Model):
    """An English phrase whose intended sense a translator would otherwise miss.

    `sense` steers every target language at once; per-language exact wording lives
    in PromptLanguageOverride.
    """

    term = models.CharField(max_length=200, unique=True)
    sense = models.TextField(help_text='What the phrase actually means here.')
    use_guidance = models.TextField(
        help_text="What to use, e.g. \"the target language's ordinary word for 'ratio'\".")
    avoid = models.TextField(
        blank=True, default='', help_text='Wordings that would be wrong.')
    active = models.BooleanField(default=True)
    order = models.IntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'prompt_glossary_terms'
        ordering = ['order', 'term']

    def __str__(self):
        return self.term


class PromptLanguageOverride(models.Model):
    """Exact rendering of a glossary term in one language.

    e.g. Polish "Logos Ratio" -> "Stosunek Logos": "relacja" can carry a
    quantitative sense, but "stosunek" is the conventional mathematical term.
    """

    term = models.ForeignKey(
        PromptGlossaryTerm, on_delete=models.CASCADE, related_name='overrides')
    language_code = models.CharField(max_length=10)
    rendering = models.CharField(max_length=300)
    active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'prompt_language_overrides'
        unique_together = [('term', 'language_code')]
        ordering = ['language_code']

    def __str__(self):
        return f'{self.language_code}: {self.term_id} -> {self.rendering}'


class ParaphrasePrompt(models.Model):
    """A named, reusable prompt preset for AI chapter paraphrases (the reader view).

    `instructions` is the editable style guidance; the fixed output rules the page
    depends on are appended by search/paraphrase.py and are not stored here.
    """

    name = models.CharField(max_length=100, unique=True)
    instructions = models.TextField()
    word_guidance = models.TextField(
        blank=True, default='', help_text='Paraphrase-specific word/usage notes, one per line.')
    include_glossary = models.BooleanField(
        default=True, help_text='Also include the active translation glossary terms.')
    is_default = models.BooleanField(default=False)
    updated_by = models.CharField(max_length=150, blank=True, default='')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'paraphrase_prompts'
        ordering = ['-is_default', 'name']

    def __str__(self):
        return self.name


class ChapterParaphrase(models.Model):
    """One AI-generated paraphrase of a whole chapter, from one model.

    Every generation is kept for comparison; at most one per chapter and language is
    published (shown to readers). `uid` is the stable identity used when syncing rows
    between local and production (manage.py sync_paraphrases).
    """

    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('running', 'Running'),
        ('done', 'Done'),
        ('failed', 'Failed'),
    ]

    uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    batch_id = models.UUIDField(db_index=True, help_text='Generations started together, for side-by-side comparison.')
    book = models.CharField(max_length=50)
    chapter = models.IntegerField()
    language_code = models.CharField(max_length=10, default='en')

    provider = models.CharField(max_length=20)
    model_name = models.CharField(max_length=100)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    error = models.TextField(blank=True, default='')

    html = models.TextField(blank=True, default='', help_text='Sanitised reader HTML with media placeholders resolved.')
    raw_output = models.TextField(blank=True, default='', help_text='Model output exactly as returned.')
    missing_verses = models.JSONField(default=list, blank=True)

    prompt_name = models.CharField(max_length=100, blank=True, default='')
    system_prompt = models.TextField(blank=True, default='', help_text='Full system prompt as sent.')
    source_hash = models.CharField(
        max_length=64, blank=True, default='', help_text="Hash of the chapter's verse text when generated.")

    input_tokens = models.IntegerField(null=True, blank=True)
    output_tokens = models.IntegerField(null=True, blank=True)
    thinking_tokens = models.IntegerField(null=True, blank=True)
    duration_ms = models.IntegerField(null=True, blank=True)

    is_published = models.BooleanField(default=False)
    published_at = models.DateTimeField(null=True, blank=True)
    created_by = models.CharField(max_length=150, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'chapter_paraphrases'
        ordering = ['-created_at']
        indexes = [models.Index(fields=['book', 'chapter', 'language_code'], name='chapter_paraphrase_ref_idx')]
        constraints = [
            models.UniqueConstraint(
                fields=['book', 'chapter', 'language_code'],
                condition=models.Q(is_published=True),
                name='one_published_paraphrase_per_chapter',
            ),
        ]

    def __str__(self):
        return f'{self.book} {self.chapter} [{self.language_code}] {self.model_name} ({self.status})'


class ResearchFlag(models.Model):
    """A verse, or one word in it, marked as unresolved: it needs more research.

    Set from the verse editors (OT editor and NT verse edit page). Staff see every flag at
    /translate/research/; open flags marked public are listed at /research/.
    """

    STATUS_CHOICES = [('open', 'Open'), ('resolved', 'Resolved')]
    TESTAMENT_CHOICES = [('ot', 'Old Testament'), ('nt', 'New Testament')]

    testament = models.CharField(max_length=2, choices=TESTAMENT_CHOICES)
    book = models.CharField(max_length=50)
    chapter = models.IntegerField()
    verse = models.IntegerField()

    # A word flag names the word; a verse flag leaves these empty.
    word_position = models.IntegerField(null=True, blank=True, help_text="The word's place in the verse (1 = first).")
    word_text = models.CharField(max_length=100, blank=True, default='', help_text='Hebrew or Greek, as shown in the editor.')
    word_gloss = models.CharField(max_length=200, blank=True, default='')
    strongs = models.CharField(max_length=20, blank=True, default='')

    question = models.TextField(help_text='What is unresolved.')
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='open')
    resolution = models.TextField(blank=True, default='', help_text='How it was settled.')
    is_public = models.BooleanField(default=True, help_text='List it on the public /research/ page.')

    created_by = models.CharField(max_length=150, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'research_flags'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['book', 'chapter', 'verse'], name='research_flag_ref_idx'),
            models.Index(fields=['status', 'is_public'], name='research_flag_status_idx'),
        ]

    def __str__(self):
        word = f' "{self.word_text}"' if self.word_text else ''
        return f'{self.book} {self.chapter}:{self.verse}{word} ({self.status})'


class FundingNoticeEvent(models.Model):
    """The site-wide funding notice (static/funding-notice.js): one row each time a visitor
    closes it or follows its "Keep it online" link. Nothing identifying is kept."""

    ACTION_CHOICES = [('closed', 'Closed'), ('clicked', 'Clicked "Keep it online"')]

    action = models.CharField(max_length=10, choices=ACTION_CHOICES)
    site = models.CharField(max_length=10, blank=True, default='', help_text="'reader' or 'www'.")
    path = models.CharField(max_length=200, blank=True, default='')
    lang = models.CharField(max_length=10, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = 'funding_notice_events'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.action} {self.site}{self.path} {self.created_at:%Y-%m-%d %H:%M}'

"""
Django settings for realbible project.

For more information on this file, see
https://docs.djangoproject.com/en/4.1/topics/settings/

For the full list of settings and their values, see
https://docs.djangoproject.com/en/4.1/ref/settings/
"""

from pathlib import Path
import os
import logging
from logging.handlers import TimedRotatingFileHandler
import dj_database_url
from dotenv import load_dotenv

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

# Load .env file explicitly from BASE_DIR and OVERRIDE existing environment variables
env_path = BASE_DIR / '.env'
# Optional debug prints for environment loading — only output when explicitly enabled
if os.getenv('SETTINGS_PRINT', 'False') == 'True':
    print(f"[SETTINGS DEBUG] Loading .env from: {env_path}")
    print(f"[SETTINGS DEBUG] .env exists: {env_path.exists()}")

load_dotenv(dotenv_path=env_path, override=True)  # Force override shell env vars

# Verify GEMINI_API_KEYS loaded
gemini_keys = os.getenv('GEMINI_API_KEYS', '')
if os.getenv('SETTINGS_PRINT', 'False') == 'True':
    print(f"[SETTINGS DEBUG] GEMINI_API_KEYS length: {len(gemini_keys)}")
    print(f"[SETTINGS DEBUG] Number of keys: {len([k for k in gemini_keys.split(',') if k.strip()])}")

DEFAULT_CHARSET = 'utf-8'

# Quick-start development settings - unsuitable for production
# See https://docs.djangoproject.com/en/4.1/howto/deployment/checklist/

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = os.environ.get('SECRET_KEY')

# Logeion (api.logeion.org) public API key - extracted from Logeion's own JS
LOGEION_KEY = os.environ.get('LOGEION_KEY', '')

# Coinbase Advanced Trade API (CDP)
COINBASE_API_KEY_NAME = os.environ.get('COINBASE_API_KEY_NAME')
COINBASE_API_PRIVATE_KEY = os.environ.get('COINBASE_API_PRIVATE_KEY')

# PayPal API (for donation tracking)
PAYPAL_CLIENT_ID = os.environ.get('PAYPAL_CLIENT_ID', '')
PAYPAL_CLIENT_SECRET = os.environ.get('PAYPAL_CLIENT_SECRET', '')

# Who translates chapters, paraphrases and titles into the site languages:
#   'agent'  -> nothing calls the Gemini API; requests wait in the queue for an agent
#               working through the WordPress rbt/ abilities (search/views/agent_api.py).
#   'gemini' -> the background worker and the on-demand paths call Gemini as before.
TRANSLATION_BACKEND = os.environ.get('TRANSLATION_BACKEND', 'agent').strip().lower()
# Which reader chapters agents may take: 'nt' (default) holds Old Testament chapters back until
# their own translation prompt exists (the installed prompt is tuned to the New Testament);
# 'all' offers every book.
AGENT_CHAPTER_SCOPE = os.environ.get('AGENT_CHAPTER_SCOPE', 'nt').strip().lower()

# SHA-256 hex digests of the bearer tokens accepted by the private agent API
# (/api/agent/, called server-side by the WordPress rbt/ abilities). Comma-separated, so a
# token can be rotated without downtime. Only digests are configured, never tokens.
# Empty = the agent API is switched off.
RBT_AGENT_TOKEN_SHA256 = [
    h.strip().lower() for h in os.environ.get('RBT_AGENT_TOKEN_SHA256', '').split(',') if h.strip()
]

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = os.environ.get('DEBUG', 'False') == 'True'
ENABLE_VERBOSE_DEBUG = os.environ.get('ENABLE_VERBOSE_DEBUG', 'False') == 'True'

ALLOWED_HOSTS = ["*"]

SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')

CSRF_COOKIE_SECURE = True
SESSION_COOKIE_SECURE = True

# No SECURE_SSL_REDIRECT or HSTS here: Northflank's edge terminates TLS, already sends
# Strict-Transport-Security, and its health checks may arrive over plain HTTP.

CSRF_TRUSTED_ORIGINS = ['https://mzg2o4p8.up.railway.app', 'https://rbtproject.up.railway.app', 'https://www.realbible.tech', 'https://read.realbible.tech', 'https://realbible.tech', 'http://rbt.realbible.tech', 'http://localhost', 'http://127.0.0.1']

# CORS Settings - Allow WordPress frontend to make API requests
CORS_ALLOWED_ORIGINS = [
    'https://www.realbible.tech',
    'https://realbible.tech',
    'https://read.realbible.tech',
    'http://127.0.0.1:8000',
    'http://localhost:8000',
]
CORS_ALLOW_CREDENTIALS = True

CORS_ALLOW_HEADERS = [
    'accept',
    'accept-encoding',
    'authorization',
    'content-type',
    'dnt',
    'origin',
    'user-agent',
    'x-csrftoken',
    'x-requested-with',
]

CORS_ALLOW_METHODS = [
    'DELETE',
    'GET',
    'OPTIONS',
    'PATCH',
    'POST',
    'PUT',
]

# Must be absolute. A relative value resolved against whatever path the user hit,
# so @login_required on e.g. /edit_footnote/ redirected to /edit_footnote/accounts/login/
# -- a route that does not exist, producing 404s that Google indexed.
LOGIN_URL = '/accounts/login/'

# Logging in without a ?next= landed on Django's default /accounts/profile/, which this
# project has no route for, so a successful login showed a 404.
LOGIN_REDIRECT_URL = '/'
LOGOUT_REDIRECT_URL = '/'

# Increase field limits for bulk editing forms (e.g., find_and_replace)
DATA_UPLOAD_MAX_NUMBER_FIELDS = 10000  # Default is 1000
DATA_UPLOAD_MAX_MEMORY_SIZE = 10485760  # 10MB (default is 2.5MB)

# Application definition

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.sitemaps',
    'corsheaders',
    'search',
    'translate',
    'lexicon',
    'outreach',
    'rest_framework',
]

REST_FRAMEWORK = {
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.AllowAny',
    ],
}

MIDDLEWARE = [
    'corsheaders.middleware.CorsMiddleware',
    'hebrewtool.middleware.AjaxExceptionMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'hebrewtool.middleware.BotFilterMiddleware',  # Block bad bots early
    'hebrewtool.middleware.VisitorTrackingMiddleware', # Track visitor locations
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'hebrewtool.middleware.RateLimitMiddleware',  # Run after authentication so logged-in users can be exempted
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'hebrewtool.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'search.context_processors.seo_context',
            ],
        },
    },
]

WSGI_APPLICATION = 'hebrewtool.wsgi.application'


# Database
# https://docs.djangoproject.com/en/4.1/ref/settings/#databases


_db_config = dj_database_url.config(
    default=os.environ.get('DATABASE_URL'),
    conn_max_age=60,  # Reuse connections for 60s to avoid per-request SSL handshake overhead
    conn_health_checks=True
)
# Set statement/lock timeouts at connection-creation time rather than per-query.
# This eliminates 2 extra round-trips per DB call (critical for high-latency connections).
if _db_config:
    _db_opts = _db_config.setdefault('OPTIONS', {})
    if 'options' not in _db_opts:
        _db_opts['options'] = '-c statement_timeout=30000 -c lock_timeout=10000'

DATABASES = {'default': _db_config}

# Cache configuration - use database cache for rate limiting persistence
CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.db.DatabaseCache',
        'LOCATION': 'django_cache_table',
        'OPTIONS': {
            # Raised from 10000 originally: the Hebrew lexicon alone can cache one
            # entry per Strong's number (~8.7k) as word pages get visited/crawled,
            # which was close enough to the old cap to start culling unrelated site
            # caches (verse/chapter renders, rate limiting) once lexicon traffic
            # ramped up.
            #
            # Lowered from 30000 after that cap took production down on 2026-09-07:
            # this one table mixes tiny lexicon entries with chapter render payloads
            # averaging ~148 KB, and Django's DB cache culls by ROW COUNT, never by
            # bytes. 30000 x 148 KB grew django_cache_table to 4.4 GB -- 85% of the
            # database -- and filled the volume, which crash-looped Postgres
            # (PANIC: could not fsync pg_wal: No space left on device).
            #
            # 8000 still covers most of the lexicon while bounding the worst case to
            # roughly 1.2 GB. The proper fix is a separate cache alias for render
            # payloads so the two workloads stop sharing a row budget; see
            # CACHE_MAX_VALUE_BYTES in search/db_utils.py for the interim guard.
            'MAX_ENTRIES': 8000,
            'CULL_FREQUENCY': 4,  # When full, delete 1/4 of entries
        }
    },
    # Rate-limit request counters: one entry per IP per minute, pure churn. Kept in
    # process memory so a bot swarm's thousands of IPs don't flood the table above and
    # cull chapter renders out of it. Strikes and bans stay in 'default', so they are
    # shared between workers and survive gunicorn recycling them.
    'ratelimit': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        'LOCATION': 'ratelimit',
        'OPTIONS': {'MAX_ENTRIES': 20000, 'CULL_FREQUENCY': 4},
    },
}

# Request counters live per gunicorn worker (CACHES['ratelimit'] above), so each worker
# enforces its share of a limit. Keep in step with --workers in the Dockerfile.
RATE_LIMIT_PROCESSES = int(os.getenv('RATE_LIMIT_PROCESSES', '2'))

# How many X-Forwarded-For entries our own proxies append; see hebrewtool.middleware.client_ip.
# Northflank's edge appends exactly one: the address it accepted the connection from
# (probed 2026-10-31: a forged value stayed on the left, the real IP was appended on
# the right). 0 would trust the leftmost value, which clients can forge.
TRUSTED_PROXY_DEPTH = int(os.getenv('TRUSTED_PROXY_DEPTH', '1'))

# Rate limiting configuration (override with env vars if needed)
# Defaults chosen to be more permissive than previous hardcoded values
RATE_LIMIT_VERSE_LIMIT = int(os.getenv('RATE_LIMIT_VERSE_LIMIT', '30'))
RATE_LIMIT_VERSE_WINDOW = int(os.getenv('RATE_LIMIT_VERSE_WINDOW', '60'))
RATE_LIMIT_VERSE_MAX_STRIKES = int(os.getenv('RATE_LIMIT_VERSE_MAX_STRIKES', '3'))
RATE_LIMIT_VERSE_BAN_DURATION = int(os.getenv('RATE_LIMIT_VERSE_BAN_DURATION', '1800'))  # seconds (30m)

RATE_LIMIT_CHAPTER_LIMIT = int(os.getenv('RATE_LIMIT_CHAPTER_LIMIT', '60'))
RATE_LIMIT_CHAPTER_WINDOW = int(os.getenv('RATE_LIMIT_CHAPTER_WINDOW', '60'))
RATE_LIMIT_CHAPTER_MAX_STRIKES = int(os.getenv('RATE_LIMIT_CHAPTER_MAX_STRIKES', '4'))
RATE_LIMIT_CHAPTER_BAN_DURATION = int(os.getenv('RATE_LIMIT_CHAPTER_BAN_DURATION', '1800'))  # seconds (30m)

RATE_LIMIT_API_LIMIT = int(os.getenv('RATE_LIMIT_API_LIMIT', '20'))
RATE_LIMIT_API_WINDOW = int(os.getenv('RATE_LIMIT_API_WINDOW', '60'))
RATE_LIMIT_API_MAX_STRIKES = int(os.getenv('RATE_LIMIT_API_MAX_STRIKES', '3'))
RATE_LIMIT_API_BAN_DURATION = int(os.getenv('RATE_LIMIT_API_BAN_DURATION', '3600'))  # seconds (1h)

RATE_LIMIT_GENERAL_LIMIT = int(os.getenv('RATE_LIMIT_GENERAL_LIMIT', '120'))
RATE_LIMIT_GENERAL_WINDOW = int(os.getenv('RATE_LIMIT_GENERAL_WINDOW', '60'))
RATE_LIMIT_GENERAL_MAX_STRIKES = int(os.getenv('RATE_LIMIT_GENERAL_MAX_STRIKES', '6'))
RATE_LIMIT_GENERAL_BAN_DURATION = int(os.getenv('RATE_LIMIT_GENERAL_BAN_DURATION', '300'))  # seconds (5m)

RATE_LIMIT_LOGIN_LIMIT = int(os.getenv('RATE_LIMIT_LOGIN_LIMIT', '10'))
RATE_LIMIT_LOGIN_WINDOW = int(os.getenv('RATE_LIMIT_LOGIN_WINDOW', '60'))
RATE_LIMIT_LOGIN_MAX_STRIKES = int(os.getenv('RATE_LIMIT_LOGIN_MAX_STRIKES', '3'))
RATE_LIMIT_LOGIN_BAN_DURATION = int(os.getenv('RATE_LIMIT_LOGIN_BAN_DURATION', '3600'))  # seconds (1h)



# Password validation
# https://docs.djangoproject.com/en/4.1/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]

AUTHENTICATION_BACKENDS = [
    'django.contrib.auth.backends.ModelBackend',  # This is the default backend
    # ... any additional authentication backends you might want to use ...
]


# Internationalization
# https://docs.djangoproject.com/en/4.1/topics/i18n/

LANGUAGE_CODE = 'en-us'

TIME_ZONE = 'UTC'

USE_I18N = True

USE_TZ = False


# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/4.1/howto/static-files/
STATIC_URL = '/static/'
STATIC_ROOT = os.path.join(BASE_DIR, "staticfiles")
STATICFILES_DIRS = [os.path.join(BASE_DIR, "static")]

STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'whitenoise.storage.CompressedStaticFilesStorage'},
}
WHITENOISE_USE_FINDERS = True

# Default primary key field type
# https://docs.djangoproject.com/en/4.1/ref/settings/#default-auto-field

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'


LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'standard': {
            'format': '%(asctime)s [%(levelname)s] %(name)s: %(message)s',
            'datefmt': '%Y-%m-%d %H:%M:%S',
        },
    },
    'handlers': {
        'mail_admins': {
            'level': 'ERROR',
            'class': 'django.utils.log.AdminEmailHandler',
        },
        'console': {
            'level': 'INFO',
            'class': 'logging.StreamHandler',
            'formatter': 'standard',
        },
        'file': {
            'level': 'ERROR',
            'class': 'logging.handlers.TimedRotatingFileHandler',
            'filename': 'RBT_error.log',
            'when': 'D',  # Rotate daily
            'interval': 1,  # Keep one backup
            'backupCount': 7,  # Keep up to 7 days of logs
            'formatter': 'standard',  # Use the 'standard' formatter
        },
        'file_info': {
            'level': 'INFO',
            'class': 'logging.handlers.TimedRotatingFileHandler',
            'filename': 'RBT_info.log',
            'when': 'D',
            'interval': 1,
            'backupCount': 7,
            'formatter': 'standard',
        },
    },
    'loggers': {
        'django': {
            'handlers': ['file'],
            'level': 'ERROR',
            'propagate': True,
        },
        'translate': {
            'handlers': ['file_info', 'file', 'console'],
            'level': 'INFO',
            'propagate': False,
        },
    },
}
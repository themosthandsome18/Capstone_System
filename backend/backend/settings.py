import os
from pathlib import Path

from decouple import Config, RepositoryEnv, UndefinedValueError, config as default_config
import dj_database_url
from django.core.exceptions import ImproperlyConfigured

from .database_safety import DATABASE_CONFIGURATION_ERROR, validate_database_access


BASE_DIR = Path(__file__).resolve().parent.parent

ENV_FILE = BASE_DIR / ".env"
if ENV_FILE.exists():
    config = Config(RepositoryEnv(str(ENV_FILE)))
else:
    config = default_config


def csv_config(name, default):
    return [
        value.strip()
        for value in config(name, default=default).split(",")
        if value.strip()
    ]


def bool_config(name, default=False):
    value = config(name, default=str(default))

    if isinstance(value, bool):
        return value

    normalized = str(value).strip().lower()
    if normalized in {
        "1",
        "true",
        "t",
        "yes",
        "y",
        "on",
        "debug",
        "dev",
        "development",
    }:
        return True
    if normalized in {
        "0",
        "false",
        "f",
        "no",
        "n",
        "off",
        "release",
        "prod",
        "production",
    }:
        return False

    raise ValueError(f"{name} must be a boolean-like value.")


# Core
SECRET_KEY = config("SECRET_KEY")

# HMAC key for establishment owners' tracking codes (set in the Render
# dashboard; never commit it). Without it the tracking-code endpoints answer
# 503, except under DEBUG, where SECRET_KEY stands in.
TRACKING_CODE_KEY = config("TRACKING_CODE_KEY", default="").strip()

# Fernet key(s) for the encrypted, reprintable copy of each tracking code
# (comma-separated; the first one encrypts, all of them decrypt). Separate from
# TRACKING_CODE_KEY and SECRET_KEY. Read only when a code is issued, printed or
# reset: without it the site starts normally, printing/reset answer 503 and the
# portal lookup (which uses the hash) keeps working.
TRACKING_CODE_ENCRYPTION_KEY = config("TRACKING_CODE_ENCRYPTION_KEY", default="").strip()

# Establishment Portal: per-requirement inspection notes are shown to owners only for
# inspections finalized at or after this moment (ISO 8601 datetime WITH a timezone).
# Unset, empty or invalid: the portal shows no notes. Staff views always show all notes.
PORTAL_REQUIREMENT_NOTES_FROM = config("PORTAL_REQUIREMENT_NOTES_FROM", default="").strip()

DEBUG = bool_config("DEBUG", default=False)

USE_SEED_DATA = bool_config("USE_SEED_DATA", default=False)

ALLOWED_HOSTS = csv_config(
    "ALLOWED_HOSTS",
    "127.0.0.1,localhost,testserver",
)


# Apps
DJANGO_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
]

THIRD_PARTY_APPS = [
    "corsheaders",
    "rest_framework",
    "rest_framework.authtoken",
    "storages",
]

LOCAL_APPS = [
    "api",
]

INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

MIDDLEWARE = [
    "django.middleware.gzip.GZipMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "backend.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "backend.wsgi.application"


# Database
DATABASE_URL = config("DATABASE_URL", default="").strip()
DB_ENGINE = config("DB_ENGINE", default="postgresql").strip().lower()

# Persistent connections only help a server that keeps its threads, like
# gunicorn in production. runserver (DEBUG) serves every request on a new
# thread, so a kept-alive connection is never reused and only holds a slot in
# the shared Supabase session pool until it expires.
CONN_MAX_AGE = 0 if DEBUG else 600

try:
    if DATABASE_URL:
        DATABASES = {
            "default": dj_database_url.parse(
                DATABASE_URL,
                conn_max_age=CONN_MAX_AGE,
                ssl_require=True,
            )
        }
    elif DB_ENGINE == "sqlite":
        DATABASES = {
            "default": {
                "ENGINE": "django.db.backends.sqlite3",
                "NAME": config("SQLITE_DB_PATH", default=str(BASE_DIR / "db.sqlite3")),
            }
        }
    elif DB_ENGINE == "postgresql":
        DATABASE_OPTIONS = {}
        DB_SSLMODE = config("DB_SSLMODE", default="")

        if DB_SSLMODE:
            DATABASE_OPTIONS["sslmode"] = DB_SSLMODE

        DATABASES = {
            "default": {
                "ENGINE": "django.db.backends.postgresql",
                "NAME": config("DB_NAME"),
                "USER": config("DB_USER"),
                "PASSWORD": config("DB_PASSWORD"),
                "HOST": config("DB_HOST", default="localhost"),
                "PORT": config("DB_PORT", default="5433"),
                "OPTIONS": DATABASE_OPTIONS,
                "CONN_MAX_AGE": CONN_MAX_AGE,
            }
        }
    else:
        raise ImproperlyConfigured(DATABASE_CONFIGURATION_ERROR)
except (ValueError, TypeError, UndefinedValueError):
    # Parser errors may contain fragments of a connection URL. Never echo them.
    raise ImproperlyConfigured(DATABASE_CONFIGURATION_ERROR) from None


# Test-run guard: the database configured above is the live Supabase instance
# (there is no separate development database). `manage.py test` and
# `testserver` would create and drop a test database on that host and use
# connections from its small pool, so both are forced onto an in-memory SQLite
# database, whatever .env says.
import sys  # noqa: E402

if sys.argv[1:2] in (["test"], ["testserver"]):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": ":memory:",
        }
    }


# A settings-level boundary also protects python -m django, WSGI/ASGI, and
# scripts using django.setup(). Never authorize Render through config/.env.
validate_database_access(DATABASES, os.environ)

# Production ingress trust has NOT been verified. Render credential login uses
# the approved temporary service-wide aggregate bucket, never forwarded IPs.
# login_source enforces this before consulting these local/direct settings.
LOGIN_LOCAL_TEST_MODE = False  # Never configurable via .env or process variables.
LOGIN_CLIENT_IP_MODE = (
    "direct" if os.environ.get("RENDER") != "true" and all(
        database["ENGINE"] == "django.db.backends.sqlite3" for database in DATABASES.values()
    ) else "unverified"
)


CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "capstone-local-cache",
    },
    # Rate-limit counters must be shared by every server process, so they are
    # kept in the database. The table is created by migration
    # 0037_create_throttle_cache_table (Render runs `migrate`, not build.sh).
    "throttle": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "api_throttle_cache",
    },
}


# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]


# Internationalization
LANGUAGE_CODE = "en-us"

TIME_ZONE = "Asia/Manila"

USE_I18N = True

USE_TZ = True


# API / CORS
CORS_ALLOW_ALL_ORIGINS = bool_config("CORS_ALLOW_ALL_ORIGINS", default=False)

CORS_ALLOWED_ORIGINS = csv_config(
    "CORS_ALLOWED_ORIGINS",
    "http://localhost:3000,http://localhost:3001,"
    "http://127.0.0.1:3000,http://127.0.0.1:3001",
)

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "api.authentication.ExpiringTokenAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    # Render terminates TLS at one proxy that appends the client address to
    # X-Forwarded-For; trust exactly that one hop when identifying clients.
    # Only used by throttles (community reports and Establishment Portal lookups).
    "NUM_PROXIES": 1,
    "DEFAULT_THROTTLE_RATES": {
        "community_report_contact": "5/day",
        "community_report_ip": "20/hour",
        "owner_status_ip": "20/hour",
        "pass_status_ip": "30/hour",
        "feedback_reply_ip": "30/hour",
        "review_visit_ip": "10/hour",
    },
}


# Static files (CSS, JavaScript, Images)
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# Cloud Storage (Supabase S3-Compatible Storage)
USE_S3_STORAGE = config("USE_S3_STORAGE", default=False, cast=bool)
AWS_ACCESS_KEY_ID = config("AWS_ACCESS_KEY_ID", default="")
AWS_SECRET_ACCESS_KEY = config("AWS_SECRET_ACCESS_KEY", default="")
AWS_STORAGE_BUCKET_NAME = config("AWS_STORAGE_BUCKET_NAME", default="media")
AWS_S3_ENDPOINT_URL = config("AWS_S3_ENDPOINT_URL", default="")
AWS_S3_REGION_NAME = config("AWS_S3_REGION_NAME", default="ap-southeast-1")


def _get_supabase_s3_custom_domain():
    explicit_domain = config("AWS_S3_CUSTOM_DOMAIN", default="").strip()
    if explicit_domain:
        return explicit_domain

    ref = config("SUPABASE_PROJECT_REF", default="").strip()
    if not ref and AWS_S3_ENDPOINT_URL:
        import re
        match = re.search(r"https?://([^/]+)/storage/v1/s3", AWS_S3_ENDPOINT_URL)
        if match:
            ref = match.group(1).split(".")[0]
    if not ref:
        db_user = config("DB_USER", default="")
        if "postgres." in db_user:
            ref = db_user.split("postgres.")[1].strip()

    if ref:
        return f"{ref}.supabase.co/storage/v1/object/public/{AWS_STORAGE_BUCKET_NAME}"
    return ""


AWS_S3_CUSTOM_DOMAIN = (
    _get_supabase_s3_custom_domain()
    if (not DEBUG or USE_S3_STORAGE)
    else config("AWS_S3_CUSTOM_DOMAIN", default="")
)
AWS_DEFAULT_ACL = None
AWS_QUERYSTRING_AUTH = config("AWS_QUERYSTRING_AUTH", default=False, cast=bool)
AWS_S3_FILE_OVERWRITE = False

if USE_S3_STORAGE and AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY:
    STORAGES = {
        "default": {
            "BACKEND": "storages.backends.s3.S3Storage",
        },
        "staticfiles": {
            "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
        },
    }
else:
    STORAGES = {
        "default": {
            "BACKEND": "django.core.files.storage.FileSystemStorage",
        },
        "staticfiles": {
            "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
        },
    }

# Media files (Uploads)
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Separate opt-in read-only foundation. Never inherits public-media credentials,
# URL settings or filesystem fallback. Private bucket status is owner-attested.
SANITATION_PRIVATE_PHOTOS = {
    "enabled": config("SANITATION_PRIVATE_PHOTOS_ENABLED", default=False, cast=bool),
    "private_bucket_confirmed": config("SANITATION_PRIVATE_PHOTOS_BUCKET_CONFIRMED_PRIVATE", default=False, cast=bool),
    "endpoint_url": config("SANITATION_PRIVATE_PHOTOS_ENDPOINT", default=""),
    "bucket": config("SANITATION_PRIVATE_PHOTOS_BUCKET", default=""),
    "region": config("SANITATION_PRIVATE_PHOTOS_REGION", default=""),
    "access_key": config("SANITATION_PRIVATE_PHOTOS_ACCESS_KEY", default=""),
    "secret_key": config("SANITATION_PRIVATE_PHOTOS_SECRET_KEY", default=""),
}

# Independent of public-media S3 settings. Native operations remain opt-in.
from .photo_settings import native_photo_settings
globals().update(native_photo_settings(config))

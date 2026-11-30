"""Configuration centrale Django pour la plateforme de facturation AGL Benin."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None

if load_dotenv is not None:
    for candidate in (
        BASE_DIR / ".env",
        BASE_DIR.parent / "repo_facture" / ".env",
        BASE_DIR.parent / ".env",
    ):
        if candidate.exists():
            load_dotenv(dotenv_path=candidate, override=False)
            break

APP_ENV = (os.environ.get("APP_ENV") or os.environ.get("DGI_ENV") or "dev").lower().strip()
IS_PROD = APP_ENV in ("prod", "production")

_DEFAULT_DEV_SECRET_KEY = "dev-insecure-change-me-in-production-agl-benin-facturation"
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", _DEFAULT_DEV_SECRET_KEY)
if IS_PROD and (not SECRET_KEY or SECRET_KEY == _DEFAULT_DEV_SECRET_KEY):
    raise RuntimeError(
        "DJANGO_SECRET_KEY doit etre defini avec une valeur securisee en production."
    )

DEBUG = os.environ.get("DJANGO_DEBUG", "false" if IS_PROD else "true").lower() == "true"

ALLOWED_HOSTS = [
    h.strip()
    for h in os.environ.get("ALLOWED_HOSTS", "127.0.0.1,localhost,testserver").split(",")
    if h.strip()
]

AUTH_USER_MODEL = "core.Utilisateur"
LOGIN_URL = "/login"
LOGIN_REDIRECT_URL = "/factures/importer"
LOGOUT_REDIRECT_URL = "/login"

# Requis pour compatibilite stricte avec les appels POST sans slash final du client React
APPEND_SLASH = False

INSTALLED_APPS = [
    "daphne",
    "channels",
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "corsheaders",
    "rest_framework",
    "apps.core",
    "apps.invoices",
    "apps.mecef",
    "apps.excel_parser",
    "apps.pdf_service",
    "apps.web_ui",
]

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

# Durcissement securite HTTP (actif par defaut en production)
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SESSION_COOKIE_HTTPONLY = True
SECURE_SSL_REDIRECT = os.environ.get(
    "SECURE_SSL_REDIRECT", "true" if IS_PROD else "false"
).lower() == "true"
SESSION_COOKIE_SECURE = os.environ.get(
    "SESSION_COOKIE_SECURE", "true" if IS_PROD else "false"
).lower() == "true"
CSRF_COOKIE_SECURE = os.environ.get(
    "CSRF_COOKIE_SECURE", "true" if IS_PROD else "false"
).lower() == "true"
SECURE_HSTS_SECONDS = int(
    os.environ.get("SECURE_HSTS_SECONDS", "31536000" if IS_PROD else "0")
)
SECURE_HSTS_INCLUDE_SUBDOMAINS = IS_PROD
SECURE_HSTS_PRELOAD = IS_PROD

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.core.context_processors.system_context",
            ]
        },
    }
]

# Configuration de la base de données (PostgreSQL cible DSI / SQLite fallback dev)
try:
    import dj_database_url
except ImportError:
    dj_database_url = None

DATABASE_URL = os.environ.get("DATABASE_URL")
POSTGRES_DB = os.environ.get("POSTGRES_DB") or os.environ.get("DB_NAME")

if DATABASE_URL and dj_database_url:
    DATABASES = {
        "default": dj_database_url.config(
            default=DATABASE_URL,
            conn_max_age=600,
            conn_health_checks=True,
        )
    }
elif POSTGRES_DB:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": POSTGRES_DB,
            "USER": os.environ.get("POSTGRES_USER", os.environ.get("DB_USER", "postgres")),
            "PASSWORD": os.environ.get("POSTGRES_PASSWORD", os.environ.get("DB_PASSWORD", "")),
            "HOST": os.environ.get("POSTGRES_HOST", os.environ.get("DB_HOST", "localhost")),
            "PORT": os.environ.get("POSTGRES_PORT", os.environ.get("DB_PORT", "5432")),
            "CONN_MAX_AGE": 600,
            "CONN_HEALTH_CHECKS": True,
        }
    }
else:
    DB_PATH = os.environ.get("DB_PATH", str(BASE_DIR / "db.sqlite3"))
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": DB_PATH,
        }
    }

from django.db.backends.signals import connection_created
from django.dispatch import receiver


@receiver(connection_created)
def _configure_sqlite_pragmas(sender: Any, connection: Any, **kwargs: Any) -> None:
    """Active le mode WAL et les clés étrangères si SQLite est utilisé en secours local."""
    if connection.vendor == "sqlite":
        with connection.cursor() as cursor:
            cursor.execute("PRAGMA journal_mode = WAL;")
            cursor.execute("PRAGMA foreign_keys = ON;")


CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "agl-facturation-cache",
    }
}

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "UNAUTHENTICATED_USER": None,
}

CORS_ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get(
        "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
    ).split(",")
    if origin.strip()
]
CORS_ALLOW_ALL_ORIGINS = False

from corsheaders.defaults import default_headers

CORS_ALLOW_HEADERS = list(default_headers) + ["x-unlock-code"]

LANGUAGE_CODE = "fr-fr"
TIME_ZONE = "Africa/Porto-Novo"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

DATA_UPLOAD_MAX_MEMORY_SIZE = 32 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 32 * 1024 * 1024

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Configuration SMTP / Notifications DSI
EMAIL_BACKEND = os.environ.get(
    "EMAIL_BACKEND", "django.core.mail.backends.smtp.EmailBackend"
)
EMAIL_HOST = os.environ.get("SMTP_HOST", os.environ.get("EMAIL_HOST", "localhost"))
EMAIL_PORT = int(os.environ.get("SMTP_PORT", os.environ.get("EMAIL_PORT", 587)))
EMAIL_HOST_USER = os.environ.get("SMTP_USER", os.environ.get("EMAIL_HOST_USER", ""))
EMAIL_HOST_PASSWORD = os.environ.get("SMTP_PASSWORD", os.environ.get("EMAIL_HOST_PASSWORD", ""))
EMAIL_USE_TLS = os.environ.get("SMTP_USE_TLS", os.environ.get("EMAIL_USE_TLS", "True")).lower() in ("true", "1", "yes")
EMAIL_USE_SSL = os.environ.get("SMTP_USE_SSL", "False").lower() in ("true", "1", "yes")
DEFAULT_FROM_EMAIL = os.environ.get(
    "SMTP_FROM_EMAIL", os.environ.get("DEFAULT_FROM_EMAIL", "facturation-dgi@bj.aglgroup.com")
)
SERVER_EMAIL = DEFAULT_FROM_EMAIL

RECAP_TEMPLATE_PATH = os.environ.get(
    "RECAP_TEMPLATE_PATH",
    str(BASE_DIR / "recap.xlsx") if (BASE_DIR / "recap.xlsx").exists() else str(BASE_DIR.parent / "repo_facture" / "recap.xlsx"),
)

# Configuration Django Channels & Couche de communication WebSockets
REDIS_URL = os.environ.get("REDIS_URL")
if REDIS_URL:
    CHANNEL_LAYERS = {
        "default": {
            "BACKEND": "channels_redis.core.RedisChannelLayer",
            "CONFIG": {
                "hosts": [REDIS_URL],
            },
        },
    }
else:
    CHANNEL_LAYERS = {
        "default": {
            "BACKEND": "channels.layers.InMemoryChannelLayer",
        },
    }

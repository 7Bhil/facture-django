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

SECRET_KEY = os.environ.get(
    "DJANGO_SECRET_KEY",
    "dev-insecure-change-me-in-production-agl-benin-facturation",
)

APP_ENV = (os.environ.get("APP_ENV") or os.environ.get("DGI_ENV") or "dev").lower().strip()
IS_PROD = APP_ENV in ("prod", "production")

DEBUG = os.environ.get("DJANGO_DEBUG", "false" if IS_PROD else "true").lower() == "true"

ALLOWED_HOSTS = [
    h.strip()
    for h in os.environ.get("ALLOWED_HOSTS", "127.0.0.1,localhost").split(",")
    if h.strip()
]

AUTH_USER_MODEL = "core.Utilisateur"
LOGIN_URL = "/login"
LOGIN_REDIRECT_URL = "/factures/importer"
LOGOUT_REDIRECT_URL = "/login"

# Requis pour compatibilite stricte avec les appels POST sans slash final du client React
APPEND_SLASH = False

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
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
]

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

DB_PATH = os.environ.get("DB_PATH", str(BASE_DIR / "db.sqlite3"))

DATABASES: dict[str, dict[str, Any]] = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": DB_PATH,
    }
}

from django.db.backends.signals import connection_created
from django.dispatch import receiver


@receiver(connection_created)
def _configure_sqlite_pragmas(sender: Any, connection: Any, **kwargs: Any) -> None:
    """Active le mode WAL et les cles etrangeres SQLite sur chaque connexion."""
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
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.AllowAny"],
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

RECAP_TEMPLATE_PATH = os.environ.get(
    "RECAP_TEMPLATE_PATH",
    str(BASE_DIR / "recap.xlsx") if (BASE_DIR / "recap.xlsx").exists() else str(BASE_DIR.parent / "repo_facture" / "recap.xlsx"),
)

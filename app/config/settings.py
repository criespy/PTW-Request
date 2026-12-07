"""
Pengaturan Django untuk Sistem Manajemen Permit — ExpertPath Indonesia.

Dibaca dari variabel lingkungan (.env di server, mode 600). Tidak ada rahasia
yang ditulis di berkas ini. Database bawaan adalah PostgreSQL baru
EXPERTPATH_PERMIT2WORK; database lama EXPERTPATH_HSE tidak dipakai di sini.
"""

import logging
import os
from pathlib import Path

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent


def _env_bool(nama, bawaan=False):
    return os.environ.get(nama, "1" if bawaan else "0").strip().lower() in (
        "1", "true", "ya", "yes",
    )


# ---------------------------------------------------------------- keamanan
SECRET_KEY = os.environ.get(
    "DJANGO_SECRET_KEY", "dev-only-insecure-ganti-di-produksi"
)
# Bawaan DEBUG mengikuti kunci: kunci dev bawaan berarti mode
# pengembangan; kunci asli berarti produksi (DEBUG mati).
DEBUG = _env_bool(
    "DJANGO_DEBUG", SECRET_KEY.startswith("dev-only")
)

if not DEBUG and SECRET_KEY.startswith("dev-only"):
    raise ValueError(
        "DJANGO_SECRET_KEY wajib diisi di produksi (lihat .env.example)."
    )

ALLOWED_HOSTS = [
    h.strip()
    for h in os.environ.get(
        "DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1"
    ).split(",")
    if h.strip()
]

# ---------------------------------------------------------------- aplikasi
# Catatan: django.contrib.admin TIDAK dipasang — Konsol Admin kustom ada di
# aplikasi `konsol`. Jangan aktifkan admin bawaan.
INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "data_master",
    "permohonan",
    "konsol",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                # Warna tema + nama perusahaan dari Pengaturan Sistem
                # (permohonan.tampilan) — dibaca tiap request, tanpa
                # redeploy saat diubah superuser.
                "permohonan.tampilan.prosesor_tampilan",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

# ---------------------------------------------------------------- database
# Bawaan: PostgreSQL 16, database baru EXPERTPATH_PERMIT2WORK.
# DB_ENGINE=sqlite hanya untuk cek cepat lokal — bukan default produksi.
DB_ENGINE = os.environ.get("DB_ENGINE", "postgresql").strip().lower()

if DB_ENGINE == "sqlite":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.environ.get("DB_NAME", "EXPERTPATH_PERMIT2WORK"),
            "USER": os.environ.get("DB_USER", "ptw"),
            "PASSWORD": os.environ.get("DB_PASSWORD", ""),
            "HOST": os.environ.get("DB_HOST", "db"),
            "PORT": os.environ.get("DB_PORT", "5432"),
        }
    }

# ---------------------------------------------------------------- kata sandi
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# ---------------------------------------------------------------- lokal
LANGUAGE_CODE = "id"
TIME_ZONE = "Asia/Jakarta"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# Unggahan logo perusahaan (Pengaturan Tampilan): satu berkas di
# MEDIA_ROOT/logo/. Dilayani view publik `logo-perusahaan` (bukan
# WhiteNoise — WhiteNoise hanya melayani staticfiles); direktori ini
# harus volume persisten di produksi (lihat docker-compose.yml).
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        # Tanpa manifest: tidak butuh collectstatic sebelum halaman
        # pertama dirender (tes, runserver). WhiteNoise tetap
        # mengompresi dan melayani berkas statis di produksi.
        "BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"
    },
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---------------------------------------------------------------- login
LOGIN_URL = "/masuk/"
LOGIN_REDIRECT_URL = "/konsol/"
LOGOUT_REDIRECT_URL = "/masuk/"

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# ---------------------------------------------------------------- email
# Bawaan pengembangan: tampilkan email di konsol. Di produksi isi EMAIL_HOST.
if os.environ.get("EMAIL_HOST"):
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_HOST = os.environ["EMAIL_HOST"]
    EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
    EMAIL_USE_TLS = _env_bool("EMAIL_USE_TLS", True)
    EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
    EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
    DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "")
else:
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"

# ---------------------------------------------------------------- LDAP
# Disiapkan sekarang, diaktifkan kemudian (v1.1). Selama LDAP_AKTIF=false,
# semua login lokal dan tidak ada sinkronisasi yang berjalan.
LDAP_AKTIF = _env_bool("LDAP_AKTIF", False)
AUTHENTICATION_BACKENDS = ["django.contrib.auth.backends.ModelBackend"]
if LDAP_AKTIF:
    try:
        import django_auth_ldap  # noqa: F401

        from django_auth_ldap.config import LDAPSearch

        AUTHENTICATION_BACKENDS.append(
            "django_auth_ldap.backend.LDAPBackend"
        )
        AUTH_LDAP_SERVER_URI = os.environ.get("LDAP_SERVER_URL", "")
        AUTH_LDAP_BIND_DN = os.environ.get("LDAP_BIND_DN", "")
        AUTH_LDAP_BIND_PASSWORD = os.environ.get("LDAP_BIND_PASSWORD", "")
        AUTH_LDAP_USER_SEARCH = LDAPSearch(
            os.environ.get("LDAP_BASE_DN", ""),
            3,  # ldap.SCOPE_SUBTREE
            "(mail=%(user)s)",
        )
        AUTH_LDAP_USER_ATTR_MAP = {
            "first_name": "givenName",
            "last_name": "sn",
            "email": "mail",
        }
        AUTH_LDAP_ALWAYS_UPDATE_USER = False
        logger.warning(
            "LDAP aktif — pastikan django-auth-ldap terpasang "
            "(requirements-ldap.txt)."
        )
    except ImportError:
        logger.warning(
            "LDAP_AKTIF=true tetapi django-auth-ldap tidak terpasang; "
            "login tetap lokal."
        )

# ---------------------------------------------------------------- log
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {
        "console": {"class": "logging.StreamHandler"},
    },
    "root": {"handlers": ["console"], "level": "INFO"},
}

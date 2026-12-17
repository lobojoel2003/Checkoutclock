"""Django settings. Everything a library would change is read from ``CHECKOUTCLOCK_*`` variables."""

from __future__ import annotations

import os
from pathlib import Path

import dj_database_url

from checkoutclock.conf import env_bool, env_float, env_int, env_list

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("CHECKOUTCLOCK_DATA_DIR", Path.cwd() / "data"))

DEBUG = env_bool("CHECKOUTCLOCK_DEBUG", False)

#: The fallback key only exists so `checkoutclock` runs out of the box for a trial.
#: `checkoutclock check --deploy` fails while it is in use (see checkoutclock.checks).
INSECURE_DEFAULT_SECRET_KEY = "django-insecure-checkoutclock-local-trial-only"  # noqa: S105
SECRET_KEY = os.environ.get("CHECKOUTCLOCK_SECRET_KEY") or INSECURE_DEFAULT_SECRET_KEY

ALLOWED_HOSTS = env_list("CHECKOUTCLOCK_ALLOWED_HOSTS", ["localhost", "127.0.0.1", "[::1]"])
CSRF_TRUSTED_ORIGINS = env_list("CHECKOUTCLOCK_CSRF_TRUSTED_ORIGINS")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "whitenoise.runserver_nostatic",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "checkoutclock.apps.CheckoutclockConfig",
    "checkoutclock.catalog",
    "checkoutclock.selection",
    "checkoutclock.insights",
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

ROOT_URLCONF = "checkoutclock.urls"
WSGI_APPLICATION = "checkoutclock.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "checkoutclock.context_processors.app",
            ],
        },
    },
]

DATABASES = {
    "default": dj_database_url.config(
        env="CHECKOUTCLOCK_DATABASE_URL",
        default=f"sqlite:///{DATA_DIR / 'checkoutclock.sqlite3'}",
        conn_max_age=env_int("CHECKOUTCLOCK_DB_CONN_MAX_AGE", 60),
    )
}
if DATABASES["default"]["ENGINE"] == "django.db.backends.sqlite3":
    DATABASES["default"].setdefault("OPTIONS", {})
    DATABASES["default"]["OPTIONS"].update({"timeout": 20, "transaction_mode": "IMMEDIATE"})

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "insights:dashboard"
LOGOUT_REDIRECT_URL = "login"

LANGUAGE_CODE = os.environ.get("CHECKOUTCLOCK_LANGUAGE_CODE", "en-us")
TIME_ZONE = os.environ.get("CHECKOUTCLOCK_TIME_ZONE", "UTC")
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = Path(os.environ.get("CHECKOUTCLOCK_STATIC_ROOT", DATA_DIR / "static"))
#: The Docker image runs collectstatic and sets this, for hashed, compressed, cacheable files.
#: Without it (pip install, tests) WhiteNoise serves the files straight from the package.
STATIC_MANIFEST = env_bool("CHECKOUTCLOCK_STATIC_MANIFEST", False)
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"
        if STATIC_MANIFEST
        else "django.contrib.staticfiles.storage.StaticFilesStorage"
    },
}
WHITENOISE_USE_FINDERS = not STATIC_MANIFEST

DATA_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024
#: Largest vendor report accepted by the upload form, in megabytes.
CHECKOUTCLOCK_MAX_UPLOAD_MB = env_int("CHECKOUTCLOCK_MAX_UPLOAD_MB", 25)

# Security. Turn on CHECKOUTCLOCK_HTTPS when the app is served over TLS.
HTTPS = env_bool("CHECKOUTCLOCK_HTTPS", False)
SESSION_COOKIE_SECURE = HTTPS
CSRF_COOKIE_SECURE = HTTPS
SECURE_SSL_REDIRECT = env_bool("CHECKOUTCLOCK_SSL_REDIRECT", False)
SECURE_HSTS_SECONDS = env_int("CHECKOUTCLOCK_HSTS_SECONDS", 0)
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https") if env_bool("CHECKOUTCLOCK_BEHIND_PROXY") else None
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
SESSION_COOKIE_HTTPONLY = True

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
    "root": {"handlers": ["console"], "level": os.environ.get("CHECKOUTCLOCK_LOG_LEVEL", "INFO")},
    "loggers": {"django.db.backends": {"level": "WARNING"}},
}

#: Forecasting policy. Each value can be set with the environment variable in the comment.
CHECKOUTCLOCK = {
    # Days ahead a license must end within to enter the selection queue.
    "REVIEW_WINDOW_DAYS": env_int("CHECKOUTCLOCK_REVIEW_WINDOW_DAYS", 90),
    # Months covered by the renewal forecast.
    "FORECAST_MONTHS": env_int("CHECKOUTCLOCK_FORECAST_MONTHS", 12),
    # Checkout history used to measure circulation (snapshots older than this are ignored).
    "RATE_WINDOW_DAYS": env_int("CHECKOUTCLOCK_RATE_WINDOW_DAYS", 180),
    # A title circulating less than this per year is not worth a new metered license.
    "MIN_ANNUAL_CHECKOUTS": env_float("CHECKOUTCLOCK_MIN_ANNUAL_CHECKOUTS", 4),
    # Loan period, used to estimate how many checkouts one copy can serve in a year.
    "LOAN_DAYS": env_int("CHECKOUTCLOCK_LOAN_DAYS", 14),
    # Share of a copy's yearly capacity that counts as "busy".
    "TARGET_UTILIZATION": env_float("CHECKOUTCLOCK_TARGET_UTILIZATION", 0.75),
    # Holds per copy a library tolerates before buying more (holds ratio).
    "HOLDS_PER_COPY": env_int("CHECKOUTCLOCK_HOLDS_PER_COPY", 5),
    # An ended license that used less than this share of its checkouts is "underused".
    "UNDERUSED_SHARE": env_float("CHECKOUTCLOCK_UNDERUSED_SHARE", 0.25),
    # Currency shown when a license has none.
    "CURRENCY": os.environ.get("CHECKOUTCLOCK_CURRENCY", "USD"),
    # Name shown in the header.
    "LIBRARY_NAME": os.environ.get("CHECKOUTCLOCK_LIBRARY_NAME", ""),
}

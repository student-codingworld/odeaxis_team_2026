"""Base settings shared by every environment.

All secrets and environment-specific values are read from environment
variables (loaded from the `.env` file when present). Nothing sensitive is
ever hard-coded.
"""
from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent.parent

# --- Environment -----------------------------------------------------------
env = environ.Env()
env_file = BASE_DIR / ".env"
if env_file.exists():
    environ.Env.read_env(str(env_file))

# --- Core ------------------------------------------------------------------
SECRET_KEY = env("DJANGO_SECRET_KEY", default="")
DEBUG = False

ALLOWED_HOSTS: list[str] = env.list("DJANGO_ALLOWED_HOSTS", default=[])

CSRF_TRUSTED_ORIGINS: list[str] = env.list(
    "DJANGO_CSRF_TRUSTED_ORIGINS",
    default=[],
)

INSTALLED_APPS = [
    # Django
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # CodeAxis applications
    "core",
    "accounts",
    "students",
    "programs",
    "campaigns",
    "enrollments",
    "pricing",
    "projects",
    "examinations",
    "payments",
    "certificates",
    "notifications",
    "reports",
    "audit",
    "marketing",
    "ambassadors",
    "ai_tools",
    "team_announcements",
    "backup_management",
    "system_health",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "accounts.middleware.ForcePasswordChangeMiddleware",
]

ROOT_URLCONF = "config.urls"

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
                "django.template.context_processors.debug",
                "core.context_processors.now_processor",
                "core.context_processors.app_shell",
                "payments.context_processors.payment_settings",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

# --- PostgreSQL (the only database) ---------------------------------------
# Connection details come exclusively from environment variables. A full DSN
# (POSTGRES_URL) wins when provided; otherwise the individual values below
# are used. Credentials are never hard-coded.
if env("POSTGRES_URL", default=""):
    DATABASES = {"default": env.db("POSTGRES_URL")}
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": env("POSTGRES_DB", default="codeaxis"),
            "USER": env("POSTGRES_USER", default="codeaxis"),
            "PASSWORD": env("POSTGRES_PASSWORD", default=""),
            "HOST": env("POSTGRES_HOST", default="localhost"),
            "PORT": env("POSTGRES_PORT", default="5432"),
            "CONN_MAX_AGE": env.int("POSTGRES_CONN_MAX_AGE", default=60),
            "OPTIONS": {"connect_timeout": 10},
        }
    }

# --- Password validation ---------------------------------------------------
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# --- Internationalization --------------------------------------------------
LANGUAGE_CODE = "en-us"
TIME_ZONE = env("DJANGO_TIME_ZONE", default="Asia/Kolkata")
USE_I18N = True
USE_TZ = True

# --- Static and media files ------------------------------------------------
STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

# --- Default primary key ---------------------------------------------------
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Authentication --------------------------------------------------------
AUTH_USER_MODEL = "accounts.User"
AUTHENTICATION_BACKENDS = ["accounts.backends.AccountStatusBackend"]

LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "core:home"

# --- Login brute-force protection (Phase 14) -------------------------------
LOGIN_MAX_ATTEMPTS = env.int("LOGIN_MAX_ATTEMPTS", default=5)
LOGIN_MAX_IP_ATTEMPTS = env.int("LOGIN_MAX_IP_ATTEMPTS", default=20)
LOGIN_LOCKOUT_WINDOW_MINUTES = env.int("LOGIN_LOCKOUT_WINDOW_MINUTES", default=15)

# --- Backups (Phase 14) -----------------------------------------------------
# Every value comes from the environment; see BACKUPS.md for the runbook.
BACKUP_ENABLED = env.bool("BACKUP_ENABLED", default=True)
BACKUP_STAGING_DIR = Path(
    env("BACKUP_STAGING_DIR", default=str(BASE_DIR / "var" / "backups"))
)
BACKUP_UPLOAD_URL = env("BACKUP_UPLOAD_URL", default="")
BACKUP_UPLOAD_TOKEN = env("BACKUP_UPLOAD_TOKEN", default="")
BACKUP_ALLOW_INSECURE_UPLOAD = env.bool("BACKUP_ALLOW_INSECURE_UPLOAD", default=False)
BACKUP_DELETE_AFTER_UPLOAD = env.bool("BACKUP_DELETE_AFTER_UPLOAD", default=True)
BACKUP_DB_RETENTION_DAYS = env.int("BACKUP_DB_RETENTION_DAYS", default=14)
BACKUP_MEDIA_RETENTION_DAYS = env.int("BACKUP_MEDIA_RETENTION_DAYS", default=30)
BACKUP_TIMEOUT_SECONDS = env.int("BACKUP_TIMEOUT_SECONDS", default=3600)
BACKUP_SCHEDULE_TIME = env("BACKUP_SCHEDULE_TIME", default="02:00")
BACKUP_TIMEZONE = env("BACKUP_TIMEZONE", default="Asia/Kolkata")

# --- Backup & Recovery Management (backup_management app) -------------------
# Distinct CODEAXIS_BACKUP_* namespace so these never collide with the
# Phase-14 BACKUP_* settings above. Secrets are file/env references only;
# nothing sensitive is stored in the database or committed to the repo.
# See backup_management/DEPLOYMENT.md for the full runbook.
CODEAXIS_BACKUP_ENABLED = env.bool("CODEAXIS_BACKUP_ENABLED", default=True)
CODEAXIS_BACKUP_STORAGE_PATH = Path(
    env("CODEAXIS_BACKUP_STORAGE_PATH", default=str(BASE_DIR / "var" / "backup_management"))
)
CODEAXIS_BACKUP_TEMP_PATH = Path(
    env(
        "CODEAXIS_BACKUP_TEMP_PATH",
        default=str(BASE_DIR / "var" / "backup_management" / ".tmp"),
    )
)
CODEAXIS_BACKUP_TIMEZONE = env("CODEAXIS_BACKUP_TIMEZONE", default=TIME_ZONE)
# Encryption: enabled by default only when a key file is provided.
# In production, set CODEAXIS_BACKUP_ENCRYPTION_ENABLED=true together with
# CODEAXIS_BACKUP_ENCRYPTION_KEY_FILE. There is NO plaintext fallback when
# encryption is enabled but the key is missing - the backup fails instead.
CODEAXIS_BACKUP_ENCRYPTION_ENABLED = env.bool(
    "CODEAXIS_BACKUP_ENCRYPTION_ENABLED", default=False
)
CODEAXIS_BACKUP_ENCRYPTION_KEY_FILE = env("CODEAXIS_BACKUP_ENCRYPTION_KEY_FILE", default="")
CODEAXIS_BACKUP_ENCRYPTION_KEY_REFERENCE = env(
    "CODEAXIS_BACKUP_ENCRYPTION_KEY_REFERENCE", default="primary"
)
CODEAXIS_BACKUP_SFTP_ENABLED = env.bool("CODEAXIS_BACKUP_SFTP_ENABLED", default=True)
CODEAXIS_BACKUP_AGENT_INTERVAL = env.int("CODEAXIS_BACKUP_AGENT_INTERVAL", default=300)
CODEAXIS_BACKUP_DEVICE_HEARTBEAT_TIMEOUT = env.int(
    "CODEAXIS_BACKUP_DEVICE_HEARTBEAT_TIMEOUT", default=900
)
CODEAXIS_BACKUP_LOW_STORAGE_THRESHOLD = env.int(
    "CODEAXIS_BACKUP_LOW_STORAGE_THRESHOLD", default=10
)
CODEAXIS_BACKUP_PROCESS_TIMEOUT = env.int("CODEAXIS_BACKUP_PROCESS_TIMEOUT", default=3600)
CODEAXIS_BACKUP_MAX_RETRIES = env.int("CODEAXIS_BACKUP_MAX_RETRIES", default=5)
CODEAXIS_BACKUP_SCHEDULE_DAILY_TIME = env("CODEAXIS_BACKUP_SCHEDULE_DAILY_TIME", default="02:00")
# Weekday for the weekly backup (0=Monday .. 6=Sunday) and day of month
# (1-28) for the monthly backup - both evaluated in CODEAXIS_BACKUP_TIMEZONE.
CODEAXIS_BACKUP_SCHEDULE_WEEKLY_DAY = env.int("CODEAXIS_BACKUP_SCHEDULE_WEEKLY_DAY", default=0)
CODEAXIS_BACKUP_SCHEDULE_MONTHLY_DAY = env.int("CODEAXIS_BACKUP_SCHEDULE_MONTHLY_DAY", default=1)

# --- Google Drive backup destination (optional second destination) ----------
# OAuth 2.0 web-application credentials from the Google Cloud Console.
# The Google Drive section of the Backup & Recovery Manager stays
# "not configured" until all three values are provided; the existing
# backup system never depends on them. Never commit real values.
# See backup_management/GOOGLE_DRIVE.md for the setup walkthrough.
GOOGLE_DRIVE_CLIENT_ID = env("GOOGLE_DRIVE_CLIENT_ID", default="")
GOOGLE_DRIVE_CLIENT_SECRET = env("GOOGLE_DRIVE_CLIENT_SECRET", default="")
GOOGLE_DRIVE_REDIRECT_URI = env("GOOGLE_DRIVE_REDIRECT_URI", default="")
# Least-privilege Drive scope: files created by this app only.
GOOGLE_DRIVE_SCOPES = (
    "openid",
    "email",
    "https://www.googleapis.com/auth/drive.file",
)
# Chunk size for resumable uploads (must be a multiple of 256 KiB).
GOOGLE_DRIVE_UPLOAD_CHUNK_BYTES = env.int(
    "GOOGLE_DRIVE_UPLOAD_CHUNK_BYTES", default=8 * 1024 * 1024
)

LOGOUT_REDIRECT_URL = "core:home"

# --- Email -----------------------------------------------------------------
# Development uses the console backend; production overrides with SMTP.
EMAIL_BACKEND = env(
    "EMAIL_BACKEND", default="django.core.mail.backends.console.EmailBackend"
)
EMAIL_HOST = env("EMAIL_HOST", default="localhost")
EMAIL_PORT = env.int("EMAIL_PORT", default=587)
EMAIL_HOST_USER = env("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", default="")
EMAIL_USE_TLS = env.bool("EMAIL_USE_TLS", default=True)
EMAIL_TIMEOUT = env.int("EMAIL_TIMEOUT", default=10)
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="CodeAxis <noreply@localhost>")

# --- Payments ---------------------------------------------------------------
# Operator-configured payment instructions and QR image (shown to students
# on the payment pages and included in the payment-instructions email).
PAYMENT_INSTRUCTIONS = env(
    "PAYMENT_INSTRUCTIONS",
    default=(
        "Pay the final amount using the QR code or payment details below, "
        "then upload your payment proof from My payments. Verification is "
        "manual and usually completes within 1-2 working days."
    ),
)
PAYMENT_QR_IMAGE_URL = env("PAYMENT_QR_IMAGE_URL", default="")

# --- Certificates -----------------------------------------------------------
# Absolute site base used in verification URLs (QR codes + emails).
SITE_BASE_URL = env("SITE_BASE_URL", default="http://localhost:8000")

# --- AI Tools ---------------------------------------------------------------
# Guest resume scans are processed in memory; nothing is persisted.
# Upload size limit for public resume tools (bytes). Default 5 MB.
AI_TOOLS_UPLOAD_MAX_BYTES = env.int(
    "AI_TOOLS_UPLOAD_MAX_BYTES", default=5 * 1024 * 1024
)
# Public upload rate limit (scans per IP per hour) for the ATS checker.
AI_TOOLS_UPLOAD_RATE_LIMIT = env.int("AI_TOOLS_UPLOAD_RATE_LIMIT", default=10)
# Optional external AI provider for future enhanced analysis. When the
# provider is "none" or no key is configured every tool uses the built-in
# rules-based engines. Keys are never exposed to the browser.
AI_PROVIDER = env("AI_PROVIDER", default="none")
AI_API_KEY = env("AI_API_KEY", default="")
AI_MODEL = env("AI_MODEL", default="")

# --- Logging ---------------------------------------------------------------
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "verbose": {
            "format": "{levelname} {asctime} {module} {message}",
            "style": "{",
        },
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "verbose"},
    },
    "root": {"handlers": ["console"], "level": env("DJANGO_LOG_LEVEL", default="INFO")},
    "loggers": {
        "django": {"handlers": ["console"], "level": env("DJANGO_LOG_LEVEL", default="INFO"), "propagate": False},
    },
}

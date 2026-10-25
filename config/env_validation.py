"""Fail-fast production environment validation (Phase 14).

``validate_production_env`` inspects a settings module (or any object
exposing the settings attributes) and returns a list of human-readable
problems. Messages only ever name the environment variable involved -
never its value - so secrets cannot leak into logs or error pages.
"""
from django.core.exceptions import ImproperlyConfigured

MIN_SECRET_LENGTH = 32
INSECURE_KEY_MARKERS = ("insecure", "change-me", "changeme", "django-insecure")


def _get(settings_obj, name, default=None):
    """Read a setting from a module-like object or a plain mapping."""
    if isinstance(settings_obj, dict):
        return settings_obj.get(name, default)
    return getattr(settings_obj, name, default)


def _problems_for_secret(secret: str) -> list[str]:
    problems = []
    if not secret:
        problems.append("DJANGO_SECRET_KEY is not set.")
    elif len(secret) < MIN_SECRET_LENGTH:
        problems.append(
            "DJANGO_SECRET_KEY is shorter than "
            f"{MIN_SECRET_LENGTH} characters."
        )
    lowered = secret.lower()
    if any(marker in lowered for marker in INSECURE_KEY_MARKERS):
        problems.append(
            "DJANGO_SECRET_KEY contains an insecure placeholder marker."
        )
    return problems


def validate_production_env(settings_obj) -> list[str]:
    """Return every configuration problem found (empty list = healthy)."""
    problems: list[str] = []

    problems.extend(_problems_for_secret(_get(settings_obj, "SECRET_KEY", "")))

    if _get(settings_obj, "DEBUG", False):
        problems.append("DEBUG must be False in production (DJANGO_DEBUG unset/false).")

    hosts = list(_get(settings_obj, "ALLOWED_HOSTS", []) or [])
    if not hosts:
        problems.append("DJANGO_ALLOWED_HOSTS is empty.")
    elif "*" in hosts:
        problems.append("DJANGO_ALLOWED_HOSTS must not contain '*' in production.")

    databases = _get(settings_obj, "DATABASES", {}) or {}
    default_db = databases.get("default", {})
    if default_db.get("ENGINE", "") != "django.db.backends.postgresql":
        problems.append("DATABASES.default must use the PostgreSQL engine.")
    if not default_db.get("NAME"):
        problems.append("POSTGRES_DB is not set.")
    if not default_db.get("USER"):
        problems.append("POSTGRES_USER is not set.")
    if not default_db.get("PASSWORD"):
        problems.append("POSTGRES_PASSWORD is not set for production.")

    if not _get(settings_obj, "EMAIL_HOST", ""):
        problems.append("EMAIL_HOST is not set for production email delivery.")

    for origin in _get(settings_obj, "CSRF_TRUSTED_ORIGINS", []) or []:
        if not str(origin).startswith("https://"):
            problems.append(
                "DJANGO_CSRF_TRUSTED_ORIGINS entries must use https://."
            )
            break

    upload_url = _get(settings_obj, "BACKUP_UPLOAD_URL", "") or ""
    if upload_url and not upload_url.startswith("https://"):
        if not _get(settings_obj, "BACKUP_ALLOW_INSECURE_UPLOAD", False):
            problems.append(
                "BACKUP_UPLOAD_URL must use https:// "
                "(set BACKUP_ALLOW_INSECURE_UPLOAD=true only for trusted networks)."
            )

    for name, default in (
        ("LOGIN_MAX_ATTEMPTS", 5),
        ("LOGIN_MAX_IP_ATTEMPTS", 20),
        ("LOGIN_LOCKOUT_WINDOW_MINUTES", 15),
    ):
        value = _get(settings_obj, name, default)
        if not isinstance(value, int) or value < 1:
            problems.append(f"{name} must be a positive integer.")

    return problems


def assert_production_env(settings_obj) -> None:
    """Raise ``ImproperlyConfigured`` listing every problem at once."""
    problems = validate_production_env(settings_obj)
    if problems:
        bullets = "\n".join(f" - {problem}" for problem in problems)
        raise ImproperlyConfigured(
            "Production environment validation failed:\n" + bullets
        )

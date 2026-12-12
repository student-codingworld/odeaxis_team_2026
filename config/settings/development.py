"""Development settings.

Activated by default via `manage.py` (DJANGO_SETTINGS_MODULE defaults to
`config.settings.development`). Reads the same environment variables as
production so behaviour stays consistent.
"""
from .base import *  # noqa: F401,F403
from .base import ALLOWED_HOSTS, SECRET_KEY, env

DEBUG = env.bool("DJANGO_DEBUG", default=True)

if not SECRET_KEY:
    # Development-only fallback; production refuses to start without a key.
    SECRET_KEY = "insecure-development-only-key-do-not-use-in-production"

if not ALLOWED_HOSTS:
ALLOWED_HOSTS = [
    'odeaxis-team-2026-1.onrender.com',
    'localhost',
    '127.0.0.1',
]

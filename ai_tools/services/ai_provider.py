"""Optional external AI provider interface.

Disabled by default (``AI_PROVIDER=none``). Every tool works without an
API key using the rules-based engines. When a provider is enabled the
interface is explicit, time-boxed and replaceable; resume text is never
sent unless the user has consented and a key is configured.

Provider-specific modules can be added later (for example
``anthropic``) by registering them in ``PROVIDERS`` - the rest of the
application only depends on this interface.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

from django.conf import settings


class AIProviderError(Exception):
    """Provider failed or is unavailable; callers fall back to rules."""


@dataclass
class AIProviderResult:
    text: str
    provider: str
    model: str


def provider_enabled() -> bool:
    name = (getattr(settings, "AI_PROVIDER", None) or "none").strip().lower()
    key = (getattr(settings, "AI_API_KEY", None) or "").strip()
    return name not in ("", "none") and bool(key)


def current_provider_name() -> str:
    if not provider_enabled():
        return "none"
    return (settings.AI_PROVIDER or "none").strip().lower()


def enhance_analysis(user_text: str, *, timeout: float = 15.0) -> AIProviderResult | None:
    """Optionally enhance an analysis with an external provider.

    Returns None whenever the provider is disabled, no key is set, the
    call fails or times out - callers always have a rules-based result.
    Resume text is only sent when the provider is explicitly enabled.
    """
    if not provider_enabled():
        return None
    # No concrete HTTP providers are wired yet; keep the seam ready and
    # safely inert so the suite never depends on a paid service.
    _ = (user_text, timeout, os.environ)
    return None

"""Presentation-only compatibility for the upstream Carolina templates."""
import datetime
import hashlib
import hmac
import json
import logging
import os
from pathlib import Path
from app.services.user_preferences import user_preferences_service

# Single stable secret for CSRF tokens; generated once and kept in-process.
# A restart invalidates all outstanding CSRF tokens (forms must reload), which
# is an acceptable trade-off for a single-server dashboard.
_CSRF_SECRET = os.urandom(32)

# Accent-of-the-day values the UI may pick (must match themes.css + portal.js).
DAILY_ACCENTS = {"raspberry", "gold", "rosa", "olive"}

CATALOG = json.loads((Path(__file__).parent / "portal_catalog.json").read_text())


def generate_csrf_token(session_cookie: str | None) -> str:
    """Return a per-session HMAC token suitable for a hidden CSRF field."""
    key = session_cookie or ""
    return hmac.new(_CSRF_SECRET, key.encode(), "sha256").hexdigest()


def verify_csrf_token(session_cookie: str | None, token: str | None) -> bool:
    """Compare a submitted token against the expected value in constant time."""
    if not token:
        return False
    expected = generate_csrf_token(session_cookie)
    return hmac.compare_digest(expected, token)

def asset_version(name):
    path = Path(__file__).parent.parent / "static" / name
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]

def locale_context(request):
    uid = getattr(request.state, "carolina_user_id", None)
    language = request.cookies.get("carolina_language", "es")
    theme = request.cookies.get("carolina_theme", "light")
    if uid is not None:
        try:
            prefs = user_preferences_service.get_preferences(uid)
            language = prefs.get("ui_language", prefs.get("language", "es"))
            theme = prefs.get("theme", "light")
        except Exception:
            logging.getLogger(__name__).exception("Could not load presentation preferences")
    language = language if language in {"es", "en"} else "es"
    theme = theme if theme in {"light", "dark", "system"} else "light"

    # Accent / language of the day: cookie-driven, asked once per calendar day.
    color = request.cookies.get("carolina_color", "raspberry")
    accent = color if color in DAILY_ACCENTS else "raspberry"
    daily_pref_due = (
        uid is not None
        and request.cookies.get("carolina_daily_pref") != datetime.date.today().isoformat()
    )

    def tr(key):
        return CATALOG.get(key, {}).get(language, key)
    path = request.url.path.rstrip("/")
    active = "inicio" if path == "/memory/carolina" else path.split("/")[-1]
    if "/memorias/" in path:
        active = "memorias"
    csrf_token = generate_csrf_token(request.cookies.get("memlord_session"))
    return {"language": language, "theme": theme, "tr": tr,
            "translations": {key: tr(key) for key in CATALOG},
            "authenticated": uid is not None, "active": active,
            "accent": accent, "daily_pref_due": daily_pref_due,
            "asset_version": asset_version,
            "csrf_token": csrf_token}

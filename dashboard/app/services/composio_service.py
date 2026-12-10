"""Composio SDK wrapper — lazy-initialised, singleton per process."""

from __future__ import annotations

import logging
from functools import lru_cache
from typing import Any

from app.config import settings

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def _client():
    """Return a configured Composio client, or None if credentials are missing."""
    api_key = settings.CAROLINA_COMPOSIO_API_KEY.get_secret_value()
    if not api_key or not settings.CAROLINA_COMPOSIO_ENABLED:
        return None
    try:
        from composio import Composio  # type: ignore[import]
        return Composio(api_key=api_key)
    except Exception as exc:
        logger.warning("Composio SDK init failed: %s", exc)
        return None


def is_configured() -> bool:
    return _client() is not None


def _user_id() -> str:
    return settings.CAROLINA_COMPOSIO_USER_ID or "carolina"


# ── Connected accounts ──────────────────────────────────────────────────────

GOOGLE_TOOLKITS = {"gmail", "googledrive", "google_calendar", "googlesheets",
                   "googledocs", "googlemeet", "googletasks", "googlesuper",
                   "googleslides", "google_analytics"}


def _toolkit_slug(item_dict: dict) -> str | None:
    """Extract toolkit slug from a connected account dict.

    The Composio SDK returns toolkit as an ItemToolkit object with a .slug
    attribute, not a plain string — so item.__dict__['toolkit'] is an object.
    """
    toolkit = item_dict.get("toolkit")
    if toolkit is None:
        return item_dict.get("app_name") or item_dict.get("toolkit_slug")
    if isinstance(toolkit, str):
        return toolkit
    # ItemToolkit object
    return getattr(toolkit, "slug", None) or str(toolkit)


def list_connections() -> list[dict[str, Any]]:
    """Return all connected accounts for the Carolina user."""
    c = _client()
    if not c:
        return []
    try:
        result = c.connected_accounts.list(user_ids=[_user_id()])
        items = getattr(result, "items", result) or []
        out = []
        for item in items:
            d = item if isinstance(item, dict) else item.__dict__
            out.append({
                "id": d.get("id"),
                "toolkit": _toolkit_slug(d),
                "status": d.get("status"),
                "created_at": str(d.get("created_at", "")),
            })
        return out
    except Exception as exc:
        logger.warning("list_connections failed: %s", exc)
        return []


def google_connections() -> list[dict[str, Any]]:
    """Return only Google-related connected accounts."""
    return [c for c in list_connections()
            if (c.get("toolkit") or "").lower() in GOOGLE_TOOLKITS]


# ── Authorization ───────────────────────────────────────────────────────────

def start_auth(toolkit: str, redirect_url: str | None = None) -> dict[str, Any]:
    """
    Start an OAuth flow for any toolkit (Instagram, YouTube, Google, etc.).
    Returns {"redirect_url": str, "connection_id": str} on success.
    """
    c = _client()
    if not c:
        raise RuntimeError("Composio not configured")
    try:
        session = c.create(user_id=_user_id(), manage_connections=True)
        # Default callback: back to Carolina's configuracion page
        callback = redirect_url or f"{settings.CAROLINA_PUBLIC_URL}/memory/carolina/configuracion"
        req = session.authorize(toolkit, callback_url=callback)
        return {
            "redirect_url": getattr(req, "redirect_url", None) or getattr(req, "redirectUrl", None),
            "connection_id": getattr(req, "id", None),
        }
    except Exception as exc:
        logger.error("start_auth(%s) failed: %s", toolkit, exc)
        raise


# Keep old name as alias for backwards compat
def start_google_auth(toolkit: str = "googlesuper", redirect_url: str | None = None) -> dict[str, Any]:
    return start_auth(toolkit=toolkit, redirect_url=redirect_url)


def connection_status(connection_id: str) -> dict[str, Any]:
    """Return the current status of a pending connection."""
    c = _client()
    if not c:
        raise RuntimeError("Composio not configured")
    try:
        item = c.connected_accounts.get(connection_id)
        d = item if isinstance(item, dict) else item.__dict__
        return {
            "id": d.get("id"),
            "toolkit": _toolkit_slug(d),
            "status": d.get("status"),
        }
    except Exception as exc:
        logger.error("connection_status failed: %s", exc)
        raise


# ── Tool execution ──────────────────────────────────────────────────────────

def execute_tool(tool: str, params: dict[str, Any]) -> dict[str, Any]:
    """Execute a Composio tool action on behalf of the Carolina user."""
    c = _client()
    if not c:
        raise RuntimeError("Composio not configured")
    try:
        session = c.create(user_id=_user_id())
        result = session.execute_tool(tool, params)
        return result if isinstance(result, dict) else {"result": str(result)}
    except Exception as exc:
        logger.error("execute_tool(%s) failed: %s", tool, exc)
        raise

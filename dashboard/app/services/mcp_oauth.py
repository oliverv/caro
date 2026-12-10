"""OAuth2 client for the Memlord MCP server.

The MCP endpoint (``MEMLORD_MCP_URL``) is an OAuth resource server per
RFC 8414/8707: it only accepts JWT bearer tokens issued through the
authorization-code flow. A raw ``memlord_session`` value or an ``mlk_``
API key in the ``Authorization`` header is rejected with 401 (verified
against https://memlord.collabmind.dev/mcp).

This module performs the full dance against the authorization server
sharing the MCP URL's origin:

1. ``GET /authorize`` — public PKCE client (auto-registered server-side)
2. ``GET /login`` — binds the pending authorization to our cookie jar
3. authentication, one of:
   - ``GET /login/google-resume`` with the member ``memlord_session``
     cookie (any valid web session completes the authorization), or
   - ``POST /login`` with ``action=apikey`` and the service ``mlk_`` key
     when no member context is available
4. the 302 redirect carries the authorization code
5. ``POST /token`` (PKCE code_verifier) returns a 24h access token

Tokens are cached per identity in-process; a lock prevents concurrent
refreshes.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import logging
import secrets
import time
import urllib.parse
from typing import Optional

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

_REDIRECT_URI = "http://127.0.0.1:49152/mcp-oauth-callback"
_CLIENT_ID = "carolina-dashboard"

# Shared HTTP client for all authorization-server round trips (tests swap
# it for an ASGI-transport client backed by a fake server).
_auth_client = httpx.AsyncClient(timeout=20.0, follow_redirects=False)


class _TokenEntry:
    def __init__(self) -> None:
        self.token: str | None = None
        self.expires_at: float = 0.0

    def valid(self) -> bool:
        return bool(self.token) and time.time() < self.expires_at - 60


# Tokens are per identity: a member session and the service API key
# authorize as different users, so each gets its own cache entry.
_cache: dict[str, _TokenEntry] = {}
_lock = asyncio.Lock()


def _cache_key(ctx) -> str:
    if ctx is not None and ctx.memlord_session:
        return f"user:{getattr(ctx, 'uid', 'session')}"
    return "service"


def _auth_base() -> str:
    """Authorization server origin (same host as the MCP endpoint)."""
    return settings.MEMLORD_MCP_URL.rsplit("/mcp", 1)[0].rstrip("/")


def _pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()
    ).decode().rstrip("=")
    return verifier, challenge


def reset_cache() -> None:
    """Drop cached tokens (test helper)."""
    _cache.clear()


async def _run_flow(ctx) -> Optional[str]:
    """Authorize, authenticate, and exchange the code for an access token."""
    c = _auth_client
    base = _auth_base()
    verifier, challenge = _pkce_pair()
    resp = await c.get(
        f"{base}/authorize",
        params={
            "response_type": "code",
            "client_id": _CLIENT_ID,
            "redirect_uri": _REDIRECT_URI,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "state": "carolina",
            "scope": "mcp",
        },
    )
    if resp.status_code != 302:
        logger.warning("MCP authorize failed: %s %s", resp.status_code, resp.text[:200])
        return None
    login_url = resp.headers.get("location", "")
    pending_id = urllib.parse.parse_qs(
        urllib.parse.urlparse(login_url).query
    ).get("id", [""])[0]
    if not pending_id:
        logger.warning("MCP authorize returned no pending id: %s", login_url[:200])
        return None

    # Bind the pending authorization to this client (sets the
    # memlord_oauth_pending cookie required by google-resume).
    await c.get(f"{base}/login", params={"id": pending_id})

    if ctx is not None and ctx.memlord_session:
        resp = await c.get(
            f"{base}/login/google-resume",
            params={"id": pending_id},
            cookies={"memlord_session": ctx.memlord_session},
        )
    else:
        api_key = settings.MEMLORD_API_KEY.get_secret_value()
        if not api_key:
            logger.warning("MCP auth: no member context and no MEMLORD_API_KEY")
            return None
        resp = await c.post(
            f"{base}/login",
            data={"id": pending_id, "action": "apikey", "api_key": api_key},
        )
    if resp.status_code != 302:
        logger.warning("MCP login failed: %s %s", resp.status_code, resp.text[:200])
        return None
    code = urllib.parse.parse_qs(
        urllib.parse.urlparse(resp.headers.get("location", "")).query
    ).get("code", [""])[0]
    if not code:
        return None

    resp = await c.post(
        f"{base}/token",
        data={
            "grant_type": "authorization_code",
            "code": code,
            "client_id": _CLIENT_ID,
            "code_verifier": verifier,
            "redirect_uri": _REDIRECT_URI,
        },
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    if resp.status_code != 200:
        logger.warning("MCP token exchange failed: %s %s", resp.status_code, resp.text[:200])
        return None
    data = resp.json()
    token = data.get("access_token")
    if not token:
        logger.warning("MCP token response missing access_token")
        return None
    expires_in = int(data.get("expires_in") or 3600)
    entry = _cache.setdefault(_cache_key(ctx), _TokenEntry())
    entry.token = token
    entry.expires_at = time.time() + expires_in
    logger.info("MCP access token minted for %s (expires in %ss)", _cache_key(ctx), expires_in)
    return token


async def get_access_token(ctx=None) -> Optional[str]:
    """Return a cached or freshly minted MCP access token.

    ``ctx`` is a MemberContext; when present the member's memlord_session
    authenticates the authorization, otherwise the service API key is used.
    """
    entry = _cache.get(_cache_key(ctx))
    if entry and entry.valid():
        return entry.token
    async with _lock:
        entry = _cache.get(_cache_key(ctx))
        if entry and entry.valid():
            return entry.token
        try:
            return await _run_flow(ctx)
        except httpx.RequestError as exc:
            logger.warning("MCP auth transport error: %s", exc)
            return None

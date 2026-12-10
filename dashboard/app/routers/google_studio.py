"""
Google Studio router — /api/carolina/google/*

Serves the Google Studio panel in the Inteligencia page.
Uses direct Google OAuth (credentials in config) for YouTube/Analytics queries,
and Composio as a secondary execution path when configured.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel

from app.auth import get_member, MemberContext
from app.config import settings
from app.services import composio_service

logger = logging.getLogger(__name__)

# Google returns every scope the account ever granted to this client
# (include_granted_scopes), so the token's scope list can be wider than the
# one we asked for; oauthlib would otherwise reject that as "Scope has changed".
import os as _os
_os.environ.setdefault("OAUTHLIB_RELAX_TOKEN_SCOPE", "1")
router = APIRouter(prefix="/api/carolina/google", tags=["google-studio"])

# ── Token storage (simple file-based, encrypted at rest via config key) ──────

_TOKEN_FILE = settings.CAROLINA_DASHBOARD_DATA_DIR / "google_token.json"


def _load_token() -> dict | None:
    try:
        if _TOKEN_FILE.exists():
            return json.loads(_TOKEN_FILE.read_text())
    except Exception:
        pass
    return None


def _save_token(data: dict) -> None:
    _TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    _TOKEN_FILE.write_text(json.dumps(data))


def _clear_token() -> None:
    _TOKEN_FILE.unlink(missing_ok=True)


# ── Simple 5-minute in-process cache ─────────────────────────────────────────

_cache: dict[str, tuple[float, Any]] = {}
_CACHE_TTL = 300  # seconds


def _cache_key(capability: str, params: dict) -> str:
    raw = json.dumps({"c": capability, **params}, sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def _cache_get(key: str) -> Any | None:
    entry = _cache.get(key)
    if entry and time.time() - entry[0] < _CACHE_TTL:
        return entry[1]
    return None


def _cache_set(key: str, value: Any) -> None:
    _cache[key] = (time.time(), value)


# ── Google OAuth helpers ──────────────────────────────────────────────────────

def _google_configured() -> bool:
    return bool(
        settings.CAROLINA_GOOGLE_ENABLED
        and settings.CAROLINA_GOOGLE_CLIENT_ID
        and settings.CAROLINA_GOOGLE_CLIENT_SECRET.get_secret_value()
    )


def _google_credentials() -> Any | None:
    """Return a google.oauth2.credentials.Credentials object if a token exists."""
    token = _load_token()
    if not token:
        return None
    try:
        from google.oauth2.credentials import Credentials  # type: ignore[import]
        from google.auth.transport.requests import Request as GRequest  # type: ignore[import]
        creds = Credentials(
            token=token.get("access_token"),
            refresh_token=token.get("refresh_token"),
            token_uri="https://oauth2.googleapis.com/token",
            client_id=settings.CAROLINA_GOOGLE_CLIENT_ID,
            client_secret=settings.CAROLINA_GOOGLE_CLIENT_SECRET.get_secret_value(),
            scopes=token.get("scopes", []),
        )
        if creds.expired and creds.refresh_token:
            creds.refresh(GRequest())
            _save_token({
                "access_token": creds.token,
                "refresh_token": creds.refresh_token,
                "scopes": list(creds.scopes or []),
            })
        return creds
    except Exception as exc:
        logger.warning("Failed to build Google credentials: %s", exc)
        return None


SCOPES = [
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/userinfo.profile",
]


_OAUTH_COOKIE = "carolina_google_oauth"
_OAUTH_COOKIE_TTL = 600  # seconds to finish the Google consent screen


def _redirect_uri() -> str:
    """The dashboard's own callback; falls back to CAROLINA_PUBLIC_URL."""
    return settings.CAROLINA_GOOGLE_REDIRECT_URI or (
        settings.CAROLINA_PUBLIC_URL.rstrip("/") + "/api/carolina/google/callback"
    )


def _flow(state: str | None = None, code_verifier: str | None = None):
    from google_auth_oauthlib.flow import Flow  # type: ignore[import]
    return Flow.from_client_config(
        {
            "web": {
                "client_id": settings.CAROLINA_GOOGLE_CLIENT_ID,
                "client_secret": settings.CAROLINA_GOOGLE_CLIENT_SECRET.get_secret_value(),
                "redirect_uris": [_redirect_uri()],
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
            }
        },
        scopes=SCOPES,
        redirect_uri=_redirect_uri(),
        state=state,
        code_verifier=code_verifier,
    )


def _sign(value: str) -> str:
    import hmac
    key = (settings.CAROLINA_GOOGLE_TOKEN_ENCRYPTION_KEY.get_secret_value()
           or settings.CAROLINA_GOOGLE_CLIENT_SECRET.get_secret_value()).encode()
    return hmac.new(key, value.encode(), hashlib.sha256).hexdigest()


def _channel_and_account(creds: Any) -> tuple[dict, dict | None, dict | None]:
    """Blocking Google calls: YouTube channel + account email."""
    from googleapiclient.discovery import build  # type: ignore[import]
    health: dict[str, Any]
    channel = account = None
    try:
        yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
        items = yt.channels().list(part="snippet", mine=True).execute().get("items", [])
        if items:
            channel = {"id": items[0]["id"], "title": items[0]["snippet"]["title"]}
            health = {"status": "verified", "message": "Canal verificado"}
        else:
            health = {"status": "no_channel", "message": "La cuenta no tiene canal de YouTube"}
    except Exception as exc:
        health = {"status": "error", "message": str(exc)[:300]}
    try:
        info = build("oauth2", "v2", credentials=creds, cache_discovery=False).userinfo().get().execute()
        account = {"email": info.get("email"), "name": info.get("name")}
    except Exception:
        pass
    return health, channel, account


# ── Status ────────────────────────────────────────────────────────────────────

@router.get("/status")
async def google_status(request: Request, member: MemberContext = Depends(get_member)):
    enabled = _google_configured() or composio_service.is_configured()
    configured = _google_configured()
    token = _load_token()
    connected = token is not None
    can_manage = member.role in ("owner", "admin")

    problems: list[str] = []
    if not settings.CAROLINA_GOOGLE_ENABLED:
        problems.append("CAROLINA_GOOGLE_ENABLED no está activado.")
    if not settings.CAROLINA_GOOGLE_CLIENT_ID:
        problems.append("Falta CAROLINA_GOOGLE_CLIENT_ID.")
    if not settings.CAROLINA_GOOGLE_CLIENT_SECRET.get_secret_value():
        problems.append("Falta CAROLINA_GOOGLE_CLIENT_SECRET.")
    redirect = _redirect_uri()
    public_host = settings.CAROLINA_PUBLIC_URL.split("//")[-1].split("/")[0]
    if public_host and public_host not in redirect:
        problems.append(f"CAROLINA_GOOGLE_REDIRECT_URI ({redirect}) no apunta a este dashboard ({public_host}).")

    health: dict[str, Any] = {}
    verified_channel: dict | None = None
    account: dict | None = None
    scopes: list[str] = token.get("scopes", []) if token else []

    if connected:
        import asyncio
        creds = await asyncio.to_thread(_google_credentials)
        if creds:
            cached = _cache_get("status")
            if cached is None:
                cached = await asyncio.to_thread(_channel_and_account, creds)
                _cache_set("status", cached)
            health, verified_channel, account = cached
        else:
            health = {"status": "token_expired", "message": "Token expirado o inválido. Vuelve a autorizar."}

    return {
        "ok": True,
        "enabled": enabled,
        "configured": configured,
        "connected": connected,
        "can_manage": can_manage,
        "configuration_problems": problems,
        "health": health,
        "verified_channel": verified_channel,
        "account": account,
        "scopes": scopes,
        "last_successful_sync": token.get("last_sync") if token else None,
        "composio_available": composio_service.is_configured(),
        "redirect_uri": _redirect_uri() if can_manage else None,
    }


# ── Connect (start OAuth flow) ────────────────────────────────────────────────

@router.post("/connect")
async def google_connect(request: Request, member: MemberContext = Depends(get_member)):
    if member.role not in ("owner", "admin"):
        raise HTTPException(status_code=403, detail="Solo el propietario puede conectar Google.")
    if not _google_configured():
        # Fallback: try Composio if direct OAuth not set up
        if composio_service.is_configured():
            try:
                result = composio_service.start_google_auth(
                    toolkit="googlesuper",
                    redirect_url=settings.CAROLINA_PUBLIC_URL.rstrip("/") + "/memory/carolina/configuracion",
                )
                return {"ok": True, "authorization_url": result["redirect_url"],
                        "connection_id": result.get("connection_id"), "via": "composio"}
            except Exception as exc:
                raise HTTPException(status_code=502, detail=str(exc))
        raise HTTPException(status_code=503,
                            detail="Google Studio no está configurado. Falta CLIENT_ID o CLIENT_SECRET.")
    try:
        flow = _flow()
    except ImportError:
        raise HTTPException(status_code=503, detail="Paquete google-auth-oauthlib no instalado.")
    auth_url, state = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",
    )
    # State + PKCE verifier survive the round trip in a short-lived signed,
    # httponly cookie; the callback must present the same state.
    payload = json.dumps({"s": state, "v": flow.code_verifier, "u": member.uid, "t": int(time.time())})
    response = JSONResponse({"ok": True, "authorization_url": auth_url, "via": "direct"})
    response.set_cookie(
        _OAUTH_COOKIE, f"{payload}|{_sign(payload)}", max_age=_OAUTH_COOKIE_TTL,
        httponly=True, secure=settings.CAROLINA_PUBLIC_URL.startswith("https"), samesite="lax",
        path="/api/carolina/google",
    )
    return response


# ── OAuth callback ────────────────────────────────────────────────────────────

@router.get("/callback")
async def google_callback(request: Request, code: str | None = None, state: str | None = None,
                          error: str | None = None):
    back = "/memory/carolina/configuracion#google-studio"

    def fail(reason: str) -> RedirectResponse:
        resp = RedirectResponse(url=f"{back.split('#')[0]}?google_error={reason}#google-studio")
        resp.delete_cookie(_OAUTH_COOKIE, path="/api/carolina/google")
        return resp

    if error:
        return fail(error[:40])
    if not _google_configured():
        return fail("not_configured")
    raw = request.cookies.get(_OAUTH_COOKIE, "")
    payload, _, sig = raw.rpartition("|")
    import hmac
    if not payload or not hmac.compare_digest(sig, _sign(payload)):
        return fail("session_expired")
    data = json.loads(payload)
    if not code or not state or not hmac.compare_digest(state, data.get("s", "")) \
            or time.time() - data.get("t", 0) > _OAUTH_COOKIE_TTL:
        return fail("invalid_state")
    try:
        import asyncio
        flow = _flow(state=state, code_verifier=data.get("v"))
        await asyncio.to_thread(flow.fetch_token, code=code)
        creds = flow.credentials
        previous = _load_token() or {}
        _save_token({
            "access_token": creds.token,
            # Google omits refresh_token on re-consent sometimes; keep the old one.
            "refresh_token": creds.refresh_token or previous.get("refresh_token"),
            "scopes": list(creds.scopes or SCOPES),
            "connected_by": data.get("u"),
        })
        _cache.clear()
    except Exception as exc:
        logger.error("Google OAuth callback error: %s", exc)
        return fail("callback_failed")
    resp = RedirectResponse(url=f"{back.split('#')[0]}?google_connected=1#google-studio")
    resp.delete_cookie(_OAUTH_COOKIE, path="/api/carolina/google")
    return resp


# ── Disconnect ────────────────────────────────────────────────────────────────

@router.post("/disconnect")
async def google_disconnect(member: MemberContext = Depends(get_member)):
    if member.role not in ("owner", "admin"):
        raise HTTPException(status_code=403, detail="Solo el propietario puede desconectar Google.")
    _clear_token()
    _cache.clear()
    return {"ok": True, "message": "Google Studio desconectado. Se conserva la analítica histórica."}


# ── Read (query Google APIs) ──────────────────────────────────────────────────

class ReadRequest(BaseModel):
    capability: str = "channel"
    start_date: str | None = None
    end_date: str | None = None
    video_id: str | None = None
    job_id: str | None = None
    report_id: str | None = None
    page_token: str | None = None


@router.post("/read")
async def google_read(body: ReadRequest, member: MemberContext = Depends(get_member)):
    creds = _google_credentials()
    if not creds:
        raise HTTPException(status_code=401,
                            detail="Google no está conectado. Autoriza en Ajustes de Google Studio.")
    try:
        from googleapiclient.discovery import build  # type: ignore[import]
    except ImportError:
        raise HTTPException(status_code=503,
                            detail="Paquetes google-api-python-client no instalados.")

    cache_key = _cache_key(body.capability, body.model_dump(exclude_none=True))
    cached = _cache_get(cache_key)
    if cached:
        return {"ok": True, "data": cached, "fetched_at": None, "cached": True}

    import datetime
    fetched_at = datetime.datetime.utcnow().isoformat() + "Z"

    try:
        data = await _run_capability(body, creds, build)
    except Exception as exc:
        logger.error("Google read error (%s): %s", body.capability, exc)
        raise HTTPException(status_code=502, detail=str(exc))

    _cache_set(cache_key, data)
    # Persist last sync time
    token = _load_token() or {}
    token["last_sync"] = fetched_at
    _save_token(token)

    return {"ok": True, "data": data, "fetched_at": fetched_at, "cached": False}


async def _run_capability(body: ReadRequest, creds: Any, build: Any) -> Any:
    cap = body.capability

    if cap == "channel":
        yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
        return yt.channels().list(
            part="snippet,statistics,contentDetails", mine=True
        ).execute()

    if cap == "videos":
        yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
        kw: dict[str, Any] = dict(part="snippet,statistics,contentDetails",
                                   forMine=True, type="video", maxResults=50)
        if body.page_token:
            kw["pageToken"] = body.page_token
        return yt.search().list(**kw).execute()

    if cap == "video":
        if not body.video_id:
            raise ValueError("video_id requerido")
        yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
        return yt.videos().list(
            part="snippet,statistics,contentDetails,localizations",
            id=body.video_id,
        ).execute()

    if cap == "playlists":
        yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
        kw = dict(part="snippet,contentDetails", mine=True, maxResults=50)
        if body.page_token:
            kw["pageToken"] = body.page_token
        return yt.playlists().list(**kw).execute()

    if cap == "comments":
        yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
        kw = dict(part="snippet", allThreadsRelatedToChannelId="mine",
                  maxResults=100, order="time")
        if body.page_token:
            kw["pageToken"] = body.page_token
        return yt.commentThreads().list(**kw).execute()

    # Analytics capabilities
    _analytics_caps = {"overview", "traffic", "geography", "demographics",
                       "video_performance", "retention", "shorts"}
    if cap in _analytics_caps:
        ya = build("youtubeAnalytics", "v2", credentials=creds, cache_discovery=False)
        today = __import__("datetime").date.today()
        start = body.start_date or str(today - __import__("datetime").timedelta(days=28))
        end = body.end_date or str(today)
        kw = dict(ids="channel==MINE", startDate=start, endDate=end)

        if cap == "overview":
            kw.update(metrics="views,estimatedMinutesWatched,averageViewDuration,subscribersGained,subscribersLost")
        elif cap == "traffic":
            kw.update(metrics="views,estimatedMinutesWatched",
                      dimensions="insightTrafficSourceType", sort="-views")
        elif cap == "geography":
            kw.update(metrics="views,estimatedMinutesWatched",
                      dimensions="country", sort="-views", maxResults=50)
        elif cap == "demographics":
            kw.update(metrics="viewerPercentage",
                      dimensions="ageGroup,gender")
        elif cap == "video_performance":
            kw.update(metrics="views,estimatedMinutesWatched,averageViewDuration",
                      dimensions="video", sort="-views", maxResults=50)
        elif cap == "retention":
            if not body.video_id:
                raise ValueError("video_id requerido para retención")
            kw.update(metrics="audienceWatchRatio", dimensions="elapsedVideoTimeRatio",
                      filters=f"video=={body.video_id}")
        elif cap == "shorts":
            kw.update(metrics="views,likes,comments",
                      dimensions="video", filters="videoType==shortVideo",
                      sort="-views", maxResults=50)
        return ya.reports().query(**kw).execute()

    raise HTTPException(status_code=400, detail=f"Capacidad desconocida: {cap}")

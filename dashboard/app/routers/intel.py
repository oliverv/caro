import asyncio
import logging
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from app.auth import get_member, MemberContext
from app.services import composio_service

logger = logging.getLogger(__name__)
router = APIRouter()

YOUTUBE_TOOLKIT_VERSION = "20261116_01"
YOUTUBE_CHANNEL_ID = "UClcpWKpdKGGI6rQXQBdJ7MQ"


# ── Connections ─────────────────────────────────────────────────────────────

@router.get("/memory/carolina/api/intel/connections")
async def intel_connections(member: MemberContext = Depends(get_member)):
    if not composio_service.is_configured():
        return {
            "ok": True,
            "connections": [],
            "warning": "Composio no está configurado (falta API key).",
            "sdk_configured": False,
        }
    try:
        connections = composio_service.list_connections()
        # Mark verified = True for ACTIVE connections
        for c in connections:
            c["verified"] = c.get("status") == "ACTIVE"
        return {"ok": True, "connections": connections, "sdk_configured": True}
    except Exception as exc:
        return {"ok": False, "error": str(exc), "connections": [], "sdk_configured": True}


# ── YouTube ──────────────────────────────────────────────────────────────────

def _run_composio(slug: str, arguments: dict) -> dict:
    """Execute a Composio tool synchronously."""
    c = composio_service._client()
    if not c:
        raise RuntimeError("Composio not configured")
    result = c.tools.execute(
        slug=slug,
        arguments=arguments,
        user_id=composio_service._user_id(),
        version=YOUTUBE_TOOLKIT_VERSION,
    )
    return result if isinstance(result, dict) else result.__dict__


@router.get("/memory/carolina/api/intel/youtube")
async def intel_youtube(member: MemberContext = Depends(get_member)):
    if not composio_service.is_configured():
        return {"ok": False, "error": "Composio no está configurado."}
    try:
        # Run in thread to avoid blocking the event loop
        stats_raw = await asyncio.get_event_loop().run_in_executor(
            None, _run_composio, "YOUTUBE_GET_CHANNEL_STATISTICS", {"mine": True}
        )
        if not stats_raw.get("successful"):
            return {"ok": False, "error": stats_raw.get("error", "Error desconocido")}

        channel_data = (stats_raw.get("data", {}).get("items") or [{}])[0]
        stats = channel_data.get("statistics", {})

        channel = {
            "id": channel_data.get("id"),
            "subscriberCount": stats.get("subscriberCount"),
            "videoCount": stats.get("videoCount"),
            "viewCount": stats.get("viewCount"),
            "hiddenSubscriberCount": stats.get("hiddenSubscriberCount", False),
        }

        # Fetch recent activities
        activities_raw = await asyncio.get_event_loop().run_in_executor(
            None, _run_composio, "YOUTUBE_GET_CHANNEL_ACTIVITIES",
            {"channelId": YOUTUBE_CHANNEL_ID, "maxResults": 10}
        )
        recent = []
        if activities_raw.get("successful"):
            for item in (activities_raw.get("data", {}).get("items") or []):
                snip = item.get("snippet", {})
                content = item.get("contentDetails", {})
                upload = content.get("upload", {})
                recent.append({
                    "title": snip.get("title"),
                    "published_at": snip.get("publishedAt"),
                    "thumbnail": (snip.get("thumbnails", {}).get("medium") or
                                  snip.get("thumbnails", {}).get("default") or {}).get("url"),
                    "video_id": upload.get("videoId"),
                    "type": snip.get("type"),
                })

        return {
            "ok": True,
            "channel": channel,
            "recent": recent,
            "raw": stats_raw.get("data"),
        }
    except Exception as exc:
        logger.exception("intel_youtube failed")
        return {"ok": False, "error": str(exc)}


# ── Google ───────────────────────────────────────────────────────────────────

@router.get("/memory/carolina/api/intel/google")
async def intel_google(member: MemberContext = Depends(get_member)):
    if not composio_service.is_configured():
        return {"ok": False, "error": "Composio no está configurado.", "connections": []}
    try:
        connections = composio_service.google_connections()
        return {"ok": True, "connections": connections}
    except Exception as exc:
        return {"ok": False, "error": str(exc), "connections": []}


# ── Instagram / Facebook (not available via Composio) ────────────────────────

@router.get("/memory/carolina/api/intel/instagram")
async def intel_instagram(member: MemberContext = Depends(get_member)):
    return {"ok": False, "error": "Instagram no está disponible vía Composio. Requiere Meta Business API directa."}


@router.get("/memory/carolina/api/intel/facebook")
async def intel_facebook(member: MemberContext = Depends(get_member)):
    return {"ok": False, "error": "Facebook no está disponible en este entorno."}


# ── History ──────────────────────────────────────────────────────────────────

@router.get("/memory/carolina/api/intel/history")
async def intel_history(member: MemberContext = Depends(get_member)):
    return {"ok": True, "items": [], "message": "No hay snapshots históricos guardados."}


# ── Sync ─────────────────────────────────────────────────────────────────────

@router.get("/memory/carolina/api/intel/sync")
@router.post("/memory/carolina/api/intel/sync")
async def intel_sync(member: MemberContext = Depends(get_member)):
    return {"ok": False, "error": "Sincronización no disponible en este entorno."}


# ── Auth flow ────────────────────────────────────────────────────────────────

class AuthRequest(BaseModel):
    toolkit: str = "youtube"
    redirect_url: str | None = None


@router.post("/memory/carolina/api/intel/auth/{platform}")
async def intel_auth(platform: str, body: AuthRequest | None = None,
                     member: MemberContext = Depends(get_member)):
    if not composio_service.is_configured():
        raise HTTPException(status_code=503, detail="Composio no está configurado.")
    if not platform or platform == "undefined":
        raise HTTPException(status_code=400, detail="Plataforma no especificada.")
    toolkit = (body.toolkit if body else None) or platform
    redirect_url = body.redirect_url if body else None
    try:
        result = composio_service.start_auth(toolkit=toolkit, redirect_url=redirect_url)
        return {"ok": True, **result}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@router.get("/memory/carolina/api/intel/auth/status/{connection_id}")
async def intel_auth_status(connection_id: str,
                            member: MemberContext = Depends(get_member)):
    if not composio_service.is_configured():
        raise HTTPException(status_code=503, detail="Composio no está configurado.")
    try:
        return {"ok": True, **composio_service.connection_status(connection_id)}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc))

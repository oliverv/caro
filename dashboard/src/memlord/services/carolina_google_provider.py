"""Bounded native Google adapters; no Composio and no arbitrary API execution."""

import asyncio
import re
from datetime import date
from typing import Literal, Protocol
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, Field, model_validator

from memlord.services.carolina_google_config import CHANNEL_ID


class GoogleStudioError(Exception):
    def __init__(self, code: str, message: str, status: int = 502):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


class GoogleReadRequest(BaseModel):
    capability: Literal[
        "channel", "videos", "video", "playlists", "comments", "captions",
        "overview", "traffic", "geography", "demographics", "video_performance",
        "retention", "shorts", "report_types", "report_jobs", "reports", "bulk_report",
    ]
    start_date: date | None = None
    end_date: date | None = None
    video_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{11}$")
    job_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,128}$")
    report_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,128}$")
    page_token: str | None = Field(default=None, max_length=1024)

    @model_validator(mode="after")
    def valid_range(self):
        if self.start_date and self.end_date:
            if self.start_date > self.end_date or (self.end_date - self.start_date).days > 366:
                raise ValueError("Report range must be ordered and no longer than 366 days")
            if self.end_date > date.today():
                raise ValueError("Report end date cannot be in the future")
        if bool(self.start_date) != bool(self.end_date):
            raise ValueError("Supply both report dates")
        return self


class NativeGoogleAdapter(Protocol):
    """Future Google services implement an explicit, scope-bound read interface."""
    async def read(self, token: str, request: GoogleReadRequest) -> dict: ...


CAPABILITIES = {
    "youtube_data": ["channel", "videos", "video", "playlists", "comments"],
    "youtube_analytics": ["overview", "traffic", "geography", "demographics", "video_performance", "retention", "shorts"],
    "youtube_reporting": ["report_types", "report_jobs", "reports", "bulk_report"],
}
DEFERRED = {
    "captions": "Google requires youtube.force-ssl or partner scope; broader consent is disabled in this read-only beta.",
    "uploads": "Editorial approval and separate write-scope validation required.",
    "scheduled_publishing": "Editorial approval and separate write-scope validation required.",
    "thumbnail_updates": "Editorial approval and separate write-scope validation required; thumbnail metadata is readable.",
    "report_job_creation": "Google job creation changes provider state; separately authorized enablement required.",
    "google_analytics": "Adapter interface prepared; scopes and property authorization pending.",
    "search_console": "Adapter interface prepared; scopes and property authorization pending.",
    "business_profile": "Adapter interface prepared; scopes and account authorization pending.",
    "google_ads": "Adapter interface prepared; developer token and account authorization pending. No expenditure permitted.",
    "drive": "Adapter interface prepared; independent consent pending. Existing Drive login is untouched.",
    "calendar": "Adapter interface prepared; independent consent pending.",
}


class GoogleTransport:
    def __init__(self, client: httpx.AsyncClient | None = None):
        self.client = client

    async def request(self, method: str, url: str, *, token: str | None = None,
                      params: dict | None = None, data: dict | None = None) -> dict:
        async def run(client):
            for attempt in range(3 if method == "GET" else 1):
                try:
                    response = await client.request(
                        method, url, params=params, data=data,
                        headers={"Authorization": f"Bearer {token}"} if token else {},
                        timeout=20, follow_redirects=False,
                    )
                except httpx.RequestError:
                    if method == "GET" and attempt < 2:
                        await asyncio.sleep(0.25 * 2**attempt)
                        continue
                    raise GoogleStudioError("network_error", "Google no responde. Inténtalo de nuevo.", 504) from None
                if method == "GET" and (response.status_code == 429 or response.status_code >= 500) and attempt < 2:
                    try:
                        delay = min(max(float(response.headers.get("Retry-After", "1")), 0), 5)
                    except ValueError:
                        delay = 1
                    await asyncio.sleep(delay)
                    continue
                try:
                    body = response.json()
                except ValueError:
                    body = {}
                if not isinstance(body, dict):
                    raise GoogleStudioError("invalid_response", "Respuesta de Google no válida.")
                if response.status_code >= 400 or "error" in body:
                    error = body.get("error")
                    if error == "invalid_grant" or response.status_code == 401:
                        raise GoogleStudioError("reauthorization_required", "La autorización ha caducado o fue revocada. Vuelve a conectar Google.", 401)
                    if response.status_code in (403, 429):
                        reasons = [e.get("reason") for e in error.get("errors", []) if isinstance(e, dict)] if isinstance(error, dict) else []
                        quota = response.status_code == 429 or any(r in ("quotaExceeded", "rateLimitExceeded", "dailyLimitExceeded") for r in reasons)
                        raise GoogleStudioError("quota_exceeded" if quota else "permission_denied",
                            "Cuota de Google agotada; espera antes de reintentar." if quota else "Google denegó el acceso. Revisa permisos y habilitación de la API.", 429 if quota else 403)
                    raise GoogleStudioError("upstream_error", "Google rechazó la solicitud. Revisa la configuración y vuelve a autorizar.")
                if not 200 <= response.status_code < 300 or not body:
                    raise GoogleStudioError("invalid_response", "Respuesta de Google vacía o inesperada.")
                return body
            raise GoogleStudioError("upstream_error", "Google no está disponible.")
        if self.client is not None:
            return await run(self.client)
        async with httpx.AsyncClient() as client:
            return await run(client)

    async def bulk(self, url: str, token: str) -> str:
        # URL comes ONLY from jobs.reports.get, never from browser/agent arguments.
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.hostname != "youtubereporting.googleapis.com" or parts.port not in (None, 443) or parts.username:
            raise GoogleStudioError("invalid_download", "Google devolvió una URL de informe no permitida.")
        async def run(client):
            try:
                async with client.stream("GET", url, headers={"Authorization": f"Bearer {token}"},
                                         timeout=30, follow_redirects=False) as response:
                    if response.status_code != 200:
                        raise GoogleStudioError("download_failed", "No se pudo descargar el informe.")
                    chunks, size = [], 0
                    async for chunk in response.aiter_bytes():
                        size += len(chunk)
                        if size > 10 * 1024 * 1024:
                            raise GoogleStudioError("report_too_large", "El informe supera el límite beta de 10 MiB.", 413)
                        chunks.append(chunk)
                    return b"".join(chunks).decode("utf-8-sig")
            except (httpx.RequestError, UnicodeError):
                raise GoogleStudioError("download_failed", "No se pudo leer el informe de Google.") from None
        if self.client is not None:
            return await run(self.client)
        async with httpx.AsyncClient() as client:
            return await run(client)


class YouTubeNativeAdapter:
    DATA = "https://www.googleapis.com/youtube/v3/"
    ANALYTICS = "https://youtubeanalytics.googleapis.com/v2/reports"
    REPORTING = "https://youtubereporting.googleapis.com/v1/"

    def __init__(self, transport: GoogleTransport):
        self.transport = transport

    async def channel(self, token: str) -> dict:
        result = await self.transport.request("GET", self.DATA + "channels", token=token,
            params={"part": "snippet,statistics,contentDetails", "mine": "true", "maxResults": 50})
        matches = [item for item in result.get("items", []) if item.get("id") == CHANNEL_ID]
        if len(matches) != 1:
            raise GoogleStudioError("wrong_channel", "Selecciona la cuenta de Carolina Barcellona (@carobarcellona). El canal autorizado no coincide.", 403)
        return matches[0]

    async def owned_video(self, token: str, video_id: str | None) -> dict:
        if not video_id:
            raise GoogleStudioError("video_required", "Selecciona un vídeo de Carolina.", 422)
        result = await self.transport.request("GET", self.DATA + "videos", token=token,
            params={"part": "snippet,statistics,contentDetails,status", "id": video_id})
        items = result.get("items", [])
        if len(items) != 1 or items[0].get("snippet", {}).get("channelId") != CHANNEL_ID:
            raise GoogleStudioError("wrong_video", "El vídeo no pertenece al canal autorizado.", 403)
        return result

    async def read(self, token: str, request: GoogleReadRequest) -> dict:
        from datetime import timedelta
        cap = request.capability
        if cap == "captions":
            raise GoogleStudioError("scope_not_enabled", DEFERRED[cap], 403)
        if cap == "channel":
            return {"items": [await self.channel(token)]}
        if cap == "video":
            return await self.owned_video(token, request.video_id)
        if cap in ("videos", "playlists", "comments"):
            params = {"maxResults": 50}
            if request.page_token:
                params["pageToken"] = request.page_token
            if cap == "videos":
                channel = await self.channel(token)
                playlist = channel.get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads")
                if not playlist:
                    raise GoogleStudioError("no_uploads", "El canal no tiene una biblioteca de subidas disponible.", 404)
                endpoint = "playlistItems"
                params.update(part="snippet,contentDetails", playlistId=playlist)
            elif cap == "playlists":
                endpoint = "playlists"
                params.update(part="snippet,contentDetails", channelId=CHANNEL_ID)
            else:
                endpoint = "commentThreads"
                params.update(part="snippet", allThreadsRelatedToChannelId=CHANNEL_ID, textFormat="plainText")
            return await self.transport.request("GET", self.DATA + endpoint, token=token, params=params)
        if cap in CAPABILITIES["youtube_analytics"]:
            end = request.end_date or date.today() - timedelta(days=1)
            start = request.start_date or end - timedelta(days=27)
            dimensions, metrics = {
                "overview": ("day", "views,estimatedMinutesWatched,averageViewDuration,subscribersGained,subscribersLost"),
                "traffic": ("insightTrafficSourceType", "views,estimatedMinutesWatched"),
                "geography": ("country", "views,estimatedMinutesWatched"),
                "demographics": ("ageGroup,gender", "viewerPercentage"),
                "video_performance": ("video", "views,estimatedMinutesWatched,averageViewDuration"),
                "retention": ("elapsedVideoTimeRatio", "audienceWatchRatio,relativeRetentionPerformance"),
                "shorts": ("video", "views,estimatedMinutesWatched"),
            }[cap]
            params = {"ids": f"channel=={CHANNEL_ID}", "startDate": start.isoformat(),
                      "endDate": end.isoformat(), "dimensions": dimensions, "metrics": metrics}
            if cap in ("video_performance", "shorts"):
                params.update({"sort": "-views", "maxResults": 50})
            if cap == "shorts":
                params["filters"] = "creatorContentType==SHORTS"
            if cap == "retention":
                await self.owned_video(token, request.video_id)
                params["filters"] = f"video=={request.video_id}"
            result = await self.transport.request("GET", self.ANALYTICS, token=token, params=params)
            return {**result, "period": {"start": start.isoformat(), "end": end.isoformat()},
                    "note": "Shorts identificados por Analytics; solo vídeos con actividad en el período." if cap == "shorts" else "Google puede omitir datos por privacidad o retraso de procesamiento."}
        params = {"pageSize": 50}
        if request.page_token:
            params["pageToken"] = request.page_token
        if cap == "report_types":
            endpoint = "reportTypes"
        elif cap == "report_jobs":
            endpoint = "jobs"
        else:
            if not request.job_id:
                raise GoogleStudioError("job_required", "Selecciona un trabajo de informes existente.", 422)
            endpoint = f"jobs/{request.job_id}/reports"
            if cap == "bulk_report":
                if not request.report_id:
                    raise GoogleStudioError("report_required", "Selecciona un informe existente.", 422)
                report = await self.transport.request("GET", self.REPORTING + endpoint + "/" + request.report_id, token=token)
                csv = await self.transport.bulk(report.get("downloadUrl", ""), token)
                return {"report_id": request.report_id, "job_id": request.job_id, "csv": csv,
                        "startTime": report.get("startTime"), "endTime": report.get("endTime")}
        result = await self.transport.request("GET", self.REPORTING + endpoint, token=token, params=params)
        # Keep authenticated download URLs server-side.
        for report in result.get("reports", []):
            report.pop("downloadUrl", None)
        return result

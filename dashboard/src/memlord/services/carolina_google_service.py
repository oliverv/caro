"""OAuth and read orchestration owned by Carolina AI, independent of Composio."""

import asyncio
import base64
import hashlib
import hmac
import json
import secrets
import time
from datetime import datetime, timezone
from urllib.parse import urlencode

from memlord.services.carolina_google_config import CHANNEL_ID, SCOPES, GoogleStudioSettings
from memlord.services.carolina_google_provider import (
    CAPABILITIES, DEFERRED, GoogleReadRequest, GoogleStudioError, GoogleTransport,
    YouTubeNativeAdapter,
)
from memlord.services.carolina_google_store import GoogleStudioStore


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def session_digest(cookie: str) -> str:
    return hashlib.sha256(cookie.encode()).hexdigest()


class GoogleStudioService:
    def __init__(self, config: GoogleStudioSettings, store: GoogleStudioStore,
                 transport: GoogleTransport | None = None):
        self.config, self.store = config, store
        self.transport = transport or GoogleTransport()
        self.youtube = YouTubeNativeAdapter(self.transport)
        self.lock = asyncio.Lock()  # Single-host beta: serialize token changes and sync.

    async def status(self, workspace_id: int) -> dict:
        row = await self.store.get(workspace_id, "connection")
        connection = row[0] if row else {}
        health = await self.store.get(workspace_id, "health")
        latest = await self.store.get(workspace_id, "latest-sync")
        return {
            "connected": bool(connection), "verified_channel": connection.get("channel"),
            "account": connection.get("account"), "scopes": connection.get("scopes", []),
            "authorized_at": connection.get("authorized_at"),
            "health": health[0] if health else {"status": "not_connected"},
            "last_successful_sync": latest[0].get("fetched_at") if latest else None,
            "capabilities": CAPABILITIES, "disabled_capabilities": DEFERRED,
            "request_attempts_last_24h": await self.store.usage(workspace_id),
            "quota_note": "Contador local de operaciones; no representa la cuota restante de Google Cloud.",
        }

    async def authorize(self, workspace_id: int, uid: int, cookie: str) -> str:
        state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(64)
        epoch = await self.store.get(workspace_id, "epoch")
        await self.store.put(workspace_id, "state:" + session_digest(state), {
            "uid": uid, "session": session_digest(cookie), "verifier": verifier,
            "epoch": epoch[0].get("value") if epoch else None,
        }, expires_at=time.time() + 600)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        await self.store.event(workspace_id, uid, "oauth.started")
        return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
            "client_id": self.config.client_id.get_secret_value(),
            "redirect_uri": self.config.redirect_uri, "response_type": "code",
            "scope": " ".join(SCOPES), "state": state, "access_type": "offline",
            "prompt": "select_account", "code_challenge": challenge,
            "code_challenge_method": "S256",
        })

    async def callback(self, workspace_id: int, uid: int, cookie: str, state: str,
                       code: str | None, denied: bool = False):
        async with self.lock:
            pending = await self.store.consume(workspace_id, "state:" + session_digest(state))
            epoch = await self.store.get(workspace_id, "epoch")
            if (not pending or pending["uid"] != uid
                or not hmac.compare_digest(pending["session"], session_digest(cookie))
                or pending.get("epoch") != (epoch[0].get("value") if epoch else None)):
                raise GoogleStudioError("invalid_state", "La solicitud de conexión ha caducado o no pertenece a esta sesión.", 400)
            if denied or not code:
                raise GoogleStudioError("consent_denied", "No se concedió acceso a Google. Puedes volver a conectar.", 400)
            token = await self.transport.request("POST", "https://oauth2.googleapis.com/token", data={
                "code": code, "client_id": self.config.client_id.get_secret_value(),
                "client_secret": self.config.client_secret.get_secret_value(),
                "redirect_uri": self.config.redirect_uri, "grant_type": "authorization_code",
                "code_verifier": pending["verifier"],
            })
            access = token.get("access_token")
            scopes = token.get("scope", " ".join(SCOPES)).split()
            required = set(SCOPES[3:])
            if not access or not required.issubset(scopes):
                raise GoogleStudioError("missing_scopes", "Autoriza los permisos de YouTube y Analytics para conectar.", 403)
            account = await self.transport.request("GET", "https://openidconnect.googleapis.com/v1/userinfo", token=access)
            if not account.get("sub") or account.get("email_verified") is not True:
                raise GoogleStudioError("unverified_account", "Google no confirmó la identidad de la cuenta.", 403)
            channel = await self.youtube.channel(access)
            refresh = token.get("refresh_token")
            if not refresh:
                previous = await self.store.get(workspace_id, "connection")
                if previous and previous[0].get("account", {}).get("sub") == account["sub"]:
                    refresh = previous[0].get("refresh_token")
            if not refresh:
                raise GoogleStudioError("offline_access_missing", "No se recibió acceso sin conexión. Revoca el consentimiento de Google Studio y vuelve a autorizar.", 403)
            await self.store.put(workspace_id, "connection", {
                "access_token": access, "refresh_token": refresh,
                "expires_at": time.time() + self._expires_in(token), "scopes": scopes,
                "account": {k: account[k] for k in ("sub", "email", "name") if k in account},
                "channel": {"id": CHANNEL_ID, "title": channel.get("snippet", {}).get("title"),
                            "handle": channel.get("snippet", {}).get("customUrl")},
                "authorized_at": utc_now(), "authorized_by": uid,
            })
            await self.store.put(workspace_id, "epoch", {"value": secrets.token_hex(16)})
            await self.store.put(workspace_id, "health", {"status": "verified", "checked_at": utc_now()})
            await self.store.event(workspace_id, uid, "oauth.channel_verified")

    @staticmethod
    def _expires_in(token: dict) -> int:
        try:
            seconds = int(token.get("expires_in", 0))
            if seconds <= 0:
                raise ValueError
            return min(seconds, 86400)
        except (ValueError, TypeError):
            raise GoogleStudioError("invalid_token_response", "Google no devolvió una caducidad de token válida.") from None

    async def _token(self, workspace_id: int, force: bool = False) -> str:
        row = await self.store.get(workspace_id, "connection")
        if not row:
            raise GoogleStudioError("not_connected", "Conecta Google para consultar YouTube.", 409)
        connection, revision = row
        if connection.get("channel", {}).get("id") != CHANNEL_ID:
            raise GoogleStudioError("wrong_channel", "La conexión guardada no pertenece a Carolina.", 403)
        if not force and connection["expires_at"] > time.time() + 90:
            return connection["access_token"]
        token = await self.transport.request("POST", "https://oauth2.googleapis.com/token", data={
            "client_id": self.config.client_id.get_secret_value(),
            "client_secret": self.config.client_secret.get_secret_value(),
            "grant_type": "refresh_token", "refresh_token": connection["refresh_token"],
        })
        if not token.get("access_token"):
            raise GoogleStudioError("invalid_token_response", "Google no devolvió un token válido.")
        connection.update(access_token=token["access_token"], expires_at=time.time() + self._expires_in(token))
        if token.get("refresh_token"):
            connection["refresh_token"] = token["refresh_token"]
        if token.get("scope"):
            connection["scopes"] = token["scope"].split()
        if not await self.store.put(workspace_id, "connection", connection, expected=revision):
            raise GoogleStudioError("connection_changed", "La conexión cambió durante la renovación. Reintenta.", 409)
        await self.store.event(workspace_id, None, "oauth.refreshed")
        return connection["access_token"]

    async def read(self, workspace_id: int, uid: int, request: GoogleReadRequest) -> dict:
        """Structured internal tool: fixed capability enum and validated arguments only.

        Callers MUST supply a portal-authorized workspace/user (HTTP dependency).
        No global MCP registration, arbitrary URLs, or provider write methods.
        """
        key = "cache:" + hashlib.sha256(request.model_dump_json().encode()).hexdigest()
        async with self.lock:
            if not await self.store.get(workspace_id, "connection"):
                raise GoogleStudioError("not_connected", "Conecta Google para consultar YouTube.", 409)
            cached = await self.store.get(workspace_id, key)
            if cached and time.time() - cached[0]["fetched_epoch"] < 300:
                return {**cached[0], "cached": True}
            try:
                token = await self._token(workspace_id)
                await self.store.event(workspace_id, uid, "request." + request.capability)
                try:
                    result = await self.youtube.read(token, request)
                except GoogleStudioError as exc:
                    if exc.code != "reauthorization_required":
                        raise
                    token = await self._token(workspace_id, force=True)
                    result = await self.youtube.read(token, request)
                snapshot = {"capability": request.capability, "data": result,
                            "fetched_at": utc_now(), "fetched_epoch": time.time(),
                            "channel_id": CHANNEL_ID, "source": "native_google", "cached": False}
                await self.store.put(workspace_id, key, snapshot)
                # Content-addressed history: same response does not create duplicates.
                digest = hashlib.sha256(json.dumps(result, sort_keys=True).encode()).hexdigest()
                history = f"snapshot:{request.capability}:{digest}"
                if not await self.store.get(workspace_id, history):
                    await self.store.put(workspace_id, history, snapshot)
                await self.store.put(workspace_id, "latest-sync", {"fetched_at": snapshot["fetched_at"]})
                await self.store.put(workspace_id, "health", {"status": "verified", "checked_at": utc_now()})
                return snapshot
            except GoogleStudioError as exc:
                await self.store.put(workspace_id, "health", {"status": exc.code, "checked_at": utc_now(), "message": exc.message})
                await self.store.event(workspace_id, uid, "error." + exc.code)
                raise

    async def disconnect(self, workspace_id: int, uid: int):
        async with self.lock:
            # Local disconnect deliberately does not revoke other Google grants.
            await self.store.consume(workspace_id, "connection")
            await self.store.put(workspace_id, "epoch", {"value": secrets.token_hex(16)})
            await self.store.put(workspace_id, "health", {"status": "disconnected", "checked_at": utc_now()})
            await self.store.event(workspace_id, uid, "oauth.disconnected")

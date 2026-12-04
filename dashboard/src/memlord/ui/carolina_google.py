"""Native Google Studio routes, exported exclusively through the Carolina portal."""

import logging
from functools import lru_cache
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel

from memlord.dao.workspace import WorkspaceDao
from memlord.db import APISessionDep
from memlord.schemas.workspace import WorkspaceRole
from memlord.services.carolina_google_config import WORKSPACE_NAME, GoogleStudioSettings
from memlord.services.carolina_google_provider import GoogleReadRequest, GoogleStudioError
from memlord.services.carolina_google_service import GoogleStudioService
from memlord.services.carolina_google_store import GoogleStudioStore
from memlord.ui.utils import verify_session_token

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/carolina/google", tags=["Carolina Google Studio"])


class CarolinaGoogleMember(BaseModel):
    user_id: int
    workspace_id: int
    can_manage: bool


async def require_google_member(request: Request, s: APISessionDep) -> CarolinaGoogleMember:
    uid = verify_session_token(request.cookies.get("memlord_session", ""))
    if uid is None:
        raise HTTPException(401, detail={"code": "authentication_required", "message": "Inicia sesión en el portal de Carolina."})
    workspace = await WorkspaceDao(s, uid).get_by_name(WORKSPACE_NAME)
    if workspace is None or workspace.is_personal or workspace.id != 17:
        raise HTTPException(403, detail={"code": "workspace_forbidden", "message": "No tienes acceso al espacio de Carolina."})
    return CarolinaGoogleMember(user_id=uid, workspace_id=workspace.id,
                               can_manage=workspace.role in (WorkspaceRole.owner, WorkspaceRole.editor))


MemberDep = Annotated[CarolinaGoogleMember, Depends(require_google_member)]


@lru_cache(maxsize=1)
def studio_config() -> GoogleStudioSettings:
    return GoogleStudioSettings()


@lru_cache(maxsize=1)
def studio_service() -> GoogleStudioService:
    config = studio_config()
    return GoogleStudioService(config, GoogleStudioStore(config.storage_dir, config.encryption_key()))


def require_enabled():
    config = studio_config()
    if not config.enabled:
        raise GoogleStudioError("disabled", "Google Studio está desactivado.", 503)
    if config.problems():
        raise GoogleStudioError("configuration_required", "El operador debe completar la configuración segura de Google Studio.", 503)


def require_manage(member: CarolinaGoogleMember):
    if not member.can_manage:
        raise GoogleStudioError("write_permission_required", "Solo propietarios y editores pueden gestionar esta conexión.", 403)


def require_origin(request: Request):
    parts = urlsplit(studio_config().redirect_uri)
    if request.headers.get("origin") != f"{parts.scheme}://{parts.netloc}":
        raise GoogleStudioError("invalid_origin", "La solicitud no procede del portal autorizado.", 403)


def failure(exc: Exception) -> JSONResponse:
    if isinstance(exc, GoogleStudioError):
        return JSONResponse({"ok": False, "error": {"code": exc.code, "message": exc.message}},
                            status_code=exc.status, headers={"Cache-Control": "no-store"})
    # Never echo HTTP bodies, OAuth codes, configuration, or encrypted data.
    logger.error("Carolina Google operation failed (%s)", type(exc).__name__)
    return JSONResponse({"ok": False, "error": {"code": "internal_error", "message": "Google Studio no pudo completar la operación."}},
                        status_code=503, headers={"Cache-Control": "no-store"})


def success(data: dict) -> JSONResponse:
    return JSONResponse({"ok": True, **data}, headers={"Cache-Control": "no-store"})


@router.get("/status")
async def google_status(member: MemberDep):
    try:
        config = studio_config()
        base = {"enabled": config.enabled, "configured": not config.problems(),
                "can_manage": member.can_manage, "read_only": True,
                "callback_url": config.redirect_uri,
                "configuration_problems": config.problems() if member.can_manage else []}
        if not config.enabled or config.problems():
            return success({**base, "connected": False, "health": {"status": "disabled" if not config.enabled else "configuration_required"}})
        return success({**base, **await studio_service().status(member.workspace_id)})
    except Exception as exc:
        return failure(exc)


@router.get("/authorize")
async def google_authorize(request: Request, member: MemberDep):
    """Dedicated browser entry point; never creates or replaces a login session."""
    try:
        require_enabled()
        require_manage(member)
        if request.headers.get("sec-fetch-site") == "cross-site":
            raise GoogleStudioError("invalid_origin", "Inicia la conexión desde el portal de Carolina.", 403)
        url = await studio_service().authorize(
            member.workspace_id, member.user_id, request.cookies.get("memlord_session", "")
        )
        return RedirectResponse(url, status_code=303,
                                headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})
    except Exception as exc:
        return failure(exc)


@router.post("/connect")
async def google_connect(request: Request, member: MemberDep):
    try:
        require_enabled()
        require_manage(member)
        require_origin(request)
        url = await studio_service().authorize(member.workspace_id, member.user_id, request.cookies.get("memlord_session", ""))
        return success({"authorization_url": url})
    except Exception as exc:
        return failure(exc)


@router.get("/callback")
async def google_callback(request: Request, member: MemberDep):
    try:
        require_enabled()
        require_manage(member)
        state = request.query_params.get("state", "")
        if not 20 <= len(state) <= 256:
            raise GoogleStudioError("invalid_state", "La solicitud de conexión no es válida.", 400)
        await studio_service().callback(member.workspace_id, member.user_id,
            request.cookies.get("memlord_session", ""), state, request.query_params.get("code"),
            denied="error" in request.query_params)
        return RedirectResponse("/memory/carolina", status_code=303,
                                headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})
    except Exception as exc:
        response = failure(exc)
        response.headers["Referrer-Policy"] = "no-referrer"
        return response


@router.post("/read")
async def google_read(body: GoogleReadRequest, request: Request, member: MemberDep):
    try:
        require_enabled()
        require_origin(request)
        # Fetches write only to isolated analytics cache, never to shared memory.
        return success(await studio_service().read(member.workspace_id, member.user_id, body))
    except Exception as exc:
        return failure(exc)


@router.post("/disconnect")
async def google_disconnect(request: Request, member: MemberDep):
    try:
        require_enabled()
        require_manage(member)
        require_origin(request)
        await studio_service().disconnect(member.workspace_id, member.user_id)
        return success({"disconnected": True, "google_grant_revoked": False,
                        "message": "Conexión local eliminada. Puedes retirar el consentimiento en tu cuenta de Google. El histórico se conserva."})
    except Exception as exc:
        return failure(exc)

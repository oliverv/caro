import asyncio
import time
import hashlib
import httpx
from typing import Optional
from fastapi import HTTPException, Cookie, Request
from pydantic import BaseModel
from app.config import settings

class MemberContext(BaseModel):
    uid: int
    display_name: str
    email: str
    role: str
    workspace_id: int
    personal_workspace_id: Optional[int]
    memlord_session: str

class AuthSession(BaseModel):
    member_context: MemberContext
    memlord_session: str

# Shared HTTP client — reused across all requests for connection pooling
_http_client = httpx.AsyncClient(timeout=10.0)

# Simple in-memory cache for session verification
_session_cache = {}
_CACHE_TTL = 60

async def authenticate_user(email: str, password: str) -> AuthSession:
    # Send login request to Memlord
    response = await _http_client.post(
        f"{settings.MEMLORD_BASE_URL}/memory/carolina/login",
        data={
            "email": email,
            "password": password,
            "next": "/memory/carolina"
        },
        follow_redirects=False
    )

    # Check for memlord_session cookie in the 303 redirect
    memlord_session = response.cookies.get("memlord_session")

    if not memlord_session:
        raise HTTPException(status_code=401, detail="Credenciales inválidas")

    ctx = await verify_member_session(memlord_session)
    return AuthSession(member_context=ctx, memlord_session=memlord_session)

async def verify_member_session(cookie_token: str) -> MemberContext:
    if not cookie_token:
        raise HTTPException(status_code=401, detail="No session token")

    cache_key = hashlib.sha256(cookie_token.encode()).hexdigest()
    cached = _session_cache.get(cache_key)
    if cached and time.time() - cached['time'] < _CACHE_TTL:
        return cached['ctx']

    try:
        # Extract uid from memlord_session prefix {uid}:{timestamp}:{sig}
        parts = cookie_token.split(":")
        if len(parts) >= 3:
            uid = int(parts[0])
        else:
            raise ValueError("Invalid session token format")

        cookies = {"memlord_session": cookie_token}

        # Fire profile and workspaces requests in parallel
        profile_resp, ws_resp = await asyncio.gather(
            _http_client.get(f"{settings.MEMLORD_BASE_URL}/api/profile", cookies=cookies),
            _http_client.get(f"{settings.MEMLORD_BASE_URL}/api/workspaces", cookies=cookies),
        )

        if profile_resp.status_code != 200:
            raise HTTPException(status_code=401, detail="Sesión inválida")
        profile_data = profile_resp.json()

        if ws_resp.status_code != 200:
            raise HTTPException(status_code=401, detail="Error al cargar espacios")
        workspaces = ws_resp.json()

        # Verify workspace 17 (carolinabarcellona)
        target_ws = next((w for w in workspaces if w["id"] == settings.CAROLINA_WORKSPACE_ID), None)
        if not target_ws:
            raise HTTPException(status_code=403, detail="No tienes acceso a este espacio.")

        # Find personal workspace
        personal_ws = next((w for w in workspaces if w.get("is_personal")), None)
        personal_ws_id = personal_ws["id"] if personal_ws else None

        ctx = MemberContext(
            uid=uid,
            display_name=profile_data.get("display_name", ""),
            email=profile_data.get("email", ""),
            role=target_ws.get("role", "member"),
            workspace_id=settings.CAROLINA_WORKSPACE_ID,
            personal_workspace_id=personal_ws_id,
            memlord_session=cookie_token
        )

        # Cache it
        _session_cache[cache_key] = {'time': time.time(), 'ctx': ctx}
        return ctx

    except Exception as e:
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(status_code=401, detail="Sesión inválida o expirada")

async def get_optional_member(request: Request, memlord_session: Optional[str] = Cookie(None)) -> Optional[MemberContext]:
    if not memlord_session:
        return None
    try:
        member = await verify_member_session(memlord_session)
        request.state.carolina_user_id = member.uid
        return member
    except HTTPException:
        return None

async def get_member(request: Request, memlord_session: Optional[str] = Cookie(None)) -> MemberContext:
    if not memlord_session:
        raise HTTPException(status_code=303, headers={"Location": "/memory/carolina/login"})
    try:
        member = await verify_member_session(memlord_session)
        request.state.carolina_user_id = member.uid
        return member
    except HTTPException:
        raise HTTPException(status_code=303, headers={"Location": "/memory/carolina/login"})


async def get_member_api(request: Request, memlord_session: Optional[str] = Cookie(None)) -> MemberContext:
    """API/XHR variant of get_member: 401 instead of a 303 redirect.

    Page routes keep the redirect-to-login contract; JSON endpoints under
    /api/* should signal the missing session with an explicit 401 so the
    frontend does not have to sniff response.redirected.
    """
    if not memlord_session:
        raise HTTPException(status_code=401, detail="Authentication required")
    try:
        member = await verify_member_session(memlord_session)
        request.state.carolina_user_id = member.uid
        return member
    except HTTPException:
        raise HTTPException(status_code=401, detail="Invalid or expired session")

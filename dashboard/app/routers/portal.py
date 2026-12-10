from typing import Optional
from fastapi import APIRouter, Request, Response, Depends, Form, Cookie, HTTPException, UploadFile, File
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from app.services.local_store import local_store
from app.auth import authenticate_user, verify_member_session, MemberContext, get_member, get_member_api, get_optional_member
from app.services.memlord_client import memlord_client, _http_client
from app.config import settings

router = APIRouter()
from app.i18n.portal import locale_context
templates = Jinja2Templates(directory="app/templates", context_processors=[locale_context])


@router.get("/", include_in_schema=False)
async def root():
    return RedirectResponse(url="/memory/carolina")

@router.get("/memory/carolina", response_class=HTMLResponse)
async def inicio(request: Request, member: MemberContext = Depends(get_member)):
    return templates.TemplateResponse(
        request=request,
        name="carolina/inicio.html", 
        context={
            "display_name": member.display_name,
            "role": member.role,
            "personal_workspace_id": member.personal_workspace_id
        }
    )

@router.get("/memory/carolina/login", response_class=HTMLResponse)
async def login_get(request: Request, member: Optional[MemberContext] = Depends(get_optional_member)):
    if member:
        return RedirectResponse(url="/memory/carolina")
    return templates.TemplateResponse(
        request=request,
        name="carolina/login.html", 
        context={
            "whats_new": []
        }
    )

@router.post("/memory/carolina/login")
async def login_post(request: Request, email: str = Form(...), password: str = Form(...)):
    try:
        auth_session = await authenticate_user(email, password)
        resp = RedirectResponse(url="/memory/carolina", status_code=303)
        resp.set_cookie("memlord_session", auth_session.memlord_session, httponly=True)
        return resp
    except HTTPException as e:
        return templates.TemplateResponse(
            request=request,
            name="carolina/login.html", 
            context={
                "error": e.detail,
                "whats_new": []
            }
        )

@router.get("/memory/carolina/logout")
async def logout(memlord_session: Optional[str] = Cookie(None)):
    # Evict the cached session so a re-login after logout fetches a fresh context.
    if memlord_session:
        import hashlib
        from app.auth import _session_cache
        cache_key = hashlib.sha256(memlord_session.encode()).hexdigest()
        _session_cache.pop(cache_key, None)
    resp = RedirectResponse(url="/memory/carolina/login", status_code=303)
    resp.delete_cookie("memlord_session", path="/")
    return resp

@router.get("/memory/carolina/memorias", response_class=HTMLResponse)
async def memorias(request: Request, member: MemberContext = Depends(get_member)):
    return templates.TemplateResponse(
        request=request,
        name="carolina/memorias.html",
        context={
            "display_name": member.display_name,
            "role": member.role,
            "workspace_id": member.workspace_id,
            "personal_workspace_id": member.personal_workspace_id,
            "current_user_id": member.uid,
        }
    )

@router.get("/memory/carolina/memorias/{memory_id}", response_class=HTMLResponse)
async def memoria_detalle(request: Request, memory_id: int, member: MemberContext = Depends(get_member)):
    return templates.TemplateResponse(
        request=request,
        name="carolina/memoria_detalle.html", 
        context={
            "memory_id": memory_id,
            "display_name": member.display_name,
            "role": member.role,
            "personal_workspace_id": member.personal_workspace_id
        }
    )

@router.get("/memory/carolina/documentos", response_class=HTMLResponse)
async def documentos(request: Request, member: MemberContext = Depends(get_member)):
    return templates.TemplateResponse(
        request=request,
        name="carolina/documentos.html", 
        context={
            "display_name": member.display_name,
            "role": member.role,
            "personal_workspace_id": member.personal_workspace_id
        }
    )

@router.get("/memory/carolina/graficas", response_class=HTMLResponse)
async def graficas(request: Request, member: MemberContext = Depends(get_member)):
    return templates.TemplateResponse(
        request=request,
        name="carolina/graficas.html", 
        context={
            "display_name": member.display_name,
            "role": member.role,
            "personal_workspace_id": member.personal_workspace_id
        }
    )

@router.get("/memory/carolina/grafo", response_class=HTMLResponse)
async def grafo(request: Request, member: MemberContext = Depends(get_member)):
    return templates.TemplateResponse(
        request=request,
        name="carolina/grafo.html", 
        context={
            "display_name": member.display_name,
            "role": member.role,
            "personal_workspace_id": member.personal_workspace_id
        }
    )

@router.get("/memory/carolina/configuracion", response_class=HTMLResponse)
async def configuracion(request: Request, member: MemberContext = Depends(get_member)):
    return templates.TemplateResponse(
        request=request,
        name="carolina/configuracion.html", 
        context={
            "display_name": member.display_name,
            "role": member.role,
            "personal_workspace_id": member.personal_workspace_id
        }
    )

@router.get("/memory/carolina/keto-coach", response_class=HTMLResponse)
async def keto_coach(request: Request, member: MemberContext = Depends(get_member)):
    return templates.TemplateResponse(
        request=request,
        name="carolina/keto_coach.html",
        context={
            "display_name": member.display_name,
            "role": member.role,
            "personal_workspace_id": member.personal_workspace_id
        }
    )

@router.get("/memory/carolina/inteligencia", response_class=HTMLResponse)
async def inteligencia(request: Request, member: MemberContext = Depends(get_member)):
    return templates.TemplateResponse(
        request=request,
        name="carolina/inteligencia.html", 
        context={
            "display_name": member.display_name,
            "role": member.role,
            "personal_workspace_id": member.personal_workspace_id
        }
    )

# Legacy modules that will be replaced
@router.get("/memory/carolina/tareas", response_class=HTMLResponse)
async def tareas(request: Request, member: MemberContext = Depends(get_member)):
    return templates.TemplateResponse(
        request=request,
        name="carolina/tareas.html",
        context={
            "display_name": member.display_name,
            "role": member.role,
            "workspace_id": member.workspace_id,
            "personal_workspace_id": member.personal_workspace_id,
            "current_user_id": member.uid,
        }
    )

@router.get("/memory/carolina/notas", response_class=HTMLResponse)
async def notas(request: Request, member: MemberContext = Depends(get_member)):
    return templates.TemplateResponse(
        request=request,
        name="carolina/notas.html",
        context={
            "display_name": member.display_name,
            "role": member.role,
            "workspace_id": member.workspace_id,
            "personal_workspace_id": member.personal_workspace_id,
            "current_user_id": member.uid,
        }
    )

@router.get("/memory/carolina/anadir", response_class=HTMLResponse)
async def anadir(request: Request, member: MemberContext = Depends(get_member)):
    return templates.TemplateResponse(
        request=request,
        name="carolina/anadir.html",
        context={
            "display_name": member.display_name,
            "role": member.role,
            "workspace_id": member.workspace_id,
            "personal_workspace_id": member.personal_workspace_id,
            "current_user_id": member.uid,
        }
    )

@router.get("/memory/carolina/subir", response_class=HTMLResponse)
async def subir(request: Request, member: MemberContext = Depends(get_member)):
    return templates.TemplateResponse(
        request=request,
        name="carolina/subir.html", 
        context={
            "display_name": member.display_name,
            "role": member.role,
            "personal_workspace_id": member.personal_workspace_id
        }
    )

from typing import Literal
from pydantic import BaseModel


def _coerce_int(value) -> int | None:
    """Best-effort int conversion for upstream ids; None on drift."""
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


class MemoriesRequest(BaseModel):
    page: int = 1
    page_size: int = 50
    scope: Literal["project", "personal"] = "project"
    created_by_user_id: Optional[int] = None
    memory_type: Optional[str] = None
    tag: Optional[str] = None
    q: Optional[str] = None

@router.post("/memory/carolina/api/memories")
async def api_memories(req: MemoriesRequest, member: MemberContext = Depends(get_member_api)):
    return await memlord_client.list_memories(
        ctx=member,
        scope=req.scope,
        page=req.page,
        page_size=req.page_size,
        created_by_user_id=req.created_by_user_id,
        memory_type=req.memory_type,
        tag=req.tag,
        q=req.q
    )

@router.get("/api/memories/{ws_id}/{memory_id}")
async def api_memory_detail(ws_id: int, memory_id: int, member: MemberContext = Depends(get_member_api)):
    # Detail proxy ensures proper workspace access
    if ws_id != settings.CAROLINA_WORKSPACE_ID and ws_id != member.personal_workspace_id:
        raise HTTPException(status_code=403, detail="Access denied to this workspace")
    return await memlord_client.get_memory_detail(member, memory_id)

@router.get("/memory/carolina/api/memories/{memory_id}")
async def api_memory_detail_portal(memory_id: int, member: MemberContext = Depends(get_member_api)):
    return await memlord_client.get_memory_detail(member, memory_id)

@router.get("/memory/carolina/api/documents")
async def api_documents(scope: Literal["project", "personal"] = "project", member: MemberContext = Depends(get_member_api)):
    if scope == "personal" and not member.personal_workspace_id:
        return {"items": []}
    response = await _http_client.get(
        f"{settings.MEMLORD_BASE_URL}/memory/carolina/api/documents",
        params={"scope": scope}, cookies={"memlord_session": member.memlord_session})
    if response.status_code == 404:
        # Upstream endpoint not available; return empty list rather than surfacing an error.
        return {"items": []}
    if response.status_code != 200:
        raise HTTPException(status_code=response.status_code, detail="Could not load documents")
    items = response.json().get("items", [])
    if not isinstance(items, list):
        items = []
    for item in items:
        if not isinstance(item, dict):
            continue
        memory_id = _coerce_int(item.get("memory_id"))
        attachment_id = _coerce_int(item.get("id"))
        if memory_id is None or attachment_id is None:
            # Upstream shape drift: no synthesizable download URL.
            item.pop("download_url", None)
            continue
        item["download_url"] = f"/api/attachments/memories/{memory_id}/attachments/{attachment_id}/download"
    return {"items": items}


@router.get("/api/attachments/memories/{memory_id}/attachments")
async def api_attachments(memory_id: int, member: MemberContext = Depends(get_member_api)):
    return await memlord_client.list_attachments(member, memory_id)

@router.get("/api/attachments/memories/{memory_id}/attachments/{attachment_id}/download")
async def api_attachment_download(memory_id: int, attachment_id: int, member: MemberContext = Depends(get_member_api)):
    from fastapi.responses import StreamingResponse
    from app.services.memlord_client import _http_client
    from starlette.background import BackgroundTask
    attachments = await memlord_client.list_attachments(member, memory_id)
    if not any(str(item.get("id")) == str(attachment_id) for item in attachments):
        raise HTTPException(status_code=404, detail="Attachment not found")
    # Proxy download streaming using the shared client
    cookies = {"memlord_session": member.memlord_session}
    url = f"{settings.MEMLORD_BASE_URL}/api/attachments/{attachment_id}/download"
    req = _http_client.build_request("GET", url, cookies=cookies)
    resp = await _http_client.send(req, stream=True)
    if resp.status_code != 200:
        await resp.aclose()
        raise HTTPException(status_code=resp.status_code, detail="Error fetching file")

    return StreamingResponse(
        resp.aiter_raw(),
        media_type=resp.headers.get("content-type"),
        headers={"Content-Disposition": resp.headers.get("content-disposition", "attachment"), "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox; default-src 'none'"},
        background=BackgroundTask(resp.aclose)
    )


# Server-side upload guardrails: nothing larger than this is proxied to
# Memlord, and only these content types are accepted (the UI's file picker
# accepts pdf, images, text and json; the prefixes below cover that set).
_ALLOWED_UPLOAD_TYPES = (
    "image/", "video/", "audio/", "text/",
    "application/pdf", "application/json", "application/zip",
    "application/x-zip-compressed", "application/msword",
    "application/vnd.openxmlformats-officedocument",
    "application/vnd.ms-excel", "application/octet-stream",
)
_UPLOAD_CHUNK = 1024 * 1024


def _upload_allowed(content_type: str | None) -> bool:
    if not content_type:
        return False
    ctype = content_type.split(";")[0].strip().lower()
    return any(ctype == p or (p.endswith("/") and ctype.startswith(p)) for p in _ALLOWED_UPLOAD_TYPES)


@router.post("/api/attachments/memories/{memory_id}/attachments")
async def api_attachment_upload(memory_id: int, file: UploadFile = File(...), member: MemberContext = Depends(get_member_api)):
    """Upload an attachment to a memory."""
    await memlord_client.get_memory_detail(member, memory_id)
    from app.services.memlord_client import _http_client

    if not _upload_allowed(file.content_type):
        raise HTTPException(status_code=415, detail=f"Unsupported file type: {file.content_type or 'unknown'}")

    max_bytes = settings.CAROLINA_MAX_UPLOAD_MB * 1024 * 1024
    size = getattr(file, "size", None)
    if size is not None and size > max_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"File too large: {size} bytes exceeds the {settings.CAROLINA_MAX_UPLOAD_MB} MB limit",
        )

    cookies = {"memlord_session": member.memlord_session}
    url = f"{settings.MEMLORD_BASE_URL}/api/attachments/memories/{memory_id}/attachments"

    # Buffer the upload bounded by the size cap so oversized streams are
    # rejected before a single byte is proxied upstream.
    chunks: list[bytes] = []
    received = 0
    while True:
        chunk = await file.read(_UPLOAD_CHUNK)
        if not chunk:
            break
        received += len(chunk)
        if received > max_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"File too large: exceeds the {settings.CAROLINA_MAX_UPLOAD_MB} MB limit",
            )
        chunks.append(chunk)
    body = b"".join(chunks)

    form_data = {"file": (file.filename, body, file.content_type)}

    resp = await _http_client.post(url, files=form_data, cookies=cookies)

    if resp.status_code not in (200, 201):
        raise HTTPException(status_code=resp.status_code, detail="Failed to upload attachment")

    return resp.json()


@router.get("/memory/carolina/api/graph")
async def api_graph(
    scope: Literal["project", "personal"] = "project", 
    include_documents: bool = False, 
    include_kg: bool = False, 
    include_semantic: bool = False,
    similarity_threshold: float = 0.72,
    member: MemberContext = Depends(get_member_api)
):
    return await memlord_client.get_graph(
        ctx=member,
        scope=scope,
        include_documents=include_documents,
        include_kg=include_kg,
        include_semantic=include_semantic,
        similarity_threshold=similarity_threshold
    )

class MemoryCreateRequest(BaseModel):
    """Whitelisted payload for memory creation (replaces raw request.json())."""
    name: str | None = None
    title: str | None = None
    content: str = ""
    scope: Literal["project", "personal"] = "project"
    workspace_id: int | None = None
    memory_type: str = "fact"
    tags: list[str] = []
    metadata: dict = {}


class MemoryUpdateRequest(BaseModel):
    """Updatable fields only — never forward arbitrary PUT keys upstream."""
    name: str | None = None
    content: str | None = None
    tags: list[str] | None = None
    memory_type: str | None = None
    metadata: dict | None = None


@router.post("/api/memories/create")
async def api_create_memory(body: MemoryCreateRequest, member: MemberContext = Depends(get_member_api)):
    """Create a new memory via Memlord REST API."""
    memlord_client.require_memory_write_enabled()

    # Determine workspace ID
    ws_id = body.workspace_id
    if not ws_id:
        ws_id = settings.CAROLINA_WORKSPACE_ID if body.scope == "project" else member.personal_workspace_id

    # Verify workspace access (Carolina, personal, or any workspace the member belongs to)
    await _require_workspace_access(ws_id, member)
    # Match Memlord's CreateMemoryRequest contract.
    payload = {
        "name": body.name or body.title or "",
        "content": body.content,
        "workspace_id": ws_id,
        "memory_type": body.memory_type,
        "tags": body.tags,
    }
    if body.metadata:
        payload["metadata"] = body.metadata

    cookies = {"memlord_session": member.memlord_session}
    url = f"{settings.MEMLORD_BASE_URL}/api/memories/create"

    resp = await _http_client.post(url, json=payload, cookies=cookies)

    if resp.status_code not in (200, 201):
        raise HTTPException(status_code=resp.status_code, detail=resp.text)

    return resp.json()


@router.put("/api/memories/{ws_id}/{memory_id}")
async def api_update_memory(ws_id: int, memory_id: int, body: MemoryUpdateRequest, member: MemberContext = Depends(get_member_api)):
    """Update a memory via Memlord REST API (proxied, field-whitelisted)."""
    memlord_client.require_memory_write_enabled()
    # Verify workspace access
    if ws_id != settings.CAROLINA_WORKSPACE_ID and ws_id != member.personal_workspace_id:
        raise HTTPException(status_code=403, detail="Access denied to this workspace")

    updates = body.model_dump(exclude_none=True)
    if not updates:
        raise HTTPException(status_code=422, detail="No updatable fields provided")
    cookies = {"memlord_session": member.memlord_session}

    # Direct REST API call to memlord
    url = f"{settings.MEMLORD_BASE_URL}/api/memories/{ws_id}/{memory_id}"
    resp = await _http_client.put(url, json=updates, cookies=cookies)

    if resp.status_code != 200:
        raise HTTPException(status_code=resp.status_code, detail=resp.text)

    return resp.json()


@router.get("/api/tags")
async def api_tags(member: MemberContext = Depends(get_member_api)):
    """Get the tags used in the Carolina workspace.

    Proxies Memlord's real tag route (``/api/tags-manage/list``, verified
    live); the legacy ``/api/tags`` upstream path 404s. The upstream returns
    tags across every workspace the member can access, so filter to the
    Carolina workspace (plus personal-scope tags carry no workspace id).
    """
    cookies = {"memlord_session": member.memlord_session}
    url = f"{settings.MEMLORD_BASE_URL}/api/tags-manage/list"
    resp = await _http_client.get(url, cookies=cookies)
    if resp.status_code != 200:
        raise HTTPException(status_code=resp.status_code, detail="Could not load tags")
    try:
        raw = resp.json().get("tags", [])
    except ValueError:
        raw = []
    tags = []
    for tag in raw:
        if not isinstance(tag, dict) or not tag.get("name"):
            continue
        ws_id = tag.get("workspace_id")
        if ws_id is not None and ws_id != settings.CAROLINA_WORKSPACE_ID:
            continue
        tags.append({"name": tag["name"], "memory_count": tag.get("memory_count", 0)})
    tags.sort(key=lambda t: -t["memory_count"])
    return {"tags": tags}


# ── Workspace and project management ──────────────────────────────────────

class WorkspaceCreateRequest(BaseModel):
    name: str
    description: str = ""


class ProjectCreateRequest(BaseModel):
    name: str
    workspace_id: int
    description: str = ""


@router.get("/api/workspaces/list")
async def api_list_workspaces(member: MemberContext = Depends(get_member_api)):
    """List all workspaces the authenticated member can access."""
    cookies = {"memlord_session": member.memlord_session}
    resp = await _http_client.get(f"{settings.MEMLORD_BASE_URL}/api/workspaces", cookies=cookies)
    if resp.status_code != 200:
        raise HTTPException(status_code=resp.status_code, detail="Could not load workspaces")
    return resp.json()


def _slugify(name: str) -> str:
    import re, unicodedata
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")[:60]


async def _require_workspace_access(workspace_id: int, member: MemberContext) -> None:
    """The member must see the workspace in their own Memlord workspace list."""
    if workspace_id in (settings.CAROLINA_WORKSPACE_ID, member.personal_workspace_id):
        return
    resp = await _http_client.get(f"{settings.MEMLORD_BASE_URL}/api/workspaces",
                                  cookies={"memlord_session": member.memlord_session})
    if resp.status_code == 200:
        data = resp.json()
        items = data if isinstance(data, list) else data.get("items") or data.get("workspaces") or []
        if any(int(w.get("id", -1)) == workspace_id for w in items):
            return
    raise HTTPException(status_code=403, detail="Access denied to this workspace")


def _require_same_origin(request: Request) -> None:
    """CSRF guard: validate the per-session HMAC token from the meta tag.

    The token is generated by locale_context from the memlord_session cookie
    and embedded as <meta name="csrf-token"> at render time.  The frontend
    sends it as the X-CSRF-Token header on every mutating fetch call.

    Falls back gracefully for browsers (Safari) that omit Origin on same-site
    POST: Origin/Referer are no longer used so no-Origin requests are accepted
    as long as the token is correct.
    """
    from app.i18n.portal import verify_csrf_token
    session_cookie = request.cookies.get("memlord_session")
    token = request.headers.get("x-csrf-token")
    if not verify_csrf_token(session_cookie, token):
        raise HTTPException(status_code=403, detail="Invalid or missing CSRF token")


@router.post("/api/workspaces/create")
async def api_create_workspace(body: WorkspaceCreateRequest, request: Request, member: MemberContext = Depends(get_member_api)):
    """Create a new workspace via Memlord REST API."""
    _require_same_origin(request)
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Workspace name is required")
    cookies = {"memlord_session": member.memlord_session}
    payload = {"name": name}
    if body.description:
        payload["description"] = body.description.strip()
    resp = await _http_client.post(
        f"{settings.MEMLORD_BASE_URL}/api/workspaces",
        json=payload,
        cookies=cookies,
    )
    if resp.status_code not in (200, 201):
        raise HTTPException(status_code=resp.status_code, detail=resp.text)
    return resp.json()


@router.get("/api/workspaces/{workspace_id}/projects")
async def api_list_projects(workspace_id: int, member: MemberContext = Depends(get_member_api)):
    """List projects (named project:<slug> tags) within a workspace."""
    await _require_workspace_access(workspace_id, member)
    return {"items": local_store.list_projects(workspace_id)}


@router.post("/api/workspaces/{workspace_id}/projects")
async def api_create_project(workspace_id: int, body: ProjectCreateRequest, request: Request, member: MemberContext = Depends(get_member_api)):
    """Create a project in a workspace.

    Memlord has no project entity, so a project is a named tag
    (project:<slug>) stored in the dashboard DB; memories are filed under it
    by tag.
    """
    _require_same_origin(request)
    name = body.name.strip()
    slug = _slugify(name)
    if not name or not slug:
        raise HTTPException(status_code=422, detail="Project name is required")
    await _require_workspace_access(workspace_id, member)
    item = local_store.create_project(workspace_id, name[:80], slug, (body.description or "").strip()[:200] or None, member.uid)
    if item is None:
        raise HTTPException(status_code=409, detail="Ya existe un proyecto con ese nombre en este workspace")
    return item



@router.get("/api/config/overview")
async def api_config_overview(member: MemberContext = Depends(get_member_api)):
    """Status of every integration for the Configuración page. Booleans and
    public endpoints only; never secrets."""
    import asyncio, time as _time
    from app.services import composio_service

    async def probe(url: str) -> dict:
        start = _time.perf_counter()
        try:
            r = await _http_client.get(url, timeout=3)
            return {"ok": r.status_code < 500, "code": r.status_code, "ms": round((_time.perf_counter() - start) * 1000)}
        except Exception as exc:
            return {"ok": False, "error": type(exc).__name__}

    memlord, openshorts = await asyncio.gather(
        probe(f"{settings.MEMLORD_BASE_URL}/health"),
        probe(f"{settings.OPENSHORTS_API_URL}/health"),
    )
    google_token = (settings.CAROLINA_DASHBOARD_DATA_DIR / "google_token.json").exists()
    secret = lambda v: bool(v.get_secret_value())
    google_ok = settings.CAROLINA_GOOGLE_ENABLED and bool(settings.CAROLINA_GOOGLE_CLIENT_ID) and secret(settings.CAROLINA_GOOGLE_CLIENT_SECRET)
    items = [
        {"key": "memlord", "name": "Memlord", "detail": "Memorias, documentos y grafo",
         "state": "ok" if memlord["ok"] else "down", "info": memlord,
         "extra": {"Escritura de memorias": "activada" if settings.CAROLINA_MEMORY_WRITE_ENABLED else "solo lectura",
                   "Workspace": f"{settings.CAROLINA_WORKSPACE_NAME} (#{settings.CAROLINA_WORKSPACE_ID})"}},
        {"key": "assistant", "name": "Asistente AI", "detail": "Chat con memorias",
         "state": "ok" if secret(settings.CAROLINA_LLM_API_KEY) or settings.CAROLINA_LLM_PROVIDER == "ollama" else "off",
         "extra": {"Proveedor": settings.CAROLINA_LLM_PROVIDER, "Modelo": settings.CAROLINA_LLM_MODEL}},
        {"key": "voice", "name": "Voz (Deepgram)", "detail": "Llamada de voz y dictado",
         "state": "ok" if secret(settings.DEEPGRAM_API_KEY) else "off",
         "extra": {"Voz ES": settings.DEEPGRAM_VOICE_ES, "Voz EN": settings.DEEPGRAM_VOICE_EN}},
        {"key": "mira", "name": "Mira (videollamada)", "detail": "Persona en vídeo con Nuance Live",
         "state": "ok" if secret(settings.NUANCE_API_KEY) else "off",
         "extra": {"Persona": settings.NUANCE_PERSONA_ID or "por defecto"}, "href": "/memory/carolina/videollamada"},
        {"key": "google", "name": "Google Studio", "detail": "YouTube y analítica",
         "state": ("ok" if google_token else "pending") if google_ok else "off",
         "extra": {"Conexión": "conectado" if google_token else "sin conectar"}, "href": "#google-studio"},
        {"key": "composio", "name": "Composio", "detail": "Redes sociales y apps conectadas",
         "state": "ok" if composio_service.is_configured() else "off", "href": "#composio"},
        {"key": "openshorts", "name": "OpenShorts", "detail": "Estudio de vídeo",
         "state": "ok" if openshorts["ok"] else "down", "info": openshorts},
    ]
    return {"items": items, "user": {"name": member.display_name, "role": member.role},
            "public_url": settings.CAROLINA_PUBLIC_URL}



class EnrichRequest(BaseModel):
    content: str
    name: str = ""
    tags: list[str] = []


_MEMORY_TYPES = ("fact", "decision", "insight", "preference", "instruction", "feedback")


@router.post("/api/memories/enrich")
async def api_enrich_memory(body: EnrichRequest, request: Request, member: MemberContext = Depends(get_member_api)):
    """AI suggestions for a draft memory: slug title, type, tags, summary,
    and a cleaned-up version of the text. Nothing is saved."""
    import json as _json, re as _re
    from app.services.llm_provider import create_llm_provider, LLMMessage
    _require_same_origin(request)
    content = body.content.strip()
    if len(content) < 20:
        raise HTTPException(status_code=422, detail="Escribe al menos unas frases para enriquecer.")
    system = (
        "You help file personal knowledge memories. Reply with ONLY a JSON object, no prose, with keys: "
        '"title" (a short natural title, 3-9 words, sentence case, in the language of the text), '
        f'"type" (one of {", ".join(_MEMORY_TYPES)}), '
        '"tags" (3-6 short lowercase tags, no #), '
        '"summary" (one sentence, same language as the text), '
        '"improved" (the text rewritten clearer and well structured, same language and meaning, keep every fact, '
        "names and dates; use short paragraphs or bullet points)."
    )
    user = f"Existing title: {body.name or '-'}\nExisting tags: {', '.join(body.tags) or '-'}\n\nText:\n{content[:8000]}"
    try:
        provider = create_llm_provider()
        resp = await provider.chat([LLMMessage(role="system", content=system), LLMMessage(role="user", content=user)],
                                   temperature=0.3, max_tokens=1800)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"El asistente AI no está disponible: {type(exc).__name__}")
    match = _re.search(r"\{.*\}", resp.content, _re.S)
    try:
        data = _json.loads(match.group(0) if match else resp.content)
    except Exception:
        raise HTTPException(status_code=502, detail="La respuesta del asistente no fue válida. Inténtalo otra vez.")
    title = " ".join(str(data.get("title") or "").split())[:90].strip(" .")
    mtype = data.get("type") if data.get("type") in _MEMORY_TYPES else None
    tags = [_slugify(str(t))[:30] for t in (data.get("tags") or []) if str(t).strip()][:6]
    return {
        "title": title or None,
        "type": mtype,
        "tags": [t for t in tags if t],
        "summary": str(data.get("summary") or "")[:300] or None,
        "improved": str(data.get("improved") or "")[:10000] or None,
    }

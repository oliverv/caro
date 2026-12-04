from typing import Optional
from fastapi import APIRouter, Request, Response, Depends, Form, Cookie, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from app.auth import authenticate_user, verify_member_session, MemberContext, get_member, get_optional_member
from app.services.memlord_client import memlord_client
from app.config import settings

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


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
async def logout():
    resp = RedirectResponse(url="/memory/carolina/login", status_code=303)
    resp.delete_cookie("memlord_session")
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

class MemoriesRequest(BaseModel):
    page: int = 1
    page_size: int = 50
    scope: Literal["project", "personal"] = "project"
    created_by_user_id: Optional[int] = None
    memory_type: Optional[str] = None
    tag: Optional[str] = None
    q: Optional[str] = None

@router.post("/memory/carolina/api/memories")
async def api_memories(req: MemoriesRequest, member: MemberContext = Depends(get_member)):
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
async def api_memory_detail(ws_id: int, memory_id: int, member: MemberContext = Depends(get_member)):
    # Detail proxy ensures proper workspace access
    if ws_id != settings.CAROLINA_WORKSPACE_ID and ws_id != member.personal_workspace_id:
        raise HTTPException(status_code=403, detail="Access denied to this workspace")
    return await memlord_client.get_memory_detail(member, memory_id)

@router.get("/memory/carolina/api/memories/{memory_id}")
async def api_memory_detail_portal(memory_id: int, member: MemberContext = Depends(get_member)):
    return await memlord_client.get_memory_detail(member, memory_id)

@router.get("/api/attachments/memories/{memory_id}/attachments")
async def api_attachments(memory_id: int, member: MemberContext = Depends(get_member)):
    return await memlord_client.list_attachments(member, memory_id)

@router.get("/api/attachments/memories/{memory_id}/attachments/{attachment_id}/download")
async def api_attachment_download(memory_id: int, attachment_id: int, member: MemberContext = Depends(get_member)):
    from fastapi.responses import StreamingResponse
    from app.services.memlord_client import _http_client
    # Proxy download streaming using the shared client
    cookies = {"memlord_session": member.memlord_session}
    url = f"{settings.MEMLORD_BASE_URL}/api/attachments/memories/{memory_id}/attachments/{attachment_id}/download"
    req = _http_client.build_request("GET", url, cookies=cookies)
    resp = await _http_client.send(req, stream=True)
    if resp.status_code != 200:
        await resp.aread()
        raise HTTPException(status_code=resp.status_code, detail="Error fetching file")

    return StreamingResponse(
        resp.aiter_raw(),
        media_type=resp.headers.get("content-type"),
        headers={"Content-Disposition": resp.headers.get("content-disposition", "")}
    )

@router.get("/memory/carolina/api/graph")
async def api_graph(
    scope: Literal["project", "personal"] = "project", 
    include_documents: bool = False, 
    include_kg: bool = False, 
    include_semantic: bool = False,
    similarity_threshold: float = 0.72,
    member: MemberContext = Depends(get_member)
):
    return await memlord_client.get_graph(
        ctx=member,
        scope=scope,
        include_documents=include_documents,
        include_kg=include_kg,
        include_semantic=include_semantic,
        similarity_threshold=similarity_threshold
    )

@router.post("/api/memories/create")
async def api_create_memory(member: MemberContext = Depends(get_member)):
    # Check guard
    memlord_client.require_memory_write_enabled()
    # (Proxy to memlord if it was implemented)
    raise HTTPException(status_code=501, detail="Not fully implemented in proxy yet")


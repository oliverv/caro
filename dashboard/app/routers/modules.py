from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from typing import Dict, Any, List
from app.auth import get_member, MemberContext
from app.services.local_store import local_store
from pydantic import BaseModel

router = APIRouter()

# --- Tasks ---

class TaskCreate(BaseModel):
    title: str
    status: str
    priority: str
    assignee: str = None
    category: str = None
    due_date: str = None

@router.get("/api/dashboard/tasks")
async def list_tasks(member: MemberContext = Depends(get_member)):
    return {"ok": True, "items": local_store.list_tasks()}

@router.post("/api/dashboard/tasks")
async def create_task(task: TaskCreate, member: MemberContext = Depends(get_member)):
    item = local_store.create_task(task.model_dump())
    return {"ok": True, "item": item}

@router.put("/api/dashboard/tasks/{task_id}")
async def update_task(task_id: str, updates: Dict[str, Any], member: MemberContext = Depends(get_member)):
    item = local_store.update_task(task_id, updates)
    if not item:
        raise HTTPException(status_code=404, detail="Task not found")
    return {"ok": True, "item": item}


# --- Content ---

class ContentCreate(BaseModel):
    title: str
    pillar: str
    format: str
    status: str
    hook_text: str = None
    script_body: str = None
    cta: str = None

@router.get("/api/dashboard/content")
async def list_content(member: MemberContext = Depends(get_member)):
    return {"ok": True, "items": local_store.list_content()}

@router.post("/api/dashboard/content")
async def create_content(content: ContentCreate, member: MemberContext = Depends(get_member)):
    item = local_store.create_content(content.model_dump())
    return {"ok": True, "item": item}

@router.put("/api/dashboard/content/{content_id}")
async def update_content(content_id: str, updates: Dict[str, Any], member: MemberContext = Depends(get_member)):
    item = local_store.update_content(content_id, updates)
    if not item:
        raise HTTPException(status_code=404, detail="Content not found")
    return {"ok": True, "item": item}


# --- Video Jobs ---

class VideoJobCreate(BaseModel):
    source_video: str
    hook_text: str = None
    caption_style: str = None
    layout: str = "9:16 vertical"
    target_duration: int = None

@router.get("/api/dashboard/openshorts/status")
async def video_status(member: MemberContext = Depends(get_member)):
    import os
    from app.config import settings
    
    # Check if openshorts is running (mock for now)
    engine_online = False
    
    # List local videos
    assets_dir = settings.CAROLINA_ASSETS_DIR
    local_videos = []
    if assets_dir.exists():
        for file in assets_dir.glob("*.mp4"):
            local_videos.append(file.name)
            
    jobs = local_store.list_video_jobs()
    return {
        "ok": True,
        "engine_online": engine_online,
        "local_videos": local_videos,
        "jobs": jobs
    }

@router.post("/api/dashboard/openshorts/jobs")
async def create_video_job(job: VideoJobCreate, member: MemberContext = Depends(get_member)):
    item = local_store.create_video_job(job.model_dump())
    return {"ok": True, "job": item}


# --- UI Routes ---
from app.routers.portal import templates

@router.get("/memory/carolina/contenido", response_class=HTMLResponse)
async def contenido(request: Request, member: MemberContext = Depends(get_member)):
    return templates.TemplateResponse(
        request=request,
        name="carolina/contenido.html",
        context={
            "display_name": member.display_name,
            "role": member.role,
            "personal_workspace_id": member.personal_workspace_id
        }
    )

@router.get("/memory/carolina/video-studio", response_class=HTMLResponse)
async def video_studio(request: Request, member: MemberContext = Depends(get_member)):
    return templates.TemplateResponse(
        request=request,
        name="carolina/video_studio.html",
        context={
            "display_name": member.display_name,
            "role": member.role,
            "personal_workspace_id": member.personal_workspace_id
        }
    )

@router.get("/memory/carolina/biblioteca", response_class=HTMLResponse)
async def biblioteca(request: Request, member: MemberContext = Depends(get_member)):
    return templates.TemplateResponse(
        request=request,
        name="carolina/biblioteca.html",
        context={
            "display_name": member.display_name,
            "role": member.role,
            "personal_workspace_id": member.personal_workspace_id
        }
    )

@router.get("/memory/carolina/social", response_class=HTMLResponse)
async def social(request: Request, member: MemberContext = Depends(get_member)):
    return templates.TemplateResponse(
        request=request,
        name="carolina/social.html",
        context={
            "display_name": member.display_name,
            "role": member.role,
            "personal_workspace_id": member.personal_workspace_id
        }
    )

@router.get("/memory/carolina/videollamada", response_class=HTMLResponse)
async def videollamada(request: Request, member: MemberContext = Depends(get_member)):
    return templates.TemplateResponse(
        request=request,
        name="carolina/videollamada.html",
        context={
            "display_name": member.display_name,
            "role": member.role,
            "personal_workspace_id": member.personal_workspace_id
        }
    )

@router.get("/memory/carolina/asistente", response_class=HTMLResponse)
async def asistente(request: Request, member: MemberContext = Depends(get_member)):
    return templates.TemplateResponse(
        request=request,
        name="carolina/asistente.html",
        context={
            "display_name": member.display_name,
            "role": member.role,
            "personal_workspace_id": member.personal_workspace_id
        }
    )

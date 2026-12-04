"""Carolina Barcellona branded Memory Portal.

A branded interface to the existing `carolinabarcellona` workspace (id 17).
No new database, no new auth system — the standard session cookie plus a
workspace-17 membership check. All data flows through the existing
authenticated REST API, which already enforces workspace permissions.

Spanish-first UI. The underlying Memlord technology stays unobtrusive.
"""
import sqlalchemy as sa
from pydantic import BaseModel
from sqlalchemy import func
from typing import Literal

from memlord.models import Memory, User, Attachment
from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from starlette import status

from memlord.config import settings
from memlord.dao.user import UserDao
from memlord.dao.workspace import WorkspaceDao
from memlord.db import APISessionDep
from memlord.ui.utils import make_session_token, templates
from memlord.ui.carolina_intel import router as intel_api_router

CAROLINA_WORKSPACE_ID = 17

router = APIRouter(prefix="/memory/carolina")
# Mount the isolated Composio intel API under this router only.
# To disable: comment out this line. Zero effect on main Memlord.
router.include_router(intel_api_router)


async def _carolina_member(s, user_id: int) -> str | None:
    """Return the member's display name if they belong to workspace 17."""
    role = await WorkspaceDao(s, user_id).get_role(CAROLINA_WORKSPACE_ID, user_id)
    if role is None:
        return None
    user = await UserDao(s).get_by_id(user_id)
    return user.display_name if user else None


def _login_redirect(next_path: str) -> RedirectResponse:
    return RedirectResponse(f"/memory/carolina/login?next={next_path}", status_code=303)


async def _require_member(request: Request, s) -> tuple[int, str]:
    """Session cookie + workspace 17 membership. Returns (uid, display_name) or redirects."""
    from memlord.ui.utils import verify_session_token

    uid = verify_session_token(request.cookies.get("memlord_session", ""))
    if uid is None:
        raise HTTPException(
            status_code=status.HTTP_307_TEMPORARY_REDIRECT,
            headers={"Location": f"/memory/carolina/login?next={request.url.path}"},
        )
    name = await _carolina_member(s, uid)
    if name is None:
        raise HTTPException(status_code=403, detail="No tienes acceso a este espacio.")
    return uid, name


def _set_session(response, user_id: int) -> None:
    response.set_cookie(
        "memlord_session",
        make_session_token(user_id),
        httponly=True,
        samesite="lax",
        secure=settings.base_url.startswith("https"),
    )


# ── Auth ─────────────────────────────────────────────────────────────

@router.get("/login", response_class=HTMLResponse)
async def carolina_login(request: Request, s: APISessionDep, next: str = "/memory/carolina") -> HTMLResponse:
    """Login page — also shows today's new memories if any exist."""
    # Fetch today's new memories from the shared workspace to show as "what's new"
    from sqlalchemy import select
    from memlord.models import Memory, User as UserModel
    from datetime import datetime, timezone, timedelta
    today_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    whats_new = []
    try:
        rows = (
            await s.execute(
                select(Memory.id, Memory.name, Memory.created_at,
                       UserModel.display_name.label("contributor"),
                       UserModel.id.label("user_id"))
                .join(UserModel, Memory.created_by == UserModel.id)
                .where(Memory.workspace_id == CAROLINA_WORKSPACE_ID,
                       Memory.created_at >= today_start)
                .order_by(Memory.created_at.desc())
                .limit(5)
            )
        ).mappings().all()
        contributor_colors = {None: '#C7A46B'}
        color_pool = ['#B90040', '#C7A46B', '#5B7FBF']
        for row in rows:
            uid = row["user_id"]
            if uid not in contributor_colors:
                contributor_colors[uid] = color_pool[len(contributor_colors) % len(color_pool)]
            whats_new.append({
                "name": row["name"],
                "contributor": row["contributor"] or "—",
                "time": row["created_at"].strftime("%H:%M") if row["created_at"] else "",
                "color": contributor_colors[uid],
            })
    except Exception:
        pass
    return templates.TemplateResponse(
        request,
        "carolina/login.html",
        {"next": next, "error": None, "whats_new": whats_new},
    )


@router.post("/login", response_model=None)
async def carolina_login_post(
    request: Request,
    s: APISessionDep,
    email: str = Form(),
    password: str = Form(),
    next: str = Form(default="/memory/carolina"),
) -> RedirectResponse | HTMLResponse:
    user = await UserDao(s).authenticate(email, password)
    if user is None:
        return templates.TemplateResponse(
            request,
            "carolina/login.html",
            {"next": next, "error": "Correo o contraseña incorrectos.", "email": email},
            status_code=401,
        )
    # The portal is for workspace members only.
    member = await _carolina_member(s, user.id)
    if member is None:
        return templates.TemplateResponse(
            request,
            "carolina/login.html",
            {"next": next, "error": "Esta cuenta no tiene acceso al espacio privado.", "email": email},
            status_code=403,
        )
    response = RedirectResponse(next if next.startswith("/") and not next.startswith("//") else "/memory/carolina", status_code=303)
    _set_session(response, user.id)
    return response


@router.post("/logout")
@router.get("/logout")
async def carolina_logout() -> RedirectResponse:
    response = RedirectResponse("/memory/carolina/login", status_code=303)
    response.delete_cookie("memlord_session")
    return response


# ── Portal pages ────────────────────────────────────────────────────

@router.get("", response_class=HTMLResponse)
@router.get("/", response_class=HTMLResponse)
async def inicio(request: Request, s: APISessionDep) -> HTMLResponse:
    uid, name = await _require_member(request, s)
    return templates.TemplateResponse(
        request, "carolina/inicio.html",
        {"active": "inicio", "display_name": name.split()[0].title(), "role": "miembro"},
    )


@router.get("/memorias", response_class=HTMLResponse)
async def memorias(request: Request, s: APISessionDep) -> HTMLResponse:
    uid, name = await _require_member(request, s)
    # Resolve Carolina's personal workspace (is_personal = True, created_by = uid)
    from memlord.dao.workspace import WorkspaceDao
    ws_dao = WorkspaceDao(s, uid)
    personal = await ws_dao.get_personal()
    return templates.TemplateResponse(
        request, "carolina/memorias.html",
        {
            "active": "memorias",
            "display_name": name.split()[0].title(),
            "role": "miembro",
            "workspace_id": CAROLINA_WORKSPACE_ID,
            "personal_workspace_id": personal.id if personal else None,
            "current_user_id": uid,
        },
    )


@router.get("/memorias/{memory_id}", response_class=HTMLResponse)
async def memoria_detalle(request: Request, memory_id: int, s: APISessionDep) -> HTMLResponse:
    uid, name = await _require_member(request, s)
    return templates.TemplateResponse(
        request, "carolina/memoria_detalle.html",
        {"active": "memorias", "display_name": name.split()[0].title(), "role": "miembro",
         "memory_id": memory_id, "workspace_id": CAROLINA_WORKSPACE_ID},
    )


@router.get("/documentos", response_class=HTMLResponse)
async def documentos(request: Request, s: APISessionDep) -> HTMLResponse:
    uid, name = await _require_member(request, s)
    return templates.TemplateResponse(
        request, "carolina/documentos.html",
        {"active": "documentos", "display_name": name.split()[0].title(), "role": "miembro"},
    )


@router.get("/anadir", response_class=HTMLResponse)
async def anadir(request: Request, s: APISessionDep) -> HTMLResponse:
    uid, name = await _require_member(request, s)
    from memlord.dao.workspace import WorkspaceDao
    ws_dao = WorkspaceDao(s, uid)
    personal = await ws_dao.get_personal()
    return templates.TemplateResponse(
        request, "carolina/anadir.html",
        {
            "active": "anadir",
            "display_name": name.split()[0].title(),
            "role": "miembro",
            "workspace_id": CAROLINA_WORKSPACE_ID,
            "personal_workspace_id": personal.id if personal else CAROLINA_WORKSPACE_ID,
        },
    )


@router.get("/subir", response_class=HTMLResponse)
async def subir(request: Request, s: APISessionDep) -> HTMLResponse:
    uid, name = await _require_member(request, s)
    return templates.TemplateResponse(
        request, "carolina/subir.html",
        {"active": "subir", "display_name": name.split()[0].title(), "role": "miembro"},
    )


@router.get("/graficas", response_class=HTMLResponse)
async def graficas(request: Request, s: APISessionDep) -> HTMLResponse:
    uid, name = await _require_member(request, s)
    return templates.TemplateResponse(
        request, "carolina/graficas.html",
        {"active": "graficas", "display_name": name.split()[0].title(), "role": "miembro",
         "workspace_id": CAROLINA_WORKSPACE_ID},
    )


@router.get("/notas", response_class=HTMLResponse)
async def notas(request: Request, s: APISessionDep) -> HTMLResponse:
    uid, name = await _require_member(request, s)
    from memlord.dao.workspace import WorkspaceDao
    personal = await WorkspaceDao(s, uid).get_personal()
    return templates.TemplateResponse(
        request, "carolina/notas.html",
        {"active": "notas", "display_name": name.split()[0].title(), "role": "miembro",
         "workspace_id": CAROLINA_WORKSPACE_ID,
         "personal_workspace_id": personal.id if personal else CAROLINA_WORKSPACE_ID},
    )


@router.get("/tareas", response_class=HTMLResponse)
async def tareas(request: Request, s: APISessionDep) -> HTMLResponse:
    uid, name = await _require_member(request, s)
    from memlord.dao.workspace import WorkspaceDao
    personal = await WorkspaceDao(s, uid).get_personal()
    return templates.TemplateResponse(
        request, "carolina/tareas.html",
        {"active": "tareas", "display_name": name.split()[0].title(), "role": "miembro",
         "workspace_id": CAROLINA_WORKSPACE_ID,
         "personal_workspace_id": personal.id if personal else CAROLINA_WORKSPACE_ID},
    )


@router.get("/inteligencia", response_class=HTMLResponse)
async def inteligencia(request: Request, s: APISessionDep) -> HTMLResponse:
    uid, name = await _require_member(request, s)
    return templates.TemplateResponse(
        request, "carolina/inteligencia.html",
        {
            "active": "inteligencia",
            "display_name": name.split()[0].title(),
            "role": "miembro",
            "workspace_id": CAROLINA_WORKSPACE_ID,
        },
    )
@router.get("/configuracion", response_class=HTMLResponse)
async def configuracion(request: Request, s: APISessionDep) -> HTMLResponse:
    uid, name = await _require_member(request, s)
    return templates.TemplateResponse(
        request, "carolina/configuracion.html",
        {
            "active": "configuracion",
            "display_name": name,
            "role": "miembro",
        },
    )
@router.get("/grafo", response_class=HTMLResponse)
async def grafo(request: Request, s: APISessionDep) -> HTMLResponse:
    uid, name = await _require_member(request, s)
    personal = await WorkspaceDao(s, uid).get_personal()
    return templates.TemplateResponse(
        request,
        "carolina/grafo.html",
        {
            "active": "grafo",
            "display_name": name,
            "role": "miembro",
            "workspace_id": CAROLINA_WORKSPACE_ID,
            "personal_workspace_id": personal.id if personal else None,
        },
    )

class CarolinaMemoriesQuery(BaseModel):
    page: int = 1
    page_size: int = 25
    scope: Literal["project", "personal"] = "project"
    created_by_user_id: int | None = None
    memory_type: str | None = None
    tag: str = ""
    q: str = ""

@router.post("/api/memories")
async def api_memories(body: CarolinaMemoriesQuery, request: Request, s: APISessionDep):
    uid, name = await _require_member(request, s)
    
    target_ws = CAROLINA_WORKSPACE_ID
    if body.scope == "personal":
        personal = await WorkspaceDao(s, uid).get_personal()
        if not personal or not personal.is_personal:
            raise HTTPException(403, "Espacio personal no disponible.")
        target_ws = personal.id
        
    q = sa.select(Memory).where(Memory.workspace_id == target_ws)
    
    if body.memory_type:
        q = q.where(Memory.memory_type == body.memory_type)
    if body.q:
        q = q.where(Memory.search_vector.op("@@")(sa.func.websearch_to_tsquery("spanish", body.q)))
        
    contrib_q = sa.select(Memory.created_by, User.display_name, sa.func.count(Memory.id).label("count")).join(User, Memory.created_by == User.id).where(Memory.workspace_id == target_ws)
    if body.memory_type:
        contrib_q = contrib_q.where(Memory.memory_type == body.memory_type)
    if body.q:
        contrib_q = contrib_q.where(Memory.search_vector.op("@@")(sa.func.websearch_to_tsquery("spanish", body.q)))
    contrib_q = contrib_q.group_by(Memory.created_by, User.display_name).order_by(sa.text("count DESC"))
    
    res = await s.execute(contrib_q)
    contributors = [{"user_id": r[0], "display_name": r[1], "count": r[2]} for r in res.all()]
    total_all = sum(c["count"] for c in contributors)
    
    if body.created_by_user_id is not None:
        q = q.where(Memory.created_by == body.created_by_user_id)
        
    count_q = sa.select(func.count()).select_from(q.subquery())
    total = (await s.execute(count_q)).scalar() or 0
    
    q = q.order_by(Memory.created_at.desc()).offset((body.page - 1) * body.page_size).limit(body.page_size)
    items = (await s.execute(q)).scalars().all()
    
    contrib_map = {c["user_id"]: c["display_name"] for c in contributors}
    
    out = []
    for m in items:
        out.append({
            "id": m.id,
            "name": m.name,
            "content": str(getattr(m, 'content'))[:200] + "..." if len(str(getattr(m, 'content'))) > 200 else str(getattr(m, 'content')),
            "memory_type": m.memory_type,
            "created_at": getattr(m, 'created_at').isoformat() if getattr(m, 'created_at') else None,
            "created_by": m.created_by,
            "created_by_user_id": m.created_by,
            "created_by_display_name": contrib_map.get(m.created_by, "Desconocido"),
            "metadata": getattr(m, 'extra_data', {}),
        })
        
    return {
        "items": out,
        "total": total,
        "total_all": total_all,
        "contributors": contributors,
        "page": body.page,
        "page_size": body.page_size
    }

@router.get("/api/memories/{memory_id}")
async def api_memory_detail(memory_id: int, request: Request, s: APISessionDep):
    uid, name = await _require_member(request, s)
    personal = await WorkspaceDao(s, uid).get_personal()
    
    q = sa.select(Memory, User).outerjoin(User, Memory.created_by == User.id).where(Memory.id == memory_id)
    row = (await s.execute(q)).first()
    if not row:
        raise HTTPException(404, "Memoria no encontrada.")
    m, user = row
        
    if m.workspace_id != CAROLINA_WORKSPACE_ID and (not personal or m.workspace_id != personal.id):
        raise HTTPException(403, "Acceso denegado a esta memoria.")
        
    result = {
        "id": m.id,
        "name": m.name,
        "content": m.content,
        "workspace_id": m.workspace_id,
        "memory_type": m.memory_type,
        "metadata_json": getattr(m, 'extra_data', {}),
        "created_at": getattr(m, 'created_at').isoformat() if getattr(m, 'created_at') else None,
        "created_by_user_id": m.created_by,
        "created_by_display_name": user.display_name if user else "Desconocido",
    }
    
    from memlord.dao.memory import MemoryDao
    dao = MemoryDao(s, uid)
    tags_map = await dao.fetch_tags([m.id])
    result["tags"] = sorted(tags_map.get(m.id, set()))
    return result

@router.get("/api/graph")
async def api_graph(request: Request, s: APISessionDep, scope: Literal["project", "personal"] = "project", include_documents: bool = True, include_kg: bool = True, include_semantic: bool = True, similarity_threshold: float = 0.72):
    uid, name = await _require_member(request, s)
    target_ws = CAROLINA_WORKSPACE_ID
    if scope == "personal":
        personal = await WorkspaceDao(s, uid).get_personal()
        if not personal:
            raise HTTPException(403, "Espacio personal no disponible.")
        target_ws = personal.id
        
    q = sa.select(Memory, User).outerjoin(User, Memory.created_by == User.id).where(Memory.workspace_id == target_ws)
    rows = (await s.execute(q)).all()
    memories = [r[0] for r in rows]
    user_map = {r[0].id: r[1].display_name if r[1] else "Desconocido" for r in rows}
    
    ids = [m.id for m in memories]
    
    nodes = []
    edges = []
    
    for m in memories:
        nodes.append({
            "data": {
                "id": f"mem:{m.id}",
                "type": "memory",
                "label": m.name or f"Memoria {m.id}",
                "memory_type": m.memory_type,
                "created_at": getattr(m, 'created_at').isoformat() if getattr(m, 'created_at') else None,
                "contributor": user_map.get(m.id),
                "content": str(getattr(m, 'content'))[:500] + "..." if len(str(getattr(m, 'content'))) > 500 else str(getattr(m, 'content')),
            }
        })
        
    if include_documents and ids:
        att_q = sa.select(Attachment).where(Attachment.memory_id.in_(ids))
        atts = (await s.execute(att_q)).scalars().all()
        for a in atts:
            nodes.append({
                "data": {
                    "id": f"doc:{a.id}",
                    "type": "document",
                    "label": a.filename
                }
            })
            edges.append({
                "data": {
                    "id": f"edge:doc:{a.id}",
                    "source": f"mem:{a.memory_id}",
                    "target": f"doc:{a.id}",
                    "label": "documento",
                    "relation_kind": "explicit"
                }
            })
            
    if include_kg and ids:
        from memlord.dao.kg import KGDao
        from memlord.models import KGEntity, KGRelationship
        
        ent_q = sa.select(KGEntity.id, KGEntity.name).where(KGEntity.workspace_id == target_ws)
        ents = (await s.execute(ent_q)).all()
        ent_map = {e.id: e.name for e in ents}
        
        rel_q = sa.select(KGRelationship.subject_id, KGRelationship.object_id, KGRelationship.predicate, KGRelationship.source_memory_id).where(KGRelationship.workspace_id == target_ws)
        rels = (await s.execute(rel_q)).all()
        
        added_ents = set()
        for r in rels:
            if r.source_memory_id in ids:
                for eid in (r.subject_id, r.object_id):
                    if eid not in added_ents:
                        nodes.append({
                            "data": {
                                "id": f"kg:{eid}",
                                "type": "kg_entity",
                                "label": ent_map.get(eid, f"Entity {eid}")
                            }
                        })
                        added_ents.add(eid)
                edges.append({
                    "data": {
                        "id": f"edge:kg:{r.subject_id}:{r.object_id}:{r.source_memory_id}",
                        "source": f"kg:{r.subject_id}",
                        "target": f"kg:{r.object_id}",
                        "label": r.predicate,
                        "relation_kind": "explicit"
                    }
                })
                edges.append({
                    "data": {
                        "id": f"edge:kg_mem:{r.source_memory_id}:{r.subject_id}",
                        "source": f"mem:{r.source_memory_id}",
                        "target": f"kg:{r.subject_id}",
                        "label": "menciona",
                        "relation_kind": "explicit"
                    }
                })
    if include_semantic and ids:
        sem_q = sa.text("""
            SELECT m1.id as source_id, m2.id as target_id, 1 - (m1.embedding <=> m2.embedding) as similarity
            FROM memories m1
            JOIN memories m2 ON m1.id < m2.id AND m1.workspace_id = m2.workspace_id
            WHERE m1.workspace_id = :ws
            AND m1.embedding IS NOT NULL AND m2.embedding IS NOT NULL
            AND 1 - (m1.embedding <=> m2.embedding) >= :threshold
        """)
        sem_res = (await s.execute(sem_q, {"ws": target_ws, "threshold": similarity_threshold})).all()
        for r in sem_res:
            edges.append({
                "data": {
                    "id": f"edge:sem:{r.source_id}:{r.target_id}",
                    "source": f"mem:{r.source_id}",
                    "target": f"mem:{r.target_id}",
                    "label": "similitud",
                    "relation_kind": "inferred",
                    "similarity": round(r.similarity, 3)
                }
            })
            
    from memlord.dao.memory import MemoryDao
    tags_map = await MemoryDao(s, uid).fetch_tags(ids)
    all_tags = set()
    for t_list in tags_map.values():
        all_tags.update(t_list)
        
    for i, id1 in enumerate(ids):
        for id2 in ids[i+1:]:
            shared = tags_map.get(id1, set()).intersection(tags_map.get(id2, set()))
            if shared:
                edges.append({
                    "data": {
                        "id": f"edge:tag:{id1}:{id2}",
                        "source": f"mem:{id1}",
                        "target": f"mem:{id2}",
                        "label": "etiquetas compartidas",
                        "relation_kind": "explicit",
                        "weight": len(shared)
                    }
                })

    return {"ok": True, "nodes": nodes, "edges": edges, "clusters": {}, "contributors": list(set(user_map.values())), "tags": list(all_tags), "types": [], "stats": {}}


# Export both Carolina-owned routers through the existing main.py mount.
# No changes to Memlord's login, API routers, or the Composio router.

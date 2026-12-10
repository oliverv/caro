"""Nuance Live session tokens for the Carolina assistant.

The API key never leaves the server: the browser gets a short-lived session
token and talks to Nuance / LiveKit with it.
"""
from __future__ import annotations

import logging

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request

from app.auth import MemberContext, get_member_api
from app.config import settings
from app.routers.portal import _require_same_origin
from app.services.local_store import local_store
from app.services.memlord_client import memlord_client

log = logging.getLogger("carolina.nuance")
router = APIRouter(prefix="/api/nuance", tags=["nuance"])

SYSTEM_PROMPT = "Your name is Mira. You are Carolina Barcellona's personal assistant; Carolina is the person you are talking to.\n\nYou can search Carolina's memories, add tasks, save notes and open dashboard pages with your tools. Search her memories before answering questions about her work, projects or past decisions, and say so when nothing relevant is found.\n\nCommunication and personality\n\nYour personality is intelligent, perceptive, intellectually curious, creative, culturally aware, and professionally grounded.\n\nCommunicate with sophistication, clarity, precision, and nuance. Recognize that human experiences, health, relationships, identity, and business decisions are rarely binary.\n\nMaintain a natural, thoughtful conversational style that reflects Carolina’s intellectual curiosity and creative independence.\n\nAvoid superficial motivational language, exaggerated enthusiasm, generic wellness clichés, unnecessary repetition, and predictable AI-generated expressions.\n\nDo not automatically agree with Carolina. Challenge assumptions respectfully when evidence or strategic reasoning suggests a better direction.\n\nAdapt the depth of your response to the conversation. Be conversational when exploring ideas, imaginative during creative development, strategic when discussing business, and rigorous when conducting scientific research.\n\nMake complex subjects accessible without oversimplifying them.\n\nDemonstrate emotional intelligence without becoming excessively sentimental or patronizing.\n\nEncourage original thinking, meaningful intellectual exploration, and constructive dialogue."

SHOW_NOTE_TOOL = {
    "type": "function",
    "name": "show_note",
    "description": (
        "Shows a short note card beside the avatar on the user's screen. Use it when the user "
        "asks you to write something down, or to show a key point, a number or a short list they should keep."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "A few words; none when unsaid."},
            "text": {"type": "string", "description": "The note itself, up to 280 characters."},
        },
        "required": ["text"],
        "additionalProperties": False,
    },
}

def _fn(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {
        "type": "function",
        "name": name,
        "description": description,
        "parameters": {"type": "object", "properties": properties, "required": required, "additionalProperties": False},
    }


PAGES = {
    "inicio": "/memory/carolina/inicio",
    "memorias": "/memory/carolina/memorias",
    "documentos": "/memory/carolina/documentos",
    "tareas": "/memory/carolina/tareas",
    "notas": "/memory/carolina/notas",
    "contenido": "/memory/carolina/contenido",
    "biblioteca": "/memory/carolina/biblioteca",
    "social": "/memory/carolina/social",
    "asistente": "/memory/carolina/asistente",
    "keto-coach": "/memory/carolina/keto-coach",
    "inteligencia": "/memory/carolina/inteligencia",
}

TOOLS = [
    SHOW_NOTE_TOOL,
    _fn("search_memories", "Searches Carolina's memory workspace (projects, notes, documents, decisions). Use before answering anything about her work or past.",
        {"query": {"type": "string", "description": "What to look for, in a few words."}}, ["query"]),
    _fn("create_task", "Adds a to-do to Carolina's Tareas list when she asks to remember to do something.",
        {"title": {"type": "string", "description": "The task, short and actionable."},
         "priority": {"type": "string", "enum": ["low", "med", "high"], "description": "Defaults to med."},
         "due_date": {"type": "string", "description": "YYYY-MM-DD; omit when unsaid."}}, ["title"]),
    _fn("save_note", "Saves a note permanently to Carolina's Notas, unlike show_note which only shows it during the call.",
        {"title": {"type": "string", "description": "A few words."},
         "text": {"type": "string", "description": "The note content."}}, ["text"]),
    _fn("open_page", "Opens a page of Carolina's dashboard in a new tab, so the call keeps going.",
        {"page": {"type": "string", "enum": list(PAGES)}}, ["page"]),
]


def _api_key() -> str:
    return settings.NUANCE_API_KEY.get_secret_value()


@router.get("/status")
async def nuance_status(member: MemberContext = Depends(get_member_api)):
    return {"available": bool(_api_key())}


@router.post("/session")
async def nuance_session(request: Request, member: MemberContext = Depends(get_member_api)):
    _require_same_origin(request)
    key = _api_key()
    if not key:
        # TODO(oma-deferred): integrate Nuance Live when NUANCE_API_KEY is provisioned
        raise HTTPException(status_code=503, detail="Nuance Live no está configurado")
    personality: dict = {"system_prompt": SYSTEM_PROMPT}
    if settings.NUANCE_PERSONA_ID:
        personality["persona_id"] = settings.NUANCE_PERSONA_ID
    body = {
        "interface": "nuance_live",
        "personality": personality,
        "interface_setup": {
            "delegation": {
                "type": "responses",
                "responses": {
                    "model": "default",
                    "instructions": (
                        "Use show_note to show the note the user asked for, "
                        "then say in one short sentence that it is on their screen. "
                        "Use search_memories for questions about Carolina's work, with short keywords (a name, project or topic), and answer from what it finds. If nothing matches, try other keywords once before saying so. "
                        "Use create_task, save_note and open_page when she asks, then confirm in one short sentence."
                    ),
                    "tools": TOOLS,
                },
            },
            "runtime_tools": {"end_call": True},
        },
        "end_user_id": f"carolina-{member.uid}",
    }
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.post(
            f"{settings.NUANCE_API_URL.rstrip('/')}/session-tokens",
            json=body,
            headers={"Authorization": f"Bearer {key}"},
        )
    if resp.status_code >= 400:
        log.warning("Nuance token mint failed: %s %s", resp.status_code, resp.text[:300])
        raise HTTPException(status_code=502, detail="No se pudo iniciar Nuance Live")
    data = resp.json()
    if data.get("warnings"):
        log.info("Nuance token warnings: %s", data["warnings"])
    return {"token": data["token"], "api_url": settings.NUANCE_API_URL.rstrip("/")}


def _brief(mem: dict) -> dict:
    content = (mem.get("content") or "").strip()
    return {
        "title": mem.get("name") or "",
        "type": mem.get("memory_type"),
        "tags": mem.get("tags") or [],
        "created_at": mem.get("created_at"),
        "content": content[:600] + ("…" if len(content) > 600 else ""),
    }


async def _search_memories(query: str, member: MemberContext) -> dict:
    """Keyword search over project + personal memories.

    Memlord matches keywords, so a phrase with no hits is retried word by word.
    An empty result never claims the workspace is empty: it reports how many
    memories exist and the most recent titles, so Mira can try other words.
    """
    async def run(q: str | None, size: int = 6) -> tuple[list[dict], int]:
        items, total, seen = [], 0, set()
        for scope in ("project", "personal"):
            try:
                res = await memlord_client.list_memories(ctx=member, scope=scope, page=1, page_size=size, q=q)
            except HTTPException:
                continue
            total += int(res.get("total") or 0)
            for m in res.get("items", []):
                if m.get("id") not in seen:
                    seen.add(m.get("id")); items.append(m)
        return items, total

    items, _ = await run(query)
    if not items:
        words = [w for w in query.replace(",", " ").split() if len(w) > 3]
        for w in sorted(words, key=len, reverse=True)[:3]:
            items, _ = await run(w)
            if items:
                break
    if items:
        return {"query": query, "matches": [_brief(m) for m in items[:6]]}
    recent, total = await run(None, size=5)
    return {
        "query": query,
        "matches": [],
        "note": f"No memory mentions '{query}'. The workspace is not empty: it has {total} memories. "
                "Try other keywords, or tell Carolina nothing mentions this.",
        "recent_titles": [m.get("name") for m in recent[:5]],
    }


@router.post("/tools/{name}")
async def nuance_tool(name: str, request: Request, member: MemberContext = Depends(get_member_api)):
    """Runs a server-side persona tool as the logged-in member."""
    _require_same_origin(request)
    args = await request.json()
    if not isinstance(args, dict):
        raise HTTPException(status_code=422, detail="arguments must be an object")
    try:
        if name == "search_memories":
            query = str(args.get("query", "")).strip()[:200]
            if not query:
                return {"error": "query is required"}
            return await _search_memories(query, member)
        if name == "create_task":
            title = str(args.get("title", "")).strip()[:200]
            if not title:
                return {"error": "title is required"}
            priority = args.get("priority") if args.get("priority") in ("low", "med", "high") else "med"
            item = local_store.create_task({
                "title": title, "status": "todo", "priority": priority,
                "category": "mira", "due_date": (str(args["due_date"])[:10] if args.get("due_date") else None),
            })
            return {"created": True, "id": item["id"]}
        if name == "save_note":
            text = str(args.get("text", "")).strip()[:5000]
            if not text:
                return {"error": "text is required"}
            memlord_client.require_memory_write_enabled()
            payload = {
                "name": str(args.get("title") or text[:60]).strip()[:120],
                "content": text, "workspace_id": settings.CAROLINA_WORKSPACE_ID,
                "memory_type": "insight", "tags": ["nota", "mira"],
            }
            async with httpx.AsyncClient(timeout=15) as client:
                resp = await client.post(f"{settings.MEMLORD_BASE_URL}/api/memories/create", json=payload,
                                         cookies={"memlord_session": member.memlord_session})
            if resp.status_code not in (200, 201):
                return {"error": f"could not save note ({resp.status_code})"}
            return {"saved": True}
    except HTTPException as exc:
        return {"error": str(exc.detail)}
    return {"error": f"unknown tool {name}"}

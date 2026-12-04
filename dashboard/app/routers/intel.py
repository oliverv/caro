from fastapi import APIRouter, Depends, HTTPException
from app.auth import get_member, MemberContext

router = APIRouter()

@router.get("/memory/carolina/api/intel/connections")
async def intel_connections(member: MemberContext = Depends(get_member)):
    """
    Return Composio integration status.
    Stub implementation — Composio integration is not configured in this environment.
    """
    return {
        "ok": True,
        "connections": [],
        "warning": "Composio no está configurado en este servidor.",
        "sdk_configured": False
    }

@router.get("/memory/carolina/api/intel/instagram")
async def intel_instagram(member: MemberContext = Depends(get_member)):
    return {"ok": False, "error": "Integración no disponible en este entorno."}

@router.get("/memory/carolina/api/intel/facebook")
async def intel_facebook(member: MemberContext = Depends(get_member)):
    return {"ok": False, "error": "Integración no disponible en este entorno."}

@router.get("/memory/carolina/api/intel/youtube")
async def intel_youtube(member: MemberContext = Depends(get_member)):
    return {"ok": False, "error": "Integración no disponible en este entorno."}

@router.get("/memory/carolina/api/intel/google")
async def intel_google(member: MemberContext = Depends(get_member)):
    return {"ok": False, "error": "Integración no disponible en este entorno."}

@router.post("/memory/carolina/api/intel/auth/{platform}")
async def intel_auth(platform: str, member: MemberContext = Depends(get_member)):
    raise HTTPException(status_code=503, detail="Integración de Composio no disponible.")

@router.get("/memory/carolina/api/intel/sync")
async def intel_sync(member: MemberContext = Depends(get_member)):
    return {"ok": False, "error": "No disponible."}

"""
API endpoints for user preferences (language, theme, voice settings).
"""

from typing import Literal
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from app.auth import MemberContext, get_member_api
from app.services.user_preferences import user_preferences_service

router = APIRouter(prefix="/api/preferences", tags=["preferences"])

Language = Literal["es", "en"]
Theme = Literal["light", "dark", "system"]


class PreferencesResponse(BaseModel):
    language: Language
    theme: Theme
    ui_language: Language
    voice_language: Language


class SetLanguageRequest(BaseModel):
    language: Language


class SetThemeRequest(BaseModel):
    theme: Theme


class SetVoiceLanguageRequest(BaseModel):
    language: Language


class SetPreferencesRequest(BaseModel):
    language: Language = None
    theme: Theme = None
    ui_language: Language = None
    voice_language: Language = None


@router.get("/", response_model=PreferencesResponse)
async def get_preferences(member: MemberContext = Depends(get_member_api)):
    """Get current user's preferences."""
    prefs = user_preferences_service.get_preferences(member.uid)
    return PreferencesResponse(**prefs)


@router.post("/language")
async def set_language(
    req: SetLanguageRequest,
    member: MemberContext = Depends(get_member_api),
):
    """Set user's interface language."""
    user_preferences_service.set_language(member.uid, req.language)
    return {"ok": True, "language": req.language}


@router.post("/theme")
async def set_theme(
    req: SetThemeRequest,
    member: MemberContext = Depends(get_member_api),
):
    """Set user's theme preference."""
    user_preferences_service.set_theme(member.uid, req.theme)
    return {"ok": True, "theme": req.theme}


@router.post("/voice-language")
async def set_voice_language(
    req: SetVoiceLanguageRequest,
    member: MemberContext = Depends(get_member_api),
):
    """Set user's voice recognition language."""
    user_preferences_service.set_voice_language(member.uid, req.language)
    return {"ok": True, "language": req.language}


@router.post("/")
async def set_all_preferences(
    req: SetPreferencesRequest,
    member: MemberContext = Depends(get_member_api),
):
    """Set multiple preferences at once."""
    user_preferences_service.set_all_preferences(
        member.uid,
        language=req.language,
        theme=req.theme,
        ui_language=req.ui_language,
        voice_language=req.voice_language,
    )
    return {"ok": True}

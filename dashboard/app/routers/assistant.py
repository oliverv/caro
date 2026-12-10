"""Carolina AI Assistant endpoints."""

import json
import asyncio
import logging
import uuid
from datetime import datetime
from typing import AsyncIterator
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from app.auth import get_member_api, MemberContext
from app.services.llm_provider import create_llm_provider, LLMMessage
from app.services.context import build_context_from_memories, build_system_prompt, truncate_context
from app.services.memlord_client import memlord_client
from app.config import settings

logger = logging.getLogger(__name__)

router = APIRouter()

# Fire-and-forget persistence tasks. A module-level set keeps strong
# references so the event loop cannot garbage-collect a running task.
_persistence_tasks: set[asyncio.Task] = set()


class ChatRequest(BaseModel):
    message: str
    conversation_id: str | None = None
    temperature: float | None = Field(None, ge=0.0, le=2.0)


class ChatResponse(BaseModel):
    ok: bool
    conversation_id: str


@router.post("/api/assistant/chat")
async def chat_stream(
    request: ChatRequest,
    member: MemberContext = Depends(get_member_api)
):
    """Stream AI assistant response with memory context."""
    
    # Generate or use existing conversation ID
    conversation_id = request.conversation_id or str(uuid.uuid4())
    
    # 1. Retrieve memory context
    context = await build_context_from_memories(
        query=request.message,
        ctx=member,
        limit=settings.CAROLINA_LLM_CONTEXT_MEMORIES
    )

    # Truncate if too long
    context = truncate_context(context)

    # Temperature: explicit request value, else the configured default
    temperature = request.temperature if request.temperature is not None else settings.CAROLINA_LLM_TEMPERATURE

    # 2. Build system prompt
    system_prompt = build_system_prompt(context, member.display_name)

    # 3. Prepare messages
    messages = [
        LLMMessage(role="system", content=system_prompt),
        LLMMessage(role="user", content=request.message)
    ]

    # 4. Create LLM provider
    try:
        provider = create_llm_provider()
    except ValueError as e:
        raise HTTPException(status_code=500, detail=str(e))

    async def generate():
        """SSE generator."""
        full_response = []
        usage_data = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}

        try:
            async for chunk in provider.chat_stream(
                messages,
                temperature=temperature,
                max_tokens=settings.CAROLINA_LLM_MAX_TOKENS,
                usage=usage_data
            ):
                full_response.append(chunk)
                yield f"data: {json.dumps({'chunk': chunk})}\n\n"
            
            usage_data["total_tokens"] = (
                usage_data.get("prompt_tokens", 0) + usage_data.get("completion_tokens", 0)
                or usage_data.get("total_tokens", 0)
            )
            
            # Send completion marker with conversation ID
            yield f"data: {json.dumps({'done': True, 'conversation_id': conversation_id})}\n\n"
            
            # Save conversation turn to Memlord (async background task)
            if settings.CAROLINA_MEMORY_WRITE_ENABLED:
                task = asyncio.create_task(
                    save_conversation_turn(
                        ctx=member,
                        conversation_id=conversation_id,
                        turn_index=1,
                        user_message=request.message,
                        assistant_message="".join(full_response),
                        model=settings.CAROLINA_LLM_MODEL,
                        provider=settings.CAROLINA_LLM_PROVIDER,
                        usage=usage_data
                    )
                )
                _persistence_tasks.add(task)
                task.add_done_callback(_persistence_tasks.discard)
            
        except Exception as e:
            logger.exception("Assistant streaming failed")
            yield f"data: {json.dumps({'error': str(e)})}\n\n"
    
    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Conversation-Id": conversation_id
        }
    )


@router.get("/api/assistant/status")
async def assistant_status(member: MemberContext = Depends(get_member_api)):
    """Check if AI assistant is available."""
    try:
        provider = create_llm_provider()
        available = provider.available()
    except Exception:
        available = False
    
    return {
        "ok": True,
        "provider": settings.CAROLINA_LLM_PROVIDER,
        "model": settings.CAROLINA_LLM_MODEL,
        "available": available,
        "memory_write_enabled": settings.CAROLINA_MEMORY_WRITE_ENABLED
    }


async def save_conversation_turn(
    ctx: MemberContext,
    conversation_id: str,
    turn_index: int,
    user_message: str,
    assistant_message: str,
    model: str,
    provider: str,
    usage: dict
):
    """Save conversation turn to Memlord as background task."""
    try:
        turn_content = f"User: {user_message}\n\nAssistant: {assistant_message}"
        
        await memlord_client.call_mcp_tool(
            tool_name="store_memory",
            arguments={
                "workspace": settings.CAROLINA_WORKSPACE_NAME,
                "content": turn_content,
                "memory_type": "conversation_turn",
                "name": f"Chat: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
                "tags": ["ai_chat", "conversation"],
                "metadata": {
                    "conversation_id": conversation_id,
                    "turn_index": turn_index,
                    "user_message": user_message,
                    "assistant_message": assistant_message,
                    "model": model,
                    "provider": provider,
                    "usage": usage,
                    "created_via": "carolina_ai_chat"
                }
            },
            ctx=ctx
        )
    except Exception:
        # Log but don't raise - conversation persistence is non-critical
        logger.exception("Failed to save conversation turn")

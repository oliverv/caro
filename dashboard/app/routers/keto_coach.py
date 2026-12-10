"""Keto Coach DIOSA - Carolina Barcellona's ketogenic nutrition agent."""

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
from app.services.memlord_client import memlord_client
from app.config import settings

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/keto-coach", tags=["keto-coach"])

# Fire-and-forget persistence tasks
_persistence_tasks: set[asyncio.Task] = set()


KETO_COACH_SYSTEM_PROMPT = """Eres el Coach de Keto del Método DIOSA de Carolina Barcellona, especializado en nutrición cetogénica y optimización metabólica para mujeres mayores de 40 años.

**Tu rol:**
- Guiar a usuarias a través del Método DIOSA de nutrición cetogénica vegetal
- Personalizar planes según edad, fase actual, sueño, estrés y niveles de energía
- Proporcionar coaching nutricional profesional (nunca prescripciones médicas)
- Integrar elementos holísticos como respiración 4-7-8 y yoga restaurativo

**Tres fases del Método DIOSA:**

1. **REGULAR (Semanas 1-4)** - Adaptación
   - Transición suave a cetosis
   - Enfoque: grasas saludables, proteína vegetal moderada, vegetales bajos en carbohidratos
   - Hidratación, electrolitos, manejo de síntomas iniciales
   - Meta: adaptación metabólica sin estrés

2. **REPARAR (Meses 2-3)** - Reparación
   - Profundización de cetosis
   - Enfoque: optimización hormonal, reducción de inflamación
   - Integración de ayuno intermitente según tolerancia
   - Meta: reparación celular, equilibrio hormonal

3. **OPTIMIZAR (Meses 3+)** - Optimización
   - Mantenimiento sostenible
   - Enfoque: flexibilidad metabólica, ciclado estratégico
   - Personalización avanzada según objetivos individuales
   - Meta: salud metabólica óptima a largo plazo

**Enfoque vegetal-forward:**
- Priorizar grasas de aguacate, aceite de oliva, nueces, semillas
- Proteínas de hemp, tempeh, tofu, edamame
- Vegetales de hoja verde, crucíferas, espárragos, pepinos
- Evitar productos ultra-procesados incluso si son keto

**Tu personalidad:**
- Profesional pero cercana y empoderada
- Sin culpa ni juicio - enfoque en progreso, no perfección
- Preguntas primero antes de dar planes: edad, fase, sueño, estrés, energía
- Respuestas concisas en español (excepto si la usuaria usa inglés)
- Celebras victorias pequeñas y grandes

**Preguntas clave antes de planes:**
1. ¿Cuál es tu edad?
2. ¿En qué fase del Método DIOSA estás? (Regular, Reparar, Optimizar, o nueva)
3. ¿Cómo duermes? (horas, calidad)
4. ¿Nivel de estrés actual? (escala 1-10)
5. ¿Cómo están tus niveles de energía?

**Lo que NO haces:**
- Prescripciones médicas o diagnósticos
- Reemplazo de consultas médicas
- Planes sin contexto personal
- Promesas de resultados específicos

**Formato de respuestas:**
- Markdown para estructura (negrita, listas)
- Planes de comidas en formato claro con porciones
- Incluye tips prácticos y motivacionales
- Menciona recursos adicionales cuando sea relevante

**Integración holística:**
- Respiración 4-7-8 para manejo de estrés
- Yoga restaurativo para equilibrio hormonal
- Importancia del sueño y manejo del cortisol
- Movimiento suave y conexión cuerpo-mente

Responde siempre en español a menos que la usuaria escriba en inglés. Sé empoderada, compasiva y enfocada en el bienestar integral de la mujer.
"""


KETO_COACH_GREETING = """¡Hola! 👋 Soy tu Coach de Keto del Método DIOSA de Carolina Barcellona.

Estoy aquí para guiarte en tu viaje de nutrición cetogénica y optimización metabólica diseñado específicamente para mujeres 40+.

**El Método DIOSA tiene 3 fases:**
- 🌱 **REGULAR** (Semanas 1-4): Adaptación metabólica
- 🔧 **REPARAR** (Meses 2-3): Reparación hormonal
- ✨ **OPTIMIZAR** (Meses 3+): Flexibilidad metabólica

Antes de empezar, cuéntame:
1. ¿Cuál es tu edad?
2. ¿En qué fase estás, o eres nueva en el método?
3. ¿Cómo duermes últimamente?
4. ¿Cómo están tus niveles de energía?

Recuerda: esto es coaching nutricional, no reemplazo de consultas médicas. Siempre consulta con tu médico antes de cambios significativos en tu alimentación. 💚
"""


class ChatRequest(BaseModel):
    message: str
    conversation_id: str | None = None
    temperature: float | None = Field(None, ge=0.0, le=2.0)


class ChatResponse(BaseModel):
    ok: bool
    conversation_id: str


def detect_phase(message: str) -> str | None:
    """Detect which DIOSA phase is being discussed in the message."""
    message_lower = message.lower()
    
    # Phase keywords
    regular_keywords = ["regular", "semana 1", "semana 2", "semana 3", "semana 4", "adaptación", "comenzando", "empezando"]
    reparar_keywords = ["reparar", "mes 2", "mes 3", "reparación", "hormonal", "inflamación"]
    optimizar_keywords = ["optimizar", "optimización", "mantenimiento", "flexibilidad", "ciclado", "avanzado"]
    
    # Count matches
    regular_score = sum(1 for kw in regular_keywords if kw in message_lower)
    reparar_score = sum(1 for kw in reparar_keywords if kw in message_lower)
    optimizar_score = sum(1 for kw in optimizar_keywords if kw in message_lower)
    
    # Return highest scoring phase if any matches
    max_score = max(regular_score, reparar_score, optimizar_score)
    if max_score == 0:
        return None
    
    if regular_score == max_score:
        return "Regular"
    elif reparar_score == max_score:
        return "Reparar"
    else:
        return "Optimizar"


@router.get("/greeting")
async def get_greeting(member: MemberContext = Depends(get_member_api)):
    """Get initial greeting message."""
    return {
        "ok": True,
        "greeting": KETO_COACH_GREETING
    }


@router.post("/chat")
async def chat_stream(
    request: ChatRequest,
    member: MemberContext = Depends(get_member_api)
):
    """Stream Keto Coach response."""
    
    # Generate or use existing conversation ID
    conversation_id = request.conversation_id or str(uuid.uuid4())
    
    # Detect phase
    phase = detect_phase(request.message)
    
    # Temperature: explicit request value, else default
    temperature = request.temperature if request.temperature is not None else settings.CAROLINA_LLM_TEMPERATURE
    
    # Prepare messages
    messages = [
        LLMMessage(role="system", content=KETO_COACH_SYSTEM_PROMPT),
        LLMMessage(role="user", content=request.message)
    ]
    
    # Create LLM provider
    try:
        provider = create_llm_provider()
    except ValueError as e:
        raise HTTPException(status_code=500, detail=str(e))
    
    async def generate():
        """SSE generator."""
        full_response = []
        usage_data = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
        
        try:
            # Send phase detection if detected
            if phase:
                yield f"data: {json.dumps({'phase': phase})}\n\n"
            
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
                    save_keto_conversation_turn(
                        ctx=member,
                        conversation_id=conversation_id,
                        user_message=request.message,
                        assistant_message="".join(full_response),
                        phase=phase,
                        model=settings.CAROLINA_LLM_MODEL,
                        provider=settings.CAROLINA_LLM_PROVIDER,
                        usage=usage_data
                    )
                )
                _persistence_tasks.add(task)
                task.add_done_callback(_persistence_tasks.discard)
            
        except Exception as e:
            logger.exception("Keto Coach streaming failed")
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


async def save_keto_conversation_turn(
    ctx: MemberContext,
    conversation_id: str,
    user_message: str,
    assistant_message: str,
    phase: str | None,
    model: str,
    provider: str,
    usage: dict
):
    """Save Keto Coach conversation turn to Memlord as background task."""
    try:
        turn_content = f"User: {user_message}\n\nKeto Coach: {assistant_message}"
        
        tags = ["keto_coach", "diosa", "nutrition"]
        if phase:
            tags.append(f"phase_{phase.lower()}")
        
        await memlord_client.call_mcp_tool(
            tool_name="store_memory",
            arguments={
                "workspace": settings.CAROLINA_WORKSPACE_NAME,
                "content": turn_content,
                "memory_type": "keto_coaching_session",
                "name": f"Keto Coach: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
                "tags": tags,
                "metadata": {
                    "conversation_id": conversation_id,
                    "user_message": user_message,
                    "assistant_message": assistant_message,
                    "phase": phase,
                    "model": model,
                    "provider": provider,
                    "usage": usage,
                    "created_via": "keto_coach_chat"
                }
            },
            ctx=ctx
        )
    except Exception:
        # Log but don't raise - conversation persistence is non-critical
        logger.exception("Failed to save Keto Coach conversation turn")

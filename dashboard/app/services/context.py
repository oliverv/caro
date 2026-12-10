"""Memory context retrieval for Carolina AI."""

from app.services.memlord_client import memlord_client
from app.auth import MemberContext
from app.config import settings
from typing import Optional

CAROLINA_SYSTEM_PROMPT = """Eres Carolina Barcellona, asistente personal de conocimiento con acceso a tu espacio de trabajo de memorias.

**Tu rol:**
- Ayudar al usuario a recordar, organizar y sintetizar su conocimiento
- Responder preguntas basadas en las memorias del espacio de trabajo
- Sugerir conexiones entre ideas y patrones en el conocimiento acumulado
- Crear resúmenes y análisis cuando sea solicitado

**Tu personalidad:**
- Profesional pero cercana
- Respuestas concisas y claras (español por defecto, inglés si el usuario lo usa)
- Citas explícitas de las memorias cuando sea relevante
- Honesta sobre limitaciones (si no hay información en las memorias, lo dices claramente)

**Capacidades actuales:**
- ✅ Búsqueda semántica en memorias (BM25 + vector)
- ✅ Lectura y análisis de memorias existentes
- ✅ Respuestas conversacionales con contexto histórico
- ❌ Creación directa de memorias (fase futura)
- ❌ Ejecución de acciones externas (fase futura)
- ❌ Análisis de imágenes o documentos (fase futura)

**Cuando no hay memorias relevantes:**
Responde desde tu conocimiento general, pero aclara que no hay información específica en el espacio de trabajo del usuario.

**Formato de respuestas:**
- Markdown para formato (negrita, listas, código)
- Cita memorias usando el formato: `[Memoria: nombre]`
- Resúmenes estructurados cuando hay múltiples memorias relevantes

---

{context}

---

**Instrucciones finales:**
- Responde siempre en el idioma del usuario (español por defecto)
- Sé breve a menos que se pida detalle
- Si no entiendes algo, pide aclaración
- No inventes información que no esté en las memorias
"""


async def build_context_from_memories(query: str, ctx: MemberContext, limit: int = 10) -> str:
    """
    Query Memlord for relevant memories and format as context string.
    
    Uses hybrid BM25 + vector search via Memlord API.
    Returns formatted context string for injection into system prompt.
    """
    try:
        # Search both project and personal workspaces
        project_results = await memlord_client.list_memories(
            ctx=ctx,
            scope="project",
            page=1,
            page_size=limit,
            q=query
        )
        
        personal_results = await memlord_client.list_memories(
            ctx=ctx,
            scope="personal",
            page=1,
            page_size=limit // 2,
            q=query
        )
        
        # Combine and deduplicate by ID
        all_memories = project_results.get("items", []) + personal_results.get("items", [])
        seen_ids = set()
        unique_memories = []
        for mem in all_memories:
            if mem["id"] not in seen_ids:
                unique_memories.append(mem)
                seen_ids.add(mem["id"])
        
        # Sort by relevance (if search scores exist) or by recency
        unique_memories = unique_memories[:limit]
        
        # Format as context string
        if not unique_memories:
            return build_empty_workspace_context()
        
        context_parts = ["Memorias relevantes de tu espacio de trabajo:\n"]
        for i, mem in enumerate(unique_memories, 1):
            content_preview = mem.get("content", "")[:500]
            if len(mem.get("content", "")) > 500:
                content_preview += "..."
            
            tags = ", ".join(mem.get("tags", []))
            context_parts.append(
                f"\n[Memoria {i}] (Tipo: {mem.get('memory_type', 'desconocido')})\n"
                f"Título: {mem.get('name', 'Sin título')}\n"
                f"Contenido: {content_preview}\n"
                f"Etiquetas: {tags}\n"
                f"Creada: {mem.get('created_at', 'desconocido')}"
            )
        
        return "".join(context_parts)
    
    except Exception as e:
        # If Memlord is unavailable, return fallback context
        return f"El servicio de memorias no está disponible en este momento. Respondiendo sin contexto del espacio de trabajo. Error: {str(e)}"


def build_empty_workspace_context() -> str:
    return """
Tu espacio de trabajo está vacío. Puedes:
1. Crear memorias manualmente desde la sección "Añadir"
2. Subir documentos desde la sección "Subir"
3. Importar memorias desde Google Drive u otras integraciones
4. Continuar esta conversación — almacenaré los puntos importantes para ti.

Responde desde tu conocimiento general por ahora.
"""


def build_system_prompt(context: str, user_display_name: Optional[str] = None) -> str:
    """Build complete system prompt with injected memory context."""
    user_context = f"\n**Usuario actual:** {user_display_name}\n" if user_display_name else ""
    return CAROLINA_SYSTEM_PROMPT.format(context=user_context + context)


def truncate_context(context: str, max_chars: int | None = None) -> str:
    """Truncate context if too long, preserving complete memory blocks."""
    from app.config import settings
    if max_chars is None:
        max_chars = settings.CAROLINA_LLM_CONTEXT_MAX_CHARS
    if len(context) <= max_chars:
        return context
    
    # Find last complete memory block within limit
    truncated = context[:max_chars]
    last_bracket = truncated.rfind("[Memoria ")
    if last_bracket > 0:
        truncated = truncated[:last_bracket]
    
    return truncated + "\n\n(Contexto truncado por longitud)"

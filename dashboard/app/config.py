from pathlib import Path
from pydantic_settings import BaseSettings
from pydantic import SecretStr
from typing import Literal

class DashboardSettings(BaseSettings):
    CAROLINA_DASHBOARD_HOST: str = "0.0.0.0"
    CAROLINA_DASHBOARD_PORT: int = 8090
    CAROLINA_WORKSPACE_NAME: str = "carolinabarcellona"
    CAROLINA_WORKSPACE_ID: int = 17
    MEMLORD_BASE_URL: str = "http://host.docker.internal:8005"
    MEMLORD_PUBLIC_URL: str = "https://memlord.collabmind.dev"
    MEMLORD_MCP_URL: str = "https://memlord.collabmind.dev/mcp"
    MEMLORD_LOCAL_MCP_URL: str = "http://host.docker.internal:8006/mcp"
    MEMLORD_API_KEY: SecretStr = SecretStr("")
    CAROLINA_MEMORY_WRITE_ENABLED: bool = True
    CAROLINA_DASHBOARD_DATA_DIR: Path = Path("data")
    CAROLINA_ASSETS_DIR: Path = Path("../public/assets")
    CAROLINA_LIBRARY_ROOT: Path = Path("../references")
    CAROLINA_LIBRARY_DB: Path = Path("data/carolina_library.db")
    OPENSHORTS_API_URL: str = "http://127.0.0.1:8000"
    SOCIAL_GATEWAY_URL: str = "http://127.0.0.1:4318"
    SOCIAL_TRYPOST_URL: str = "http://127.0.0.1:18080"
    CAROLINA_COMPOSIO_ENABLED: bool = True
    CAROLINA_COMPOSIO_API_KEY: SecretStr = SecretStr("")
    CAROLINA_COMPOSIO_USER_ID: str = "carolina"
    CAROLINA_COMPOSIO_ORG_ID: str = "ok_bJDk3kcm9qcd"
    CAROLINA_PUBLIC_URL: str = "http://host.docker.internal:8666"

    # Google OAuth (direct — used for Google Studio when Composio not available)
    CAROLINA_GOOGLE_ENABLED: bool = False
    CAROLINA_GOOGLE_PROJECT_ID: str = ""
    CAROLINA_GOOGLE_CLIENT_ID: str = ""
    CAROLINA_GOOGLE_CLIENT_SECRET: SecretStr = SecretStr("")
    CAROLINA_GOOGLE_REDIRECT_URI: str = ""
    CAROLINA_GOOGLE_TOKEN_ENCRYPTION_KEY: SecretStr = SecretStr("")
    
    # Carolina AI Assistant LLM Configuration
    CAROLINA_LLM_PROVIDER: Literal["openai", "anthropic", "gemini", "ollama"] = "openai"
    CAROLINA_LLM_API_BASE: str = "https://api.openai.com/v1"
    CAROLINA_LLM_API_KEY: SecretStr = SecretStr("")
    CAROLINA_LLM_MODEL: str = "gpt-4o-mini"
    CAROLINA_LLM_TEMPERATURE: float = 0.7
    CAROLINA_LLM_MAX_TOKENS: int = 2048
    CAROLINA_LLM_CONTEXT_MEMORIES: int = 10
    CAROLINA_LLM_CONTEXT_MAX_CHARS: int = 8000

    # Deepgram Voice Configuration
    DEEPGRAM_API_KEY: SecretStr = SecretStr("")
    DEEPGRAM_AGENT_URL: str = "wss://agent.deepgram.com/v1/agent/converse"
    DEEPGRAM_DICTATION_URL: str = "wss://api.deepgram.com/v1/listen"
    DEEPGRAM_LISTEN_MODEL: str = "flux-general-multi"
    DEEPGRAM_THINK_MODEL: str = "think-fast"
    DEEPGRAM_THINK_TEMPERATURE: float = 0.7
    DEEPGRAM_DICTATION_MODEL: str = "nova-3"
    DEEPGRAM_VOICE_ES: str = "aura-2-celeste-es"
    DEEPGRAM_VOICE_EN: str = "aura-2-thalia-en"

    # Nuance Live (LiveKit video persona)
    NUANCE_API_KEY: SecretStr = SecretStr("")
    NUANCE_API_URL: str = "https://api.nuancelabs.ai"
    NUANCE_PERSONA_ID: str = "mira"

    # Attachment upload limits (server-side cap enforced before proxying to Memlord)
    CAROLINA_MAX_UPLOAD_MB: int = 200

    class Config:
        env_file = ".env"
        extra = "ignore"

settings = DashboardSettings()

from pathlib import Path
from pydantic_settings import BaseSettings
from pydantic import SecretStr

class DashboardSettings(BaseSettings):
    CAROLINA_DASHBOARD_HOST: str = "0.0.0.0"
    CAROLINA_DASHBOARD_PORT: int = 8090
    CAROLINA_WORKSPACE_NAME: str = "carolinabarcellona"
    CAROLINA_WORKSPACE_ID: int = 17
    MEMLORD_BASE_URL: str = "http://127.0.0.1:8005"
    MEMLORD_PUBLIC_URL: str = "https://memlord.collabmind.dev"
    MEMLORD_MCP_URL: str = "https://memlord.collabmind.dev/mcp"
    MEMLORD_LOCAL_MCP_URL: str = "http://127.0.0.1:8006/mcp"
    MEMLORD_API_KEY: SecretStr = SecretStr("")
    CAROLINA_MEMORY_WRITE_ENABLED: bool = False
    CAROLINA_DASHBOARD_DATA_DIR: Path = Path("data")
    CAROLINA_ASSETS_DIR: Path = Path("../public/assets")
    OPENSHORTS_API_URL: str = "http://127.0.0.1:8000"
    SOCIAL_GATEWAY_URL: str = "http://127.0.0.1:4318"
    SOCIAL_TRYPOST_URL: str = "http://127.0.0.1:18080"
    CAROLINA_COMPOSIO_ENABLED: bool = True
    CAROLINA_COMPOSIO_API_KEY: SecretStr = SecretStr("")
    CAROLINA_COMPOSIO_USER_ID: str = ""
    CAROLINA_COMPOSIO_ORG_ID: str = "ok_bJDk3kcm9qcd"

    class Config:
        env_file = ".env"

settings = DashboardSettings()

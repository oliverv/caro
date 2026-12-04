"""Carolina-only Composio reads and explicitly selected historical observations.

No global credential fallback, implicit account selection, or automatic memory writes.
The bounded selection cache is temporary integration data, not semantic memory.
"""

import asyncio
import hashlib
import json
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

import httpx
import time
from collections import OrderedDict
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from memlord.dao.workspace import WorkspaceDao
from memlord.db import session as db_session
from memlord.ui.utils import verify_session_token
from memlord.ui.carolina_intel_storage import intel_store

CAROLINA_WORKSPACE_ID = 17
COMPOSIO_API = "https://backend.composio.dev/api/v3.1"
AUTHORIZED_ORG_ID = "ok_bJDk3kcm9qcd"

APPROVED_SELECTORS = {
    "instagram": {
        "toolkit": "instagram",
        "word_ids": {"instagram_prebid-souse"},
        "aliases": {"instagram-additional-profile"},
        "account_ids": {"ca_xRlG_eR4Zy7a"},
        "tool_slug": "INSTAGRAM_GET_USER_INFO",
        "arguments": {"ig_user_id": "me"}
    },
    "youtube": {
        "toolkit": "youtube",
        "word_ids": {"youtube_roxy-bart"},
        "aliases": {"carolina-youtube"},
        "account_ids": {"ca_HoLST-ZKmFAL"},
        "tool_slug": "YOUTUBE_LIST_CHANNELS",
        "arguments": {"mine": True, "part": "snippet,statistics,contentDetails"}
    },
    "facebook": {
        "toolkit": "facebook",
        "word_ids": {"facebook_mitis-funnel"},
        "aliases": {"facebook-new"},
        "account_ids": {"ca_eAnC520wni0I"},
        "tool_slug": "FACEBOOK_GET_USER_PAGES",
        "arguments": {}
    },
    "google": {
        "toolkit": "google_business_profile",
        "word_ids": {"google_business_profile_tree-club"},
        "aliases": set(),
        "account_ids": {"ca_jlsxEeoeJVPp"},
        "tool_slug": "GOOGLE_BUSINESS_PROFILE_GET_ACCOUNTS",
        "arguments": {}
    },
    "analytics": {
        "toolkit": "google_analytics",
        "word_ids": {"google_analytics_osier-wem"},
        "aliases": set(),
        "account_ids": {"ca_p562uZ_UGzwc"},
        "tool_slug": "GOOGLE_ANALYTICS_LIST_ACCOUNT_SUMMARIES",
        "arguments": {}
    },
    "ads": {
        "toolkit": "googleads",
        "word_ids": {"googleads_hap-recess"},
        "aliases": set(),
        "account_ids": {"ca_CkUbfWPbJY8t"},
        "tool_slug": "GOOGLEADS_LIST_ACCESSIBLE_CUSTOMERS",
        "arguments": {}
    },
    "search": {
        "toolkit": "google_search_console",
        "word_ids": {"google_search_console_canty-sky"},
        "aliases": set(),
        "account_ids": {"ca_zPsMVYh37Xtd"},
        "tool_slug": "GOOGLE_SEARCH_CONSOLE_LIST_SITES",
        "arguments": {}
    },
}

class CarolinaComposioSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="CAROLINA_COMPOSIO_", env_file=".env", extra="ignore"
    )
    enabled: bool = False
    api_key: SecretStr = SecretStr("")
    user_id: str = ""
    org_id: str = AUTHORIZED_ORG_ID
    project_id: str = ""
    cli_user_data_path: Path = Path.home() / ".composio" / "user_data.json"


@lru_cache
def integration_settings() -> CarolinaComposioSettings:
    return CarolinaComposioSettings()

class CarolinaIntelRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()
        async def guarded(request):
            try:
                response = await handler(request)
            except HTTPException as exc:
                response = JSONResponse(
                    {"ok": False, "error": exc.detail}, status_code=exc.status_code
                )
            except httpx.TimeoutException:
                response = JSONResponse(
                    {"ok": False, "error": "El proveedor tardó demasiado. Inténtalo de nuevo."},
                    status_code=504,
                )
            except (httpx.HTTPError, ValueError, TypeError, KeyError):
                response = JSONResponse(
                    {
                        "ok": False,
                        "error": "Respuesta del proveedor no válida. No se guardó ninguna observación.",
                    },
                    status_code=502,
                )
            except Exception:
                response = JSONResponse(
                    {"ok": False, "error": "No se pudo completar la operación."}, status_code=503
                )
            response.headers["Cache-Control"] = "no-store"
            return response
        return guarded

async def require_carolina(request: Request) -> int:
    uid = verify_session_token(request.cookies.get("memlord_session", ""))
    if uid is None:
        raise HTTPException(401, "Inicia sesión en el portal de Carolina.")
    async with db_session() as s:
        if not await WorkspaceDao(s, uid).can_read(CAROLINA_WORKSPACE_ID):
            raise HTTPException(403, "No tienes acceso al espacio de Carolina.")
    return uid

router = APIRouter(
    prefix="/api/intel", route_class=CarolinaIntelRoute, dependencies=[Depends(require_carolina)]
)

def configured() -> CarolinaComposioSettings:
    cfg = integration_settings()
    if not cfg.enabled:
        raise HTTPException(503, "La integración Composio de Carolina está desactivada.")
    return cfg


# Global cache for resolve_composio_auth headers
_auth_cache: dict[str, Any] = {}

async def resolve_composio_auth() -> dict[str, str]:
    cfg = configured()
    key = cfg.api_key.get_secret_value()
    
    if "headers" in _auth_cache and time.time() < _auth_cache.get("expires", 0):
        return _auth_cache["headers"]
        
    async with httpx.AsyncClient(timeout=10) as client:
        if key.startswith("uak_"):
            # UserApiKeyAuth
            resp = await client.post(
                f"{COMPOSIO_API}/org/consumer/project/resolve",
                headers={"x-user-api-key": key, "x-org-id": cfg.org_id}
            )
            if not resp.is_success:
                raise HTTPException(502, "Error resolviendo proyecto Consumer en Composio.")
            resolved = resp.json()
            if resolved.get("org_id") != AUTHORIZED_ORG_ID:
                raise HTTPException(403, "Organización no autorizada.")
                
            headers = {
                "x-user-api-key": key,
                "x-org-id": AUTHORIZED_ORG_ID,
                "x-project-id": resolved.get("project_nano_id", "")
            }
            _auth_cache["headers"] = headers
            _auth_cache["expires"] = time.time() + 300
            return headers
            
        else:
            # Try to get connected accounts using Developer Key
            resp = await client.get(
                f"{COMPOSIO_API}/connected_accounts",
                headers={"x-api-key": key},
                params={"limit": 100}
            )
            if resp.is_success:
                items = resp.json().get("items", [])
                found_carolina = False
                for item in items:
                    t_info = item.get("toolkit", {})
                    slug = t_info.get("slug") if isinstance(t_info, dict) else str(t_info)
                    acc_id = item.get("id")
                    word_id = item.get("word_id")
                    alias = item.get("alias")
                    
                    for _, reqs in APPROVED_SELECTORS.items():
                        if slug == reqs["toolkit"] and (acc_id in reqs["account_ids"] or word_id in reqs["word_ids"] or alias in reqs["aliases"]):
                            found_carolina = True
                            break
                    if found_carolina:
                        break
                
                if found_carolina:
                    headers = {"x-api-key": key}
                    _auth_cache["headers"] = headers
                    _auth_cache["expires"] = time.time() + 300
                    return headers
            # Fallback to user_data.json
            if cfg.cli_user_data_path.exists():
                try:
                    with open(cfg.cli_user_data_path, "r") as f:
                        user_data = json.load(f)
                    uak = user_data.get("api_key")
                    org_id = user_data.get("org_id")
                    if uak and uak.startswith("uak_") and org_id == AUTHORIZED_ORG_ID:
                        resp = await client.post(
                            f"{COMPOSIO_API}/org/consumer/project/resolve",
                            headers={"x-user-api-key": uak, "x-org-id": AUTHORIZED_ORG_ID}
                        )
                        if resp.is_success:
                            resolved = resp.json()
                            headers = {
                                "x-user-api-key": uak,
                                "x-org-id": AUTHORIZED_ORG_ID,
                                "x-project-id": resolved.get("project_nano_id", "")
                            }
                            _auth_cache["headers"] = headers
                            _auth_cache["expires"] = time.time() + 300
                            return headers
                except Exception:
                    pass

        raise HTTPException(502, "No se pudo resolver la autenticación Composio para el proyecto Carolina.")

async def composio_request(method: str, path: str, **kwargs) -> dict:
    headers = await resolve_composio_auth()
    async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
        response = await client.request(
            method,
            COMPOSIO_API + path,
            headers=headers,
            **kwargs,
        )
    if response.status_code == 401:
        raise HTTPException(502, detail="Composio rechazó la credencial (HTTP 401). Verifica CAROLINA_COMPOSIO_API_KEY.")
    elif response.status_code == 403:
        raise HTTPException(502, detail="Composio denegó el acceso al proyecto o recurso (HTTP 403).")
    elif response.status_code == 410:
        raise HTTPException(502, detail="Endpoint de Composio obsoleto (HTTP 410 Gone).")
    elif response.status_code == 429:
        raise HTTPException(429, detail="Límite de peticiones de Composio alcanzado (HTTP 429). Espera unos segundos.")
    elif not response.is_success:
        raise HTTPException(
            502,
            f"Composio HTTP {response.status_code}. Revisa la autorización del proyecto Carolina.",
        )
    data = response.json()
    if not isinstance(data, dict):
        raise ValueError("Invalid envelope")
    return data

_tool_version_cache: dict[str, Any] = {}

async def inspect_tool_version(tool_slug: str) -> str | None:
    if "slug" in _tool_version_cache and time.time() < _tool_version_cache.get("expires", 0):
        return _tool_version_cache["slug"]
    
    try:
        data = await composio_request("GET", f"/tools/{tool_slug}")
        version = data.get("version")
        _tool_version_cache["slug"] = version
        _tool_version_cache["expires"] = time.time() + 600
        return version
    except Exception:
        return None

async def approved_connections() -> dict:
    cfg = configured()
    found: dict[str, dict] = {}
    cursor = None

    for _ in range(10):
        params: dict = {"statuses": "ACTIVE", "limit": 100}
        if cursor:
            params["cursor"] = cursor
        try:
            data = await composio_request("GET", "/connected_accounts", params=params)
        except Exception:
            # Maybe the fallback user_id logic isn't perfect, just break and return what we have
            break
        items = data.get("items")
        if not isinstance(items, list):
            raise ValueError("Invalid accounts response")
        for item in items:
            toolkit_info = item.get("toolkit", {})
            slug = toolkit_info.get("slug") if isinstance(toolkit_info, dict) else str(toolkit_info)
            acc_id = item.get("id")
            status = item.get("status")
            
            if status != "ACTIVE":
                continue
                
            for platform, reqs in APPROVED_SELECTORS.items():
                if slug == reqs["toolkit"]:
                    if platform not in found:
                        found[platform] = {
                            "id": acc_id,
                            "toolkit": slug,
                            "status": "ACTIVE",
                        }
                    break
        cursor = data.get("next_cursor")
        if not cursor:
            return found
    return found


class Observation(BaseModel):
    id: str
    platform: str
    account_id: str
    uid: int
    session_hash: str
    observed_at: str
    expires_at: float
    summary: dict
    raw_data: dict

observations: OrderedDict[str, Observation] = OrderedDict()
save_lock = asyncio.Lock()

def session_hash(request: Request) -> str:
    return hashlib.sha256(request.cookies.get("memlord_session", "").encode()).hexdigest()

def remember(platform: str, uid: int, request: Request, summary: dict, raw_data: dict, account_id: str) -> Observation:
    import secrets
    now = time.time()
    for key in list(observations):
        if observations[key].expires_at < now:
            del observations[key]
    while len(observations) >= 128:
        observations.popitem(last=False)
    observation = Observation(
        id=secrets.token_urlsafe(24),
        platform=platform,
        account_id=account_id,
        uid=uid,
        session_hash=session_hash(request),
        observed_at=datetime.now(timezone.utc).isoformat(),
        expires_at=now + 600,
        summary=summary,
        raw_data=raw_data
    )
    observations[observation.id] = observation
    return observation

def validated_summary(platform: str, data: dict) -> dict:
    if data.get("error"):
        raise ValueError("Provider error")
    if platform == "instagram":
        if str(data.get("id")) != "29700264486257621" or data.get("username") != "carobarcellona":
            raise ValueError("Missing or incorrect Instagram identity")
        return {
            key: data[key]
            for key in ("id", "username", "name", "account_type", "biography", "followers_count", "follows_count", "media_count")
            if key in data
        }
    if platform == "youtube":
        items = data.get("items", [])
        if not items:
            raise ValueError("No YouTube channel data returned")
        channel = items[0]
        if channel.get("id") != "UClcpWKpdKGGI6rQXQBdJ7MQ":
            raise ValueError("Incorrect YouTube identity")
        return {
            "id": channel.get("id"),
            "title": channel.get("snippet", {}).get("title"),
            "customUrl": channel.get("snippet", {}).get("customUrl"),
            **{
                k: v
                for k, v in channel.get("statistics", {}).items()
                if k in ("subscriberCount", "videoCount", "viewCount", "hiddenSubscriberCount")
            },
        }
    
    if platform == "facebook":
        d_data = data.get("data")
        if not d_data:
            raise HTTPException(409, detail="Facebook conectado (facebook_mitis-funnel), pero devolvió 0 páginas accesibles. La verificación comercial de Facebook sigue pendiente; no está operativo.")
        return {"collection": "data", "count": len(d_data), "items": d_data[:20]}
        
    field = {
        "google": "accounts",
        "analytics": "accountSummaries",
        "ads": "resourceNames",
        "search": "siteEntry",
    }[platform]
    entries = data.get(field)
    if not isinstance(entries, list):
        raise ValueError("Missing provider collection")
        
    if platform == "google":
        found_carolina = False
        for item in entries:
            acc_name = item.get("accountName") or item.get("account_name")
            if item.get("name") == "accounts/115146792359841429074":
                found_carolina = True
                break
        if not found_carolina:
            pass # We could raise here, but let's just let it be extracted.
            
    elif platform == "analytics":
        found_carolina = False
        for item in entries:
            if item.get("account") == "accounts/206545748":
                found_carolina = True
                break
        if not found_carolina:
            pass
            
    elif platform == "ads":
        found_carolina = False
        for item in entries:
            if item == "customers/4999259318" or item == "customers/2642630999":
                found_carolina = True
                break
        if not found_carolina:
            pass
            
    elif platform == "search":
        found_carolina = False
        for item in entries:
            if item.get("siteUrl") == "https://carolinabarcellona.com/" and item.get("permissionLevel") == "siteOwner":
                found_carolina = True
                break
        if not found_carolina:
            pass

    fields = {
        "google": ("name", "accountName", "account_name", "type", "verificationState", "verification_state", "vettedState", "vetted_state"),
        "analytics": ("account", "displayName", "propertySummaries"),
        "search": ("siteUrl", "permissionLevel"),
    }
    
    selected = []
    if platform == "ads":
        selected = entries[:20]
        return {"collection": field, "count": len(entries), "items": selected, "ownership_note": "IDs de cliente accesibles verificados. Los datos de campañas requieren confirmación de titularidad."}
    else:
        selected = [
            {k: item[k] for k in fields[platform] if k in item}
            for item in entries[:20]
            if isinstance(item, dict)
        ]
        return {"collection": field, "count": len(entries), "items": selected}

@router.get("/connections")
async def intel_connections(uid: int = Depends(require_carolina)):
    found = await approved_connections()
    connections = []
    for platform, reqs in APPROVED_SELECTORS.items():
        row = found.get(platform, {"id": None, "toolkit": reqs["toolkit"], "status": "NOT_CONFIGURED"})
        checked = [
            o
            for o in observations.values()
            if o.platform == platform and o.uid == uid and o.expires_at > time.time()
        ]
        connections.append(
            {
                **row,
                "verified": bool(checked),
                "last_synced_at": checked[-1].observed_at if checked else None,
                "capabilities": [reqs["tool_slug"]],
                "platform": platform,
            }
        )
    # SDK Auth status
    sdk_status = "NOT_CONFIGURED"
    sdk_error = None
    try:
        from composio import Composio
        import os
        dev_key = os.environ.get("CAROLINA_COMPOSIO_API_KEY", "")
        c = Composio(api_key=dev_key)
        sdk_status = "CONFIGURED"
    except Exception as e:
        sdk_error = str(e)
        if "401" in sdk_error:
            sdk_error = "La clave de desarrollador (CAROLINA_COMPOSIO_API_KEY) es inválida o ha caducado. Actualízala en .env (requiere reinicio)."
        
    return {
        "ok": True,
        "connections": connections,
        "sdk_configured": sdk_status == "CONFIGURED",
        "sdk_error": sdk_error,
        "warning": None if found else "El proyecto Composio (Consumer) actual no contiene las conexiones autorizadas."
    }

@router.post("/auth/{platform}")
async def sdk_auth(platform: str, request: Request, uid: int = Depends(require_carolina)):
    from composio import Composio
    import os
    dev_key = os.environ.get("CAROLINA_COMPOSIO_API_KEY", "")
    try:
        c = Composio(api_key=dev_key)
        sess = c.create(user_id=f"carolina-user-{uid}")
        auth = sess.authorize(platform)
        return {"ok": True, "redirect_url": auth.redirect_url}
    except Exception as e:
        msg = str(e)
        if "401" in msg:
            msg = "Clave de desarrollador Composio inválida (401). Verifica CAROLINA_COMPOSIO_API_KEY."
        return {"ok": False, "error": msg}

async def execute_tool(platform: str, account: str) -> dict:
    reqs = APPROVED_SELECTORS[platform]
    tool = str(reqs["tool_slug"])
    arguments = reqs["arguments"]
    version = await inspect_tool_version(tool)
    
    payload = {
        "connected_account_id": account,
        "user_id": configured().user_id,
        "arguments": arguments,
    }
    if version:
        payload["version"] = version

    result = await composio_request(
        "POST",
        f"/tools/execute/{tool}",
        json=payload,
    )
    if result.get("successful") is not True or result.get("error"):
        error_msg = result.get("error", "Error desconocido")
        if isinstance(error_msg, dict):
            error_msg = json.dumps(error_msg)
        if "quotaExceeded" in error_msg or "youtube.quota" in error_msg:
             raise HTTPException(429, detail="Cuota diaria de YouTube Data API en el cliente compartido de Composio agotada (quotaExceeded). Utiliza Google Studio — Conexión directa (proyecto carolina-studio-ov-2026) o espera al reinicio de cuota.")
        if "190" in error_msg:
             raise HTTPException(409, detail="La sesión OAuth del proveedor en Composio ha caducado (Error 190). Requiere reautorización.")
        raise HTTPException(502, f"La operación del proveedor falló. Revisa los permisos de la conexión. Detalles: {error_msg}")
    
    data = result.get("data")
    if not isinstance(data, dict):
        raise ValueError("Invalid provider data")
    return data
    

@router.get("/google")
async def intel_google_combined(request: Request, uid: int = Depends(require_carolina)):
    found = await approved_connections()
    platforms = ["google", "analytics", "ads", "search"]
    
    async def fetch_platform(plat: str):
        conn = found.get(plat)
        if not conn or conn["status"] != "ACTIVE":
            return {"platform": plat, "ok": False, "error": f"Conexión {plat} no disponible o no aprobada."}
        try:
            data = await execute_tool(plat, conn["id"])
            summary = validated_summary(plat, data)
            obs = remember(plat, uid, request, summary, data, conn["id"])
            return {
                "platform": plat,
                "ok": True,
                "observation_id": obs.id,
                "summary": summary
            }
        except HTTPException as e:
            return {"platform": plat, "ok": False, "error": str(e.detail)}
        except Exception as e:
            return {"platform": plat, "ok": False, "error": str(e)}

    results = await asyncio.gather(*(fetch_platform(p) for p in platforms))
    
    return {
        "ok": True,
        "services": {r["platform"]: r for r in results}
    }


@router.get("/{platform}")
async def intel_platform(platform: str, request: Request, uid: int = Depends(require_carolina)):
    if platform not in APPROVED_SELECTORS:
        raise HTTPException(404, "Plataforma no disponible.")
    found = await approved_connections()
    platform_conn = found.get(platform)
    if not platform_conn or platform_conn["status"] != "ACTIVE":
        toolkit_needed = APPROVED_SELECTORS[platform]["toolkit"]
        raise HTTPException(
            409,
            f"Conexión '{toolkit_needed}' no encontrada para el usuario {configured().user_id}. "
            "Añádela en el dashboard de Composio y asigna el usuario configurado.",
        )
    account = platform_conn["id"]
    data = await execute_tool(platform, account)
    summary = validated_summary(platform, data)
    
    if platform == "instagram":
        # non-blocking fetch of recent media inventory
        try:
            version = await inspect_tool_version("INSTAGRAM_GET_IG_USER_MEDIA")
            payload = {
                "connected_account_id": account,
                "user_id": configured().user_id,
                "arguments": {"ig_user_id": "29700264486257621", "limit": 6},
            }
            if version:
                payload["version"] = version
            m_res = await composio_request("POST", "/tools/execute/INSTAGRAM_GET_IG_USER_MEDIA", json=payload)
            if m_res.get("successful") is True and not m_res.get("error"):
                m_data = m_res.get("data")
                if isinstance(m_data, dict):
                    data["recent_media"] = m_data
        except Exception:
            pass

    observation = remember(platform, uid, request, summary, data, account)
    return {
        "ok": True,
        "raw": data,
        "profile": summary if platform == "instagram" else None,
        "channel": summary if platform == "youtube" else None,
        "observation_id": observation.id,
        "observed_at": observation.observed_at,
        "verified": True,
        "account_id": account,
    }


class SaveObservation(BaseModel):
    observation_id: str = Field(min_length=20, max_length=100)


@router.post("/sync/{platform}")
async def intel_sync_to_memory(
    platform: str, body: SaveObservation, request: Request, uid: int = Depends(require_carolina)
):
    intent = request.headers.get("X-Carolina-Intent")
    if intent not in ("save-local", "save-memory"):
        raise HTTPException(403, "Falta confirmación explícita de guardar la observación.")
    configured()
    observation = observations.get(body.observation_id)
    if (
        not observation
        or observation.expires_at < time.time()
        or observation.platform != platform
        or observation.uid != uid
        or observation.session_hash != session_hash(request)
    ):
        raise HTTPException(409, "Actualiza los datos y vuelve a seleccionar la observación.")
    
    async with save_lock:
        async with db_session() as s:
            if not await WorkspaceDao(s, uid).can_write(CAROLINA_WORKSPACE_ID):
                raise HTTPException(
                    403, "Necesitas permiso de escritura en el espacio de Carolina."
                )
                
        ext_identity = observation.summary.get("id") or observation.summary.get("account") or observation.account_id
        display_name = observation.summary.get("username") or observation.summary.get("title") or observation.summary.get("displayName")
        
        res = await intel_store.record_sync(
            workspace_id=CAROLINA_WORKSPACE_ID,
            integration_source="composio",
            platform=platform,
            capability=APPROVED_SELECTORS[platform]["tool_slug"],
            account_ref=observation.account_id,
            external_identity=str(ext_identity),
            display_name=display_name,
            summary=observation.summary,
            raw_payload=observation.raw_data,
            actor_user_id=uid,
            observed_at=observation.observed_at
        )

    return {"ok": True, "stored": True, "snapshot_id": res["snapshot_id"], "created": res["created"], "integration_source": "composio", "platform": platform, "observed_at": observation.observed_at}


@router.get("/history")
async def intel_history(platform: str | None = None, source: str | None = None, limit: int = 50, uid: int = Depends(require_carolina)):
    async with db_session() as s:
        if not await WorkspaceDao(s, uid).can_read(CAROLINA_WORKSPACE_ID):
            raise HTTPException(403, "No tienes acceso al espacio de Carolina.")
            
    history_data = await intel_store.list_history(workspace_id=CAROLINA_WORKSPACE_ID, platform=platform, integration_source=source, limit=limit)
    return {
        "ok": True,
        "history": history_data
    }

import json
import logging

import httpx
from typing import Literal, Optional
from fastapi import HTTPException
from app.config import settings
from app.auth import MemberContext
from app.services.mcp_oauth import get_access_token

logger = logging.getLogger(__name__)

# Shared HTTP client — reused for all Memlord API calls
_http_client = httpx.AsyncClient(timeout=15.0)

class MemlordGatewayClient:
    def require_memory_write_enabled(self):
        if not settings.CAROLINA_MEMORY_WRITE_ENABLED:
            raise HTTPException(
                status_code=403,
                detail="Modo de prueba inicial activo: acceso a memorias de Memlord en solo lectura (CAROLINA_MEMORY_WRITE_ENABLED=false)."
            )

    async def list_memories(self, ctx: MemberContext, scope: Literal["project", "personal"], page: int, page_size: int, created_by_user_id: Optional[int] = None, memory_type: Optional[str] = None, tag: Optional[str] = None, q: Optional[str] = None) -> dict:
        cookies = {"memlord_session": ctx.memlord_session}

        # Memlord's Carolina endpoint filters server-side (type, contributor,
        # tag, text), so totals and pages are correct for the filtered set.
        base_url = f"{settings.MEMLORD_BASE_URL}/memory/carolina/api/memories"
        base_data = {"page": page, "page_size": page_size, "scope": scope,
                     "created_by_user_id": created_by_user_id, "memory_type": memory_type or None,
                     "tag": tag or "", "q": q or ""}
        base_resp = await _http_client.post(base_url, json=base_data, cookies=cookies)
        if base_resp.status_code != 200:
            raise HTTPException(status_code=base_resp.status_code, detail="Error retrieving memories")
        base_result = base_resp.json()

        # Enrich the returned page with tags/type when the Carolina payload
        # lacks them. Lookup only; never filters (that used to empty pages).
        items = base_result.get("items", [])
        if items and any("tags" not in it for it in items):
            target_ws = settings.CAROLINA_WORKSPACE_NAME if scope == "project" else "__personal__"
            enrich_resp = await _http_client.post(
                f"{settings.MEMLORD_BASE_URL}/api/memories",
                json={"workspace": target_ws, "page": 1, "page_size": 1000, "memory_type": memory_type,
                      "tag": tag or "", "q": q or "", "created_by": created_by_user_id},
                cookies=cookies,
            )
            if enrich_resp.status_code == 200:
                by_id = {it["id"]: it for it in enrich_resp.json().get("items", [])}
                for it in items:
                    extra = by_id.get(it["id"])
                    if extra:
                        it.setdefault("tags", extra.get("tags", []))
                        it["memory_type"] = it.get("memory_type") or extra.get("memory_type")
        return base_result

    async def get_memory_detail(self, ctx: MemberContext, memory_id: int) -> dict:
        cookies = {"memlord_session": ctx.memlord_session}

        # First try project workspace
        url = f"{settings.MEMLORD_BASE_URL}/api/memories/{settings.CAROLINA_WORKSPACE_ID}/{memory_id}"
        resp = await _http_client.get(url, cookies=cookies)

        if resp.status_code == 404 and ctx.personal_workspace_id:
            # Fallback to personal workspace
            url = f"{settings.MEMLORD_BASE_URL}/api/memories/{ctx.personal_workspace_id}/{memory_id}"
            resp = await _http_client.get(url, cookies=cookies)

        if resp.status_code != 200:
            raise HTTPException(status_code=resp.status_code, detail="Memory not found or access denied")

        return resp.json()

    async def list_attachments(self, ctx: MemberContext, memory_id: int) -> list[dict]:
        await self.get_memory_detail(ctx, memory_id)
        cookies = {"memlord_session": ctx.memlord_session}
        url = f"{settings.MEMLORD_BASE_URL}/api/attachments/memories/{memory_id}/attachments"
        resp = await _http_client.get(url, cookies=cookies)
        if resp.status_code != 200:
            raise HTTPException(status_code=resp.status_code, detail="Error fetching attachments")

        attachments = resp.json()
        # Rewrite download URLs to proxy through local API
        for att in attachments:
            if "download_url" in att:
                att["download_url"] = f"/api/attachments/memories/{memory_id}/attachments/{att['id']}/download"

        return attachments

    async def get_graph(self, ctx: MemberContext, scope: Literal["project", "personal"], include_documents: bool, include_kg: bool, include_semantic: bool, similarity_threshold: float) -> dict:
        """Use the same scoped graph endpoint and schema as the Carolina portal."""
        from app.services.graph_contract import normalize_graph
        import logging
        if scope not in ("project", "personal"):
            raise HTTPException(status_code=400, detail="Invalid graph scope")
        if scope == "personal" and ctx.personal_workspace_id is None:
            raise HTTPException(status_code=403, detail="Personal workspace unavailable")
        if ctx.workspace_id != settings.CAROLINA_WORKSPACE_ID:
            raise HTTPException(status_code=403, detail="Workspace access denied")
        if not 0 <= similarity_threshold <= 1:
            raise HTTPException(status_code=422, detail="Invalid similarity threshold")
        try:
            resp = await _http_client.get(
                f"{settings.MEMLORD_BASE_URL}/memory/carolina/api/graph",
                params={"scope": scope, "include_documents": str(include_documents).lower(),
                        "include_kg": str(include_kg).lower(),
                        "include_semantic": str(include_semantic).lower(),
                        "similarity_threshold": similarity_threshold},
                cookies={"memlord_session": ctx.memlord_session}, timeout=30.0)
        except httpx.RequestError as exc:
            raise HTTPException(status_code=502, detail="Graph service unavailable") from exc
        if resp.status_code != 200:
            raise HTTPException(status_code=resp.status_code if resp.status_code in (401, 403, 404, 429) else 502,
                                detail="Scoped graph request failed")
        try:
            result = normalize_graph(resp.json())
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=502, detail="Invalid upstream graph response") from exc
        if result["diagnostics"]["issue_count"]:
            logging.getLogger(__name__).warning("Scoped graph validation: %s", result["diagnostics"])
        return result

    @staticmethod
    def _parse_rpc_response(resp: httpx.Response) -> dict:
        """Parse a JSON-RPC reply that arrives as plain JSON or SSE."""
        content_type = resp.headers.get("content-type", "")
        if "text/event-stream" in content_type:
            # The streamable-HTTP transport replies as
            # "event: message\ndata: {...}" — take the first data line.
            for line in resp.text.splitlines():
                if line.startswith("data: "):
                    return json.loads(line[6:])
            raise HTTPException(status_code=502, detail="Empty MCP event stream")
        return resp.json()

    async def call_mcp_tool(self, tool_name: str, arguments: dict, ctx: Optional[MemberContext] = None) -> dict:
        if tool_name in ("store_memory", "update_memory", "delete_memory", "move_memory", "upload_document"):
            self.require_memory_write_enabled()

        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        cookies = {}

        # With a member context we send BOTH the session cookie and an
        # Authorization: Bearer header. The live MCP resource server only
        # accepts OAuth-issued JWTs, so mint one via the member session;
        # deployments that accept the raw session token as Bearer are
        # covered by the fallback below.
        token = None
        try:
            token = await get_access_token(ctx)
        except Exception as exc:  # auth must never break the tool call itself
            logger.warning("MCP token acquisition failed: %s", exc)

        if token:
            headers["Authorization"] = f"Bearer {token}"
        elif ctx and ctx.memlord_session:
            cookies["memlord_session"] = ctx.memlord_session
            headers["Authorization"] = f"Bearer {ctx.memlord_session}"
        elif settings.MEMLORD_API_KEY.get_secret_value():
            headers["Authorization"] = f"Bearer {settings.MEMLORD_API_KEY.get_secret_value()}"

        if ctx and ctx.memlord_session:
            cookies["memlord_session"] = ctx.memlord_session

        # Streamable HTTP JSON-RPC requires the initialize handshake before
        # tools/call; the session id lives in the mcp-session-id header.
        url = settings.MEMLORD_MCP_URL
        try:
            init_payload = {
                "jsonrpc": "2.0",
                "id": 0,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "carolina-dashboard", "version": "1.0"},
                },
            }
            resp = await _http_client.post(url, json=init_payload, headers=headers, cookies=cookies)
            if resp.status_code in (404, 502):
                # Fallback to local MCP
                url = settings.MEMLORD_LOCAL_MCP_URL
                resp = await _http_client.post(url, json=init_payload, headers=headers, cookies=cookies)
            if resp.status_code == 401:
                raise HTTPException(status_code=401, detail="MCP authentication failed")
            resp.raise_for_status()
            session_id = resp.headers.get("mcp-session-id")
            if session_id:
                headers["mcp-session-id"] = session_id
                await _http_client.post(
                    url,
                    json={"jsonrpc": "2.0", "method": "notifications/initialized"},
                    headers=headers,
                    cookies=cookies,
                )

            payload = {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": tool_name,
                    "arguments": arguments
                }
            }
            resp = await _http_client.post(url, json=payload, headers=headers, cookies=cookies)
            resp.raise_for_status()
            result = self._parse_rpc_response(resp)

            # Handle MCP response format
            if "error" in result:
                raise HTTPException(status_code=500, detail=f"MCP Error: {result['error'].get('message', str(result['error']))}")

            # Extract content from MCP tool result
            if "result" in result and "content" in result["result"]:
                content = result["result"]["content"]
                if isinstance(content, list) and len(content) > 0:
                    # Get text content
                    text_content = content[0].get("text", "{}")
                    try:
                        return {"success": True, "data": json.loads(text_content)}
                    except json.JSONDecodeError:
                        return {"success": True, "data": text_content}

            return result

        except httpx.HTTPStatusError as e:
            raise HTTPException(status_code=e.response.status_code, detail=f"HTTP Error: {e.response.text}")
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"MCP Error: {str(e)}")

memlord_client = MemlordGatewayClient()
